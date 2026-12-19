"""Runs a Postgres client inside the test database's own container, for tests of the SQL the
scripts feed to psql, pg_dump and pg_restore there."""

import re
import subprocess


def database_user(dsn: str) -> str:
    user = re.search(r"//([^:@]+)", dsn)
    assert user is not None, dsn
    return user[1]


def database_name(dsn: str) -> str:
    return dsn.rsplit("/", 1)[1].split("?")[0]


def in_database_container(dsn: str, *command: str, stdin: bytes | None = None) -> bytes:
    """Finds the container by the dsn's published port, so the client is the server's version
    and reaches it locally; a failed command fails the test with its stderr."""
    port = re.search(r":(\d+)/", dsn)
    assert port is not None, dsn
    listed = subprocess.run(
        ["docker", "ps", "--format", "{{.ID}} {{.Ports}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    [container] = [line.split()[0] for line in listed if f":{port[1]}->" in line]
    done = subprocess.run(
        ["docker", "exec", "-i", container, *command],
        input=stdin,
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout
