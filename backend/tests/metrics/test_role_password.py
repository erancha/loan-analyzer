"""A metrics role's password reaches Postgres only as its SCRAM verifier, which signs the role in
with the password itself."""

import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from .conftest import GUEST

VERIFIER_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "lib" / "scram_verifier.py"


def _verifier(password: str) -> str:
    return subprocess.run(
        [sys.executable, str(VERIFIER_SCRIPT)],
        input=password,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def test_the_verifier_holds_no_password() -> None:
    verifier = _verifier("s3cret-Pass")
    assert verifier.startswith("SCRAM-SHA-256$4096:")
    assert "s3cret-Pass" not in verifier


def test_two_verifiers_of_one_password_differ_by_their_salt() -> None:
    assert _verifier("same") != _verifier("same")


def test_a_role_given_the_verifier_signs_in_with_the_password(metrics_db: str) -> None:
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute(f"ALTER ROLE {GUEST} PASSWORD '{_verifier('s3cret-Pass')}'")
    guest = make_conninfo(metrics_db, user=GUEST, password="s3cret-Pass")
    with psycopg.connect(guest) as conn:
        assert conn.execute("SELECT current_user").fetchone() == (GUEST,)
    wrong = make_conninfo(metrics_db, user=GUEST, password="other")
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(wrong)
