"""Publicação atômica do status.json e construção do payload de estado."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

SCHEMA_VERSION = 1
VALID_STATES = ("STARTING", "HEALTHY", "LOADING_MAP", "UNHEALTHY", "STOPPING")


def iso_utc(ts: float) -> str:
    """Converte timestamp Unix em ISO-8601 UTC com milissegundos."""
    return (
        datetime.fromtimestamp(ts, tz=timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def atomic_write_json(path: str, payload: dict, mode: int = 0o644) -> None:
    """Escreve JSON em arquivo temporário no mesmo diretório e troca atomicamente."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    data = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    # Persistência do rename no diretório (tmpfs pode não suportar fsync de dir).
    try:
        dfd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def build_payload(
    *,
    snapshot: dict,
    state: str | None = None,
    reason: str | None = None,
    pid: int | None,
    exit_code: int | None,
    mode: str,
    net_port: int,
    log_path: str,
    timeouts: dict,
    started_wall: float,
    updated_wall: float,
) -> dict:
    """Monta o documento publicado em status.json."""
    final_state = state if state is not None else snapshot["state"]
    final_reason = reason if reason is not None else snapshot["reason"]
    return {
        "schema_version": SCHEMA_VERSION,
        "state": final_state,
        "reason": final_reason,
        "pid": pid,
        "exit_code": exit_code,
        "mode": mode,
        "net_port": net_port,
        "log_path": log_path,
        "timeouts": timeouts,
        "started_at": iso_utc(started_wall),
        "started_at_unix": started_wall,
        "updated_at": iso_utc(updated_wall),
        "updated_at_unix": updated_wall,
        "last_heartbeat": snapshot.get("last_heartbeat"),
        "map_changes": snapshot.get("map_changes", 0),
    }
