"""The FastAPI application and the composition of its production dependencies.

Core building blocks:
- create_app: routes (sign-in, checks, events), error mapping, probes and request metrics
  (platform/telemetry.py); its lifespan serves the metrics on their own port when one is set,
  then opens the infrastructure, builds the event sink, the agent graph and the CheckRunner, and
  ends the turns a stopped process left running before the app serves; where the agent sends
  reminders, it also starts remind_admins
- remind_admins: looks every REMINDER_CHECK whether the admins' prime average reminder is due
- production_infrastructure: the engine adapter (which must list its tools), the Postgres
  checkpointer, the database engine, the Postgres repositories and the chat models (of a turn's
  first call, of its later calls, and of the retry phrase when one is set), which record each
  call in the database, and the reminder log with the mailer of an agent that sends reminders;
  closed in reverse order on shutdown
- /health answers while the process runs; /ready also needs the database to answer SELECT 1
- signal_shutdown: tells open event streams to end when the server is asked to stop

Uvicorn runs it as a factory: uvicorn loan_agent.platform.app:create_app --factory.
"""

import asyncio
import signal
import threading
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    contextmanager,
)
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import FrameType
from typing import Any

import structlog
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import SystemMessage
from sqlalchemy import text
from starlette.types import Scope

from loan_agent.adapters.chat_model import build_chat_model, instructions_message
from loan_agent.adapters.engine_mcp import McpLoanEngine
from loan_agent.adapters.google_tokens import GoogleTokenVerifier, JwksKeys, StaticKey
from loan_agent.adapters.memory_bus import InMemoryEventBus
from loan_agent.adapters.pdf_text import pdf_text
from loan_agent.adapters.postgres.repositories import (
    PostgresAwaitingOfferRepository,
    PostgresCheckEventStore,
    PostgresCheckRepository,
    PostgresFinancesRepository,
    PostgresModelCallStore,
    PostgresMortgagePlanRepository,
    PostgresOptionRepository,
    PostgresRecommendationRepository,
    PostgresReminderLog,
    PostgresRollingRecommendationRepository,
    PostgresTakenLoanRepository,
)
from loan_agent.adapters.smtp_mailer import SmtpMailer
from loan_agent.adapters.structured_reader import StructuredReader
from loan_agent.application.agent_graph import SYSTEM_PROMPTS, TurnKind, build_agent_graph
from loan_agent.application.check_tools import ToolDeps
from loan_agent.application.event_sink import CheckEventSink
from loan_agent.application.prime_average import remind_if_due
from loan_agent.application.statement import READING_INSTRUCTION, READING_SCHEMA
from loan_agent.platform.api import auth, checks, events
from loan_agent.platform.check_runner import AdminRoute, CheckRunner, RetryRoute
from loan_agent.platform.checkpointer import libpq_dsn, open_checkpointer
from loan_agent.platform.config import Settings, get_settings
from loan_agent.platform.db import build_engine, session_factory
from loan_agent.platform.dependencies import AppDeps, Deps, Infrastructure, RetryModel
from loan_agent.platform.logging import configure_logging
from loan_agent.platform.telemetry import instrument, serve_metrics

log = structlog.get_logger(__name__)

OpenInfrastructure = Callable[[Settings], AbstractAsyncContextManager[Infrastructure]]


class EngineUnreachableError(RuntimeError):
    """The loan engine did not list its tools, so the agent cannot serve a turn."""


def _instructions(spec: str) -> dict[TurnKind, SystemMessage]:
    """Each kind of turn's instructions as the message that opens its requests to spec's model."""
    return {kind: instructions_message(spec, text) for kind, text in SYSTEM_PROMPTS.items()}


def utc_now() -> datetime:
    return datetime.now(UTC)


def token_verifier(settings: Settings) -> GoogleTokenVerifier:
    """Google's published keys, unless a public key file stands in for them (tests only)."""
    keys = (
        JwksKeys(settings.auth_jwks_url)
        if settings.auth_public_key_file is None
        else StaticKey.from_file(settings.auth_public_key_file)
    )
    return GoogleTokenVerifier(settings.google_client_id, settings.auth_issuer, keys)


@asynccontextmanager
async def production_infrastructure(settings: Settings) -> AsyncIterator[Infrastructure]:
    """The engine is asked for its tools first, so an unreachable engine fails startup before any
    database connection opens."""
    engine = McpLoanEngine(settings.engine_url, settings.engine_bearer_token.get_secret_value())
    try:
        engine_tools = await engine.model_tools()
    except Exception as error:
        raise EngineUnreachableError(
            f"the loan engine at {settings.engine_url} did not list its tools ({error!r}); "
            "check that it runs, and ENGINE_URL and ENGINE_BEARER_TOKEN"
        ) from error
    database_url = settings.database_url.get_secret_value()
    async with AsyncExitStack() as stack:
        checkpointer = await stack.enter_async_context(open_checkpointer(libpq_dsn(database_url)))
        database = build_engine(database_url)
        stack.push_async_callback(database.dispose)
        sessions = session_factory(database)
        calls = PostgresModelCallStore(sessions)
        api_key = settings.llm_api_key.get_secret_value()
        model = build_chat_model(settings.llm_model, api_key, "turn", calls)
        follow_up_model = build_chat_model(
            settings.llm_model, api_key, "follow-up", calls, settings.llm_follow_up_effort
        )
        statement_reader = StructuredReader(
            build_chat_model(settings.llm_model, api_key, "statement", calls),
            READING_INSTRUCTION,
            "mortgage_reading",
            READING_SCHEMA,
        )
        retry_model = (
            None
            if settings.llm_retry_model is None
            else RetryModel(
                settings.llm_retry_model,
                build_chat_model(settings.llm_retry_model, api_key, "retry turn", calls),
            )
        )

        async def ready() -> None:
            async with sessions() as session:
                await session.execute(text("SELECT 1"))

        yield Infrastructure(
            checks=PostgresCheckRepository(sessions),
            finances=PostgresFinancesRepository(sessions),
            options=PostgresOptionRepository(sessions),
            awaiting=PostgresAwaitingOfferRepository(sessions),
            recommendations=PostgresRecommendationRepository(sessions),
            rolling_recommendations=PostgresRollingRecommendationRepository(sessions),
            taken=PostgresTakenLoanRepository(sessions),
            plans=PostgresMortgagePlanRepository(sessions),
            events=PostgresCheckEventStore(sessions),
            transaction=sessions.transaction,
            engine=engine,
            engine_tools=engine_tools,
            model=model,
            follow_up_model=follow_up_model,
            retry_model=retry_model,
            statement_reader=statement_reader,
            checkpointer=checkpointer,
            ready=ready,
            clock=utc_now,
            reminders=PostgresReminderLog(sessions),
            mailer=_mailer(settings),
        )


def _mailer(settings: Settings) -> SmtpMailer | None:
    if not settings.sends_reminders:
        return None
    # Settings refuses reminders without the mail account.
    assert settings.smtp_host is not None and settings.smtp_port is not None
    assert settings.smtp_user is not None and settings.smtp_pass is not None
    return SmtpMailer(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_user,
        settings.smtp_pass.get_secret_value(),
    )


# How often the agent looks whether a reminder to its admins is due.
REMINDER_CHECK = timedelta(hours=6)


async def remind_admins(remind: Callable[[], Awaitable[object]], every: timedelta) -> None:
    """Runs remind now and then every interval, for as long as the app serves. A failure is
    logged and tried again at the next interval: the mail server or the engine being away must
    not stop the agent, and the reminder is recorded only once sent."""
    while True:
        try:
            await remind()
        except Exception:
            log.exception("the admins' reminder failed")
        await asyncio.sleep(every.total_seconds())


SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)


