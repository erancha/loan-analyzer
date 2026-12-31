"""sql-helper.sh --clone copies every check of one account to another with clone-person.sql, each
check as it is: a mortgage folder stays a folder, with its lender and its plan, a loan's check
keeps its loan, and the person's finances come along."""

import uuid
from datetime import UTC, date, datetime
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


def test_a_cloned_rolling_check_keeps_its_plan_and_a_recommendation_of_its_own_options(
    pg_url: str,
) -> None:
    dsn = libpq_dsn(pg_url)
    check, option = (str(uuid.uuid4()) for _ in range(2))
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO checks (id, user_id, created_at) VALUES (%s, 'rolling', %s)", (check, AT)
        )
        conn.execute(
            "INSERT INTO rolling_checks (check_id, price, own_capital, sale_price, months, "
            "purpose, payment_ceiling, ceiling_source) "
            "VALUES (%s, 150000, 50000, 90000, 48, 'רכב', 1500, 'stated')",
            (check,),
        )
        conn.execute(
            "INSERT INTO candidate_loans (check_id, id, loan, source, figures, created_at) "
            "VALUES (%s, %s, '{}', 'offer', '{}', %s)",
            (check, option, AT),
        )
        conn.execute(
            "INSERT INTO rolling_recommendations (check_id, data) VALUES (%s, "
            "jsonb_build_object('check_id', %s::text, 'preferred', %s::text))",
            (check, check, option),
        )
        conn.execute(
            "INSERT INTO taken_loans (check_id, offer_id, started_on, data, created_at) "
            "VALUES (%s, %s, '2026-11-01', '{}', %s)",
            (check, option, AT),
        )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=rolling", "-v", "to=rolling-copy"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        [copied] = conn.execute(
            "SELECT c.id, o.id, r.price, r.own_capital, r.sale_price, r.months, r.purpose, "
            "r.payment_ceiling, r.ceiling_source, d.data FROM checks c "
            "JOIN rolling_checks r ON r.check_id = c.id "
            "JOIN rolling_recommendations d ON d.check_id = c.id "
            "JOIN candidate_loans o ON o.check_id = c.id WHERE c.user_id = 'rolling-copy'"
        ).fetchall()
    new_check, new_option = copied[:2]
    assert new_check != check and new_option != option
    assert copied[2:9] == (150000, 50000, 90000, 48, "רכב", 1500, "stated")
    assert copied[9] == {"check_id": new_check, "preferred": new_option}
    with psycopg.connect(dsn) as conn:
        taken = conn.execute(
            "SELECT offer_id, started_on FROM taken_loans WHERE check_id = %s", (new_check,)
        ).fetchall()
    assert taken == [(new_option, date(2026, 11, 1))]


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
