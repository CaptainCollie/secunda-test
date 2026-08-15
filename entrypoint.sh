#!/bin/sh
set -e

python - <<'PY'
import os
import socket
import sys
import time


def parse(dsn: str) -> tuple[str, int]:
    rest = dsn.split("://", 1)[1]
    host_port = rest.split("/", 1)[0].rsplit("@", 1)[-1]
    if ":" in host_port:
        host, port = host_port.rsplit(":", 1)
        return host, int(port)
    default = 5672 if "amqp" in dsn else 5432
    return host_port, default


def ready(targets: list[str]) -> bool:
    for dsn in targets:
        host, port = parse(dsn)
        try:
            with socket.create_connection((host, port), timeout=2):
                pass
        except OSError:
            return False
    return True


targets = [os.environ["DATABASE_URL"], os.environ["RABBITMQ_URL"]]
deadline = time.time() + 120
while time.time() < deadline:
    if ready(targets):
        sys.exit(0)
    print("waiting for database and rabbitmq...", flush=True)
    time.sleep(2)

print("database and rabbitmq not reachable within 120s", file=sys.stderr)
sys.exit(1)
PY

exec "$@"
