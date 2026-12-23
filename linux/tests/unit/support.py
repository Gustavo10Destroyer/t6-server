"""Utilidades comuns dos testes unitários (somente stdlib)."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
SUPERVISOR_DIR = SRC / "t6-supervisor"
for entry in (str(SUPERVISOR_DIR), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from config import Paths  # noqa: E402

VALID_CFG = """\
set sv_hostname "Teste"
set g_log "logs/test.log"
set g_logSync 2
set rcon_password "senha-teste"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
set sv_maprotation "execgts tdm.cfg map mp_turbine"
"""


def write_file(path: Path, content: str = "", mode: int | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


def write_bytes(path: Path, content: bytes = b"") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def make_baseline(dist: Path) -> None:
    write_file(dist / "plutonium" / "dvar_descriptions.json", "{}")
    write_file(dist / "plutonium" / "unlockstats_mp", "x")
    write_file(dist / "raw" / "scripts" / "mp" / "ranked.gsc", "//mp")
    write_file(dist / "raw" / "scripts" / "zm" / "ranked.gsc", "//zm")
    write_file(dist / "zone" / "plutonium_mp.ff", "ff")
    write_file(dist / "gamesettings" / "tdm.cfg", "set scr_tdm_scorelimit 7500\n")
    write_file(dist / "recipes" / "mp" / "TDM_default.dsr", "//dsr\n")
    write_file(dist / "scripts" / "_integration_base.gsc", "//base\n")
    write_file(dist / "scripts" / "_integration_shared.gsc", "//shared\n")
    write_file(dist / "scripts" / "_integration_t6.gsc", "//t6\n")
    write_file(dist / "scripts" / "zm" / "_integration_t6zm_helper.gsc", "//zm\n")


def make_game_dir(game: Path) -> None:
    write_file(game / "zone" / "all" / "mp_turbine.ff", "ff")
    write_file(game / "zone" / "all" / "zm_transit.ff", "ff")
    write_file(game / "zone" / "english" / "en_common.ff", "ff")


def make_fake_wine(bin_dir: Path) -> None:
    """Cria executáveis falsos de wine/wineserver/wineboot no PATH de teste."""
    script = """#!/usr/bin/env python3
import os, sys, time
from pathlib import Path

mode = os.environ.get("T6_TEST_FAKE_MODE", "healthy")
log_name = os.environ.get("T6_TEST_FAKE_LOG", "")
trigger = os.environ.get("T6_TEST_QUIT_TRIGGER", "")

def append(text):
    if not log_name:
        return
    with open(log_name, "ab", buffering=0) as handle:
        handle.write(text.encode("ascii"))

if mode == "crash":
    time.sleep(0.05)
    sys.exit(3)

if mode == "no_heartbeat":
    while True:
        time.sleep(0.05)

if mode == "map_change":
    time.sleep(0.1)
    append("T6_WATCHDOG_HEARTBEAT 1\\r\\n")
    time.sleep(0.1)
    append("ShutdownGame: fake\\r\\n")
    while True:
        time.sleep(0.05)

seq = 0
append("T6_WATCHDOG_HEARTBEAT 1\\r\\n")
seq = 1
while True:
    if trigger and Path(trigger).exists():
        append("ShutdownGame: fake\\r\\n")
        sys.exit(0)
    if mode != "freeze":
        seq += 1
        append(f"T6_WATCHDOG_HEARTBEAT {seq}\\r\\n")
    time.sleep(0.05)
"""
    wine = write_file(bin_dir / "wine", script, mode=0o755)
    write_file(bin_dir / "wineserver", "#!/bin/sh\nexit 0\n", mode=0o755)
    write_file(bin_dir / "wineboot", "#!/bin/sh\nexit 0\n", mode=0o755)
    return wine


def make_paths(root: Path) -> Paths:
    root = Path(root)
    return Paths(
        plutonium_dir=str(root / "plutonium"),
        data_dir=str(root / "data"),
        config_dir=str(root / "config"),
        game_dir=str(root / "game"),
        shared_dir=str(root / "shared"),
        run_dir=str(root / "run"),
        heartbeat_src=str(root / "heartbeat.gsc"),
        wineprefix=str(root / "run" / "wineprefix"),
    )


def setup_instance(root: Path, cfg: str = VALID_CFG, env_extra: dict | None = None) -> tuple[Paths, dict]:
    """Cria uma instância completa de teste (sem depender de Wine real)."""
    root = Path(root)
    paths = make_paths(root)
    make_baseline(Path(paths.storage_dist))
    make_game_dir(Path(paths.game_dir))
    write_file(Path(paths.config_dir) / "server.cfg", cfg)
    write_file(Path(paths.heartbeat_src), "main() {}\ninit() {}\n")
    bin_dir = root / "bin"
    make_fake_wine(bin_dir)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "T6_MODE": "t6mp",
        "SERVER_CFG": "server.cfg",
        "LAN_MODE": "1",
    }
    if env_extra:
        env.update(env_extra)
    return paths, env


def tree_snapshot(root: Path) -> dict[str, tuple[int, bytes | None]]:
    """Snapshot simples de nomes, modos e conteúdo de arquivos regulares."""
    result = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        for name in filenames:
            path = Path(dirpath) / name
            st = path.lstat()
            if stat.S_ISREG(st.st_mode):
                result[str(path.relative_to(root))] = (stat.S_IMODE(st.st_mode), path.read_bytes())
            else:
                result[str(path.relative_to(root))] = (stat.S_IMODE(st.st_mode), None)
    return result
