#!/usr/bin/env python3
"""Healthcheck Docker: lê somente /run/t6/status.json publicado pelo supervisor."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

VALID_STATES = ("STARTING", "HEALTHY", "LOADING_MAP", "UNHEALTHY", "STOPPING")
HEALTHY_STATES = ("STARTING", "HEALTHY", "LOADING_MAP")
MAX_STATUS_BYTES = 64 * 1024
FUTURE_TOLERANCE = 5.0
DEFAULT_STATUS_FILE = "/run/t6/status.json"
DEFAULT_MAX_AGE = 15.0


def check_status(
    path: str = DEFAULT_STATUS_FILE,
    *,
    max_age: float = DEFAULT_MAX_AGE,
    now: float | None = None,
) -> tuple[bool, str]:
    """Retorna (ok, mensagem de uma linha)."""
    current = time.time() if now is None else now
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return False, f"status ausente: {path}"
    except OSError as exc:
        return False, f"status inacessível: {exc.strerror or exc}"
    if st.st_size > MAX_STATUS_BYTES:
        return False, f"status inválido: arquivo grande demais ({st.st_size} bytes)"
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"status ilegível: {exc}"
    except json.JSONDecodeError:
        return False, "status inválido: JSON malformado"
    if not isinstance(data, dict):
        return False, "status inválido: raiz não é objeto"
    if data.get("schema_version") != 1:
        return False, f"status inválido: schema_version={data.get('schema_version')!r}"
    state = data.get("state")
    if state not in VALID_STATES:
        return False, f"status inválido: state={state!r}"
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return False, "status inválido: reason vazio"
    updated = data.get("updated_at_unix")
    if isinstance(updated, bool) or not isinstance(updated, (int, float)):
        return False, "status inválido: updated_at_unix ausente"
    if not math.isfinite(float(updated)):
        return False, "status inválido: updated_at_unix não finito"
    age = current - float(updated)
    if age > max_age:
        return False, f"status desatualizado: idade {age:.1f}s > {max_age:.1f}s (state={state})"
    if age < -FUTURE_TOLERANCE:
        return False, f"status inválido: updated_at_unix no futuro ({-age:.1f}s)"
    if state in ("HEALTHY", "LOADING_MAP"):
        heartbeat = data.get("last_heartbeat")
        if not isinstance(heartbeat, dict):
            return False, f"status inválido: last_heartbeat ausente em {state}"
    if state in HEALTHY_STATES:
        return True, f"ok state={state} reason={reason} age={age:.1f}s"
    return False, f"state={state} reason={reason} age={age:.1f}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Healthcheck baseado em status.json")
    parser.add_argument("--status-file", default=DEFAULT_STATUS_FILE)
    parser.add_argument("--max-age", type=float, default=DEFAULT_MAX_AGE)
    args = parser.parse_args(argv)
    ok, message = check_status(args.status_file, max_age=args.max_age)
    stream = sys.stdout if ok else sys.stderr
    print(message, file=stream, flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
