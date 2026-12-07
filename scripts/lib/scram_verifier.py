"""Turns a password read from stdin into the SCRAM-SHA-256 verifier Postgres stores for it.

Postgres accepts the verifier in ALTER ROLE ... PASSWORD in place of the password, and signs the
role in with the password itself, so the password never reaches the server, nor any server log
that records the statement (log_statement, or a failed statement's text).
"""

import base64
import hashlib
import hmac
import os
import sys

# Postgres's own default (scram_iterations).
ITERATIONS = 4096


def verifier(password: str) -> str:
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    client_key = hmac.digest(salted, b"Client Key", "sha256")
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.digest(salted, b"Server Key", "sha256")

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode()

    return f"SCRAM-SHA-256${ITERATIONS}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


if __name__ == "__main__":
    print(verifier(sys.stdin.read().rstrip("\n")))
