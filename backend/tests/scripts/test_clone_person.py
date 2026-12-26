"""sql-helper.sh --clone copies every check of one account to another with clone-person.sql, each
check as it is: a mortgage folder stays a folder, with its lender and its plan, a loan's check
keeps its loan, and the person's finances come along."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import psycopg

from database_container import database_name, database_user, in_database_container
from loan_agent.platform.checkpointer import libpq_dsn

CLONE_SQL = Path(__file__).resolve().parents[3] / "scripts" / "tools" / "sql" / "clone-person.sql"
AT = datetime(2026, 12, 19, tzinfo=UTC)


def test_a_clone_keeps_each_checks_kind_and_the_persons_finances(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    folder, loan, new = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(dsn, autocommit=True) as conn:
        for check_id in (folder, loan, new):
            conn.execute(
                "INSERT INTO checks (id, user_id, created_at) VALUES (%s, 'from', %s)",
                (check_id, AT),
            )
        conn.execute(
            "INSERT INTO mortgage_folders (check_id, lender) VALUES (%s, 'לאומי')", (folder,)
        )
        conn.execute(
            "INSERT INTO loan_checks (check_id, loan, term_months, payment_ceiling, "
            "ceiling_source) VALUES (%s, '{\"amount\": \"50000\"}', 48, 1500, 'stated')",
            (loan,),
        )
        conn.execute(
            "INSERT INTO person_finances (user_id, net_fixed_income, fixed_expenses) "
            "VALUES ('from', 12000, NULL)"
        )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=from", "-v", "to=to"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        copied = conn.execute(
            "SELECT f.lender, l.loan ->> 'amount', l.term_months, l.payment_ceiling, "
            "l.ceiling_source FROM checks c "
            "LEFT JOIN mortgage_folders f ON f.check_id = c.id "
            "LEFT JOIN loan_checks l ON l.check_id = c.id "
            "WHERE c.user_id = 'to' AND c.id NOT IN (%s, %s, %s) "
            "ORDER BY f.lender, l.term_months",
            (folder, loan, new),
        ).fetchall()
        finances = conn.execute(
            "SELECT net_fixed_income, fixed_expenses FROM person_finances WHERE user_id = 'to'"
        ).fetchall()
    assert copied == [
        ("לאומי", None, None, None, None),
        (None, "50000", 48, 1500, "stated"),
        (None, None, None, None, None),
    ]
    assert finances == [(12000, None)]


def test_a_cloned_folder_holds_a_copy_of_its_plan_with_its_tracks_in_place(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    folder, first, third, plan = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO checks (id, user_id, created_at) VALUES (%s, 'planned', %s)",
            (folder, AT),
        )
        conn.execute("INSERT INTO mortgage_folders (check_id) VALUES (%s)", (folder,))
        conn.execute(
            "INSERT INTO mortgage_plans (id, folder_id, state, amount, payment_ceiling, "
            "term_months, offer_fixed_rate, offer_prime_margin, offer_linked_rate, created_at) "
            "VALUES (%s, %s, 'offered', 1000000, 7500, 186, 4.92, -0.29, 3.59, %s)",
            (plan, folder, AT),
        )
        for track, position, name in ((first, 1, "מסלול 1"), (third, 3, None)):
            conn.execute(
                "INSERT INTO checks (id, user_id, created_at) VALUES (%s, 'planned', %s)",
                (track, AT),
            )
            conn.execute(
                "INSERT INTO mortgage_tracks (check_id, plan_id, position, name) "
                "VALUES (%s, %s, %s, %s)",
                (track, plan, position, name),
            )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=planned", "-v", "to=planned-copy"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        [copied] = conn.execute(
            "SELECT p.id, p.folder_id, p.state, p.amount, p.payment_ceiling, p.term_months, "
            "p.offer_fixed_rate, p.offer_prime_margin, p.offer_linked_rate, p.created_at "
            "FROM mortgage_plans p JOIN checks c ON c.id = p.folder_id "
            "JOIN mortgage_folders f ON f.check_id = c.id "
            "WHERE c.user_id = 'planned-copy'"
        ).fetchall()
        tracks = conn.execute(
            "SELECT t.position, t.name, c.user_id, p.folder_id FROM mortgage_tracks t "
            "JOIN checks c ON c.id = t.check_id JOIN mortgage_plans p ON p.id = t.plan_id "
            "WHERE t.plan_id = %s ORDER BY t.position",
            (copied[0],),
        ).fetchall()
        kept = conn.execute(
            "SELECT count(*) FROM mortgage_tracks WHERE plan_id = %s", (plan,)
        ).fetchone()
    new_plan, new_folder = copied[:2]
    assert new_plan != plan and new_folder != folder
    assert copied[2:] == (
        "offered",
        Decimal(1000000),
        Decimal(7500),
        186,
        Decimal("4.92"),
        Decimal("-0.29"),
        Decimal("3.59"),
        AT,
    )
    assert tracks == [
        (1, "מסלול 1", "planned-copy", new_folder),
        (3, None, "planned-copy", new_folder),
    ]
    assert kept == (2,)