@contextmanager
def signal_shutdown(shutdown: asyncio.Event) -> Iterator[None]:
    """Set the shutdown event on SIGINT or SIGTERM, then hand the signal to the prior handler.

    Uvicorn waits for open responses to finish before it runs the lifespan teardown, so an event
    stream that only learnt of shutdown there would hold the server open forever. Python lets
    only the main thread install handlers; off it (TestClient runs the lifespan in a worker
    thread) the lifespan teardown is the only trigger.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    loop = asyncio.get_running_loop()
    prior = {sig: _restorable(signal.getsignal(sig)) for sig in SHUTDOWN_SIGNALS}

    def handle(sig: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(shutdown.set)
        previous = prior[signal.Signals(sig)]
        if callable(previous):
            previous(sig, frame)
        else:
            signal.signal(sig, previous)
            signal.raise_signal(sig)

    for sig in SHUTDOWN_SIGNALS:
        signal.signal(sig, handle)
    try:
        yield
    finally:
        for sig, previous in prior.items():
            signal.signal(sig, previous)


def _restorable(
    handler: Callable[[int, FrameType | None], Any] | int | None,
) -> Callable[[int, FrameType | None], Any] | int:
    """getsignal answers None for a handler installed outside Python, which cannot be put back;
    the default action is the closest restorable handler."""
    return signal.SIG_DFL if handler is None else handler


def create_app(
    settings: Settings | None = None, infrastructure: OpenInfrastructure | None = None
) -> FastAPI:
    """Without infrastructure the app is the production process: it configures logging and opens
    the production infrastructure, with settings read from the environment when not given."""
    if settings is None:
        settings = get_settings()
    if infrastructure is None:
        configure_logging(settings.agent_log_level)
        infrastructure = production_infrastructure
    verifier = token_verifier(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if settings.agent_metrics_port is not None:
                stack.enter_context(serve_metrics(settings.agent_metrics_port))
            opened = await stack.enter_async_context(infrastructure(settings))
            bus = InMemoryEventBus()
            sink = CheckEventSink(opened.events, bus, opened.transaction)
            tool_deps = ToolDeps(
                checks=opened.checks,
                options=opened.options,
                awaiting=opened.awaiting,
                recommendations=opened.recommendations,
                rolling_recommendations=opened.rolling_recommendations,
                taken=opened.taken,
                plans=opened.plans,
                finances=opened.finances,
                engine=opened.engine,
                sink=sink,
                transaction=sink.saved_together,
                clock=opened.clock,
                new_id=lambda: str(uuid.uuid4()),
            )
            graph = build_agent_graph(
                opened.model,
                follow_up_model=opened.follow_up_model,
                instructions=_instructions(settings.llm_model),
                engine_tools=opened.engine_tools,
                tool_deps=tool_deps,
                checkpointer=opened.checkpointer,
            )
            retry = (
                None
                if opened.retry_model is None
                else RetryRoute(
                    build_agent_graph(
                        opened.retry_model.chat,
                        follow_up_model=opened.retry_model.chat,
                        instructions=_instructions(opened.retry_model.name),
                        engine_tools=opened.engine_tools,
                        tool_deps=tool_deps,
                        checkpointer=opened.checkpointer,
                        # Only an admin's retry phrase reaches this graph.
                        admin=True,
                    ),
                    opened.retry_model.name,
                )
            )
            admin_emails = settings.admin_email_set
            admins = (
                None
                if not admin_emails
                else AdminRoute(
                    build_agent_graph(
                        opened.model,
                        follow_up_model=opened.follow_up_model,
                        instructions=_instructions(settings.llm_model),
                        engine_tools=opened.engine_tools,
                        tool_deps=tool_deps,
                        checkpointer=opened.checkpointer,
                        admin=True,
                    ),
                    admin_emails,
                )
            )
            runner = CheckRunner(
                graph,
                opened.checks,
                opened.events,
                sink,
                tool_deps,
                turn_limit=settings.agent_turn_limit,
                turn_limit_overrides=settings.agent_turn_limit_overrides,
                window=timedelta(hours=settings.agent_turn_window_hours),
                clock=opened.clock,
                retry=retry,
                admins=admins,
                statement_reader=opened.statement_reader,
                pdf_text=pdf_text,
            )
            stack.push_async_callback(runner.aclose)
            await runner.fail_interrupted()
            if opened.mailer is not None:
                mailer = opened.mailer

                async def remind() -> bool:
                    return await remind_if_due(
                        opened.engine,
                        opened.reminders,
                        mailer,
                        sorted(admin_emails),
                        opened.clock().date(),
                    )

                reminding = asyncio.create_task(remind_admins(remind, REMINDER_CHECK))
                stack.callback(reminding.cancel)
            shutdown = asyncio.Event()
            app.state.deps = AppDeps(
                checks=opened.checks,
                finances=opened.finances,
                options=opened.options,
                awaiting=opened.awaiting,
                recommendations=opened.recommendations,
                rolling_recommendations=opened.rolling_recommendations,
                taken=opened.taken,
                plans=opened.plans,
                events=opened.events,
                engine=opened.engine,
                sink=sink,
                bus=bus,
                verifier=verifier,
                google_client_id=settings.google_client_id,
                https_only=settings.agent_https_only,
                ready=opened.ready,
                clock=opened.clock,
            )
            app.state.runner = runner
            app.state.shutdown = shutdown
            try:
                with signal_shutdown(shutdown):
                    yield
            finally:
                shutdown.set()

    app = FastAPI(title="Loan agent", lifespan=lifespan)
    auth.register_error_handlers(app)
    checks.register_error_handlers(app)
    app.include_router(auth.router)
    app.include_router(checks.router)
    app.include_router(checks.account_router)
    app.include_router(events.router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready(wired: Deps) -> JSONResponse:
        """Any failure of the probe query means not ready; the cause is logged."""
        try:
            await wired.ready()
        except Exception:
            log.warning("readiness probe failed", exc_info=True)
            return JSONResponse(
                {"status": "not ready"}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        return JSONResponse({"status": "ok"})

    instrument(app)
    # After the routers, so API paths take precedence over the catch-all mount.
    if settings.agent_frontend_dist is not None:
        _mount_frontend(app, settings.agent_frontend_dist)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serves the built page's folder at /; refuses a folder without index.html."""
    if not (dist / "index.html").is_file():
        raise FileNotFoundError(f"AGENT_FRONTEND_DIST={dist} has no index.html; build the frontend")
    app.mount("/", _PageFiles(directory=dist, html=True), name="frontend")


# Files a deploy changes under the same name.
_REVALIDATED_TYPES = frozenset({"text/html"})


class _PageFiles(StaticFiles):
    """The built page's files. Its HTML is revalidated on every load, so the first load after a
    deploy gets the new copy; the scripts and styles the build makes are named by their content
    hash, so a cached copy is never stale, and the icon is left to the browser's own caching."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.media_type in _REVALIDATED_TYPES:
            response.headers["Cache-Control"] = "no-cache"
        return response
