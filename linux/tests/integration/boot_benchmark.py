#!/usr/bin/env python3
"""Benchmark de boot e reinício de mapa do t6-server com marcadores GSC.

Cria um deployment temporário (fora de docker-compose.yml/instances locais),
inicia MP e/ou ZM com os mapas dos exemplos, mede os marcos de log e remove tudo
ao final. Requer Docker Linux/AMD64, imagem t6-server:latest e linux/game real.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

LINUX_ROOT = Path(__file__).resolve().parents[2]
GSC_SOURCE = Path(__file__).resolve().with_name("boot_benchmark.gsc")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
GSC_NAME = "t6_boot_benchmark.gsc"

SERVICES = {
    "mp": {
        "service": "bench-mp",
        "mode": "t6mp",
        "map": "mp_turbine",
        "rotation": "execgts tdm.cfg map mp_turbine",
        "maxclients": 18,
        "log_name": "bench-mp.log",
        "ip": "{prefix}.11",
    },
    "zm": {
        "service": "bench-zm",
        "mode": "t6zm",
        "map": "zm_transit",
        "rotation": "execgts zm_classic_transit.cfg map zm_transit",
        "maxclients": 4,
        "log_name": "bench-zm.log",
        "ip": "{prefix}.12",
    },
}


def free_udp_port(used: set[int]) -> int:
    while True:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        finally:
            sock.close()
        if port not in used and port != 3074 and port >= 1024:
            used.add(port)
            return port


def existing_networks() -> list[ipaddress.IPv4Network]:
    result = subprocess.run(
        ["docker", "network", "ls", "-q"], capture_output=True, text=True, check=False
    )
    ids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not ids:
        return []
    inspect = subprocess.run(
        ["docker", "network", "inspect", *ids], capture_output=True, text=True, check=False
    )
    if inspect.returncode != 0:
        return []
    try:
        data = json.loads(inspect.stdout)
    except json.JSONDecodeError:
        return []
    networks = []
    for entry in data:
        for config in (entry.get("IPAM") or {}).get("Config") or []:
            subnet = config.get("Subnet")
            if subnet:
                try:
                    networks.append(ipaddress.ip_network(subnet, strict=False))
                except ValueError:
                    pass
    return networks


def pick_subnet() -> ipaddress.IPv4Network:
    existing = existing_networks()
    candidates = [
        ipaddress.ip_network("172.30.0.0/24"),
        ipaddress.ip_network("172.31.0.0/24"),
    ]
    rng = secrets.SystemRandom()
    while len(candidates) < 30:
        candidates.append(
            ipaddress.ip_network(f"10.{rng.randint(128, 250)}.{rng.randint(1, 250)}.0/24")
        )
    for candidate in candidates:
        if not any(candidate.overlaps(net) for net in existing):
            return candidate
    raise RuntimeError("não foi possível escolher uma subnet Docker livre")


def parse_docker_time(raw: str) -> float:
    match = re.match(
        r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(?:Z|\+00:00)$", raw
    )
    if not match:
        raise RuntimeError(f"timestamp Docker inesperado: {raw}")
    base = datetime.strptime(match.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    frac = float("0." + match.group(2)) if match.group(2) else 0.0
    return base.timestamp() + frac


def delta(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return round(b - a, 4)


class LineMonitor:
    def __init__(self, path: Path, initial_offset: int | None = None):
        self.path = path
        if initial_offset is None:
            try:
                initial_offset = path.stat().st_size
            except FileNotFoundError:
                initial_offset = 0
        self.offset = initial_offset
        self.buffer = b""

    def poll(self) -> list[tuple[float, str]]:
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            return []
        if size < self.offset:
            self.offset = 0
            self.buffer = b""
        if size == self.offset:
            return []
        with open(self.path, "rb") as handle:
            handle.seek(self.offset)
            data = handle.read()
            self.offset = handle.tell()
        if not data:
            return []
        now = time.time()
        data = self.buffer + data
        parts = data.split(b"\n")
        self.buffer = parts.pop()
        events = []
        for raw in parts:
            line = ANSI_RE.sub("", raw.decode("utf-8", errors="replace")).rstrip("\r")
            events.append((now, line))
        return events


def relevant(line: str) -> bool:
    return any(
        token in line
        for token in (
            "T6_BENCH_",
            "ShutdownGame:",
            "InitGame:",
            "GSC Executed",
            "GSC Error",
        )
    )


def wait_for_marker(
    monitor: LineMonitor, marker: str, timeout: float
) -> tuple[float, list[tuple[float, str]]]:
    deadline = time.monotonic() + timeout
    seen: list[tuple[float, str]] = []
    while time.monotonic() < deadline:
        for when, line in monitor.poll():
            if relevant(line):
                seen.append((when, line))
            if marker in line:
                return when, seen
        time.sleep(0.005)
    tail = "\n".join(line for _, line in seen[-20:])
    raise TimeoutError(f"timeout aguardando {marker}; últimas linhas relevantes:\n{tail}")


def first_time(events: list[tuple[float, str]], token: str) -> float | None:
    for when, line in events:
        if token in line:
            return when
    return None


class Bench:
    def __init__(self, workdir: Path, project: str, image: str, game_dir: Path, subnet: ipaddress.IPv4Network):
        self.workdir = workdir
        self.project = project
        self.image = image
        self.game_dir = game_dir
        self.subnet = subnet
        self.gateway = f"{list(subnet.hosts())[0]}"
        self.compose_file = workdir / "docker-compose.yml"
        self.password = secrets.token_hex(24)
        self.used_ports: set[int] = set()
        self.ports: dict[str, tuple[int, int]] = {}

    def compose(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        cmd = [
            "docker", "compose", "-f", str(self.compose_file), "-p", self.project, *args
        ]
        result = subprocess.run(
            cmd, cwd=self.workdir, capture_output=True, text=True, check=False
        )
        if check and result.returncode != 0:
            raise RuntimeError(
                f"docker compose {' '.join(args)} falhou rc={result.returncode}: "
                f"{(result.stderr or result.stdout).strip()}"
            )
        return result

    def setup(self, selected: list[str]) -> None:
        if not GSC_SOURCE.is_file():
            raise RuntimeError(f"GSC do benchmark não encontrado: {GSC_SOURCE}")
        if not self.game_dir.is_dir():
            raise RuntimeError(f"diretório do jogo não encontrado: {self.game_dir}")

        self.workdir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.workdir, 0o755)
        shared_scripts = self.workdir / "shared" / "scripts"
        shared_scripts.mkdir(parents=True, exist_ok=True)
        os.chmod(self.workdir / "shared", 0o755)
        os.chmod(shared_scripts, 0o755)
        shutil.copyfile(GSC_SOURCE, shared_scripts / GSC_NAME)
        os.chmod(shared_scripts / GSC_NAME, 0o644)

        prefix = ".".join(str(self.subnet.network_address).split(".")[:3])
        for key in selected:
            cfg = SERVICES[key]
            cfg_dir = self.workdir / "instances" / cfg["service"] / "config"
            data_dir = self.workdir / "instances" / cfg["service"] / "data"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            data_dir.mkdir(parents=True, exist_ok=True)
            for directory in (self.workdir / "instances", self.workdir / "instances" / cfg["service"], cfg_dir, data_dir):
                os.chmod(directory, 0o755)
            shutil.chown(self.workdir / "instances", 1000, 1000)
            shutil.chown(self.workdir / "instances" / cfg["service"], 1000, 1000)
            shutil.chown(data_dir, 1000, 1000)

            net_port = free_udp_port(self.used_ports)
            demonware_port = free_udp_port(self.used_ports)
            self.ports[cfg["service"]] = (net_port, demonware_port)
            cfg_file = cfg_dir / "server.cfg"
            cfg_text = (
                f'set sv_hostname "T6 Bench {key.upper()}"\n'
                f'set sv_maxclients {cfg["maxclients"]}\n'
                f'set g_log "logs/{cfg["log_name"]}"\n'
                "set g_logSync 2\n"
                f'set rcon_password "{self.password}"\n'
                "set rcon_localhost_bypass 0\n"
                'rconWhitelistAdd "127.0.0.1"\n'
                f'rconWhitelistAdd "{self.gateway}"\n'
                f'set sv_maprotation "{cfg["rotation"]}"\n'
            )
            cfg_file.write_text(cfg_text, encoding="utf-8")
            os.chmod(cfg_file, 0o600)
            shutil.chown(cfg_file, 1000, 1000)

        service_yaml = []
        for key in selected:
            cfg = SERVICES[key]
            net_port, demonware_port = self.ports[cfg["service"]]
            ip = cfg["ip"].format(prefix=prefix)
            service_yaml.append(
                f"""  {cfg['service']}:
    image: {self.image}
    restart: "no"
    stop_grace_period: 30s
    environment:
      T6_MODE: "{cfg['mode']}"
      SERVER_CFG: "server.cfg"
      NET_PORT: "{net_port}"
      LAN_MODE: "1"
      HEARTBEAT_TIMEOUT: "15"
      STARTUP_TIMEOUT: "120"
      MAP_LOAD_TIMEOUT: "60"
      STOP_GRACE_PERIOD: "15"
    ports:
      - "{net_port}:{net_port}/udp"
      - "{demonware_port}:3074/udp"
    volumes:
      - "{self.game_dir}:/game:ro"
      - "./instances/{cfg['service']}/config:/config:ro"
      - "./instances/{cfg['service']}/data:/data"
      - "./shared:/shared:ro"
    networks:
      t6bench:
        ipv4_address: {ip}
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
"""
            )
        compose_text = (
            f"name: {self.project}\nservices:\n"
            + "".join(service_yaml)
            + f"""networks:
  t6bench:
    ipam:
      config:
        - subnet: {self.subnet}
          gateway: {self.gateway}
"""
        )
        self.compose_file.write_text(compose_text, encoding="utf-8")
        os.chmod(self.compose_file, 0o644)
        self.compose("config", "--quiet")

    def container_id(self, service: str) -> str:
        result = self.compose("ps", "-q", service)
        cid = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        if not cid:
            raise RuntimeError(f"container não encontrado para {service}")
        return cid

    def inspect_started(self, cid: str) -> float:
        result = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.StartedAt}}", cid],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"docker inspect falhou: {result.stderr.strip()}")
        return parse_docker_time(result.stdout.strip())

    def parse_supervisor_phases(self, cid: str) -> dict:
        result = subprocess.run(
            ["docker", "logs", "--timestamps", cid],
            capture_output=True, text=True, check=False,
        )
        raw_lines = (result.stdout or "").splitlines() + (result.stderr or "").splitlines()
        wineprefix_ts = None
        wineboot_reported = None
        spawn_ts = None
        for line in sorted(raw_lines):
            if not line:
                continue
            try:
                ts = parse_docker_time(line.split(" ", 1)[0])
            except (ValueError, RuntimeError):
                continue
            if "WINEPREFIX inicializado" in line and wineprefix_ts is None:
                wineprefix_ts = ts
                match = re.search(r"\((\d+\.\d+)s\)", line)
                if match:
                    wineboot_reported = float(match.group(1))
            if "servidor iniciado" in line and spawn_ts is None:
                spawn_ts = ts
        return {
            "wineprefix": wineprefix_ts,
            "spawn": spawn_ts,
            "wineboot_reported_s": wineboot_reported,
        }

    def send_rcon(self, port: int, command: str) -> float:
        payload = (
            b"\xff\xff\xff\xffrcon "
            + self.password.encode("utf-8")
            + b" "
            + command.encode("utf-8")
            + b"\0"
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.5)
            sent_at = time.time()
            sock.sendto(payload, ("127.0.0.1", int(port)))
            try:
                sock.recvfrom(4096)
            except (socket.timeout, OSError):
                pass
            return sent_at
        finally:
            sock.close()

    def run_once(self, key: str) -> dict:
        cfg = SERVICES[key]
        service = cfg["service"]
        log_path = (
            self.workdir / "instances" / service / "data" / "main" / "logs" / cfg["log_name"]
        )
        net_port, _demonware_port = self.ports[service]

        self.compose("rm", "-sf", service, check=False)
        monitor = LineMonitor(log_path)
        up_called = time.time()
        self.compose("up", "-d", "--no-build", service)
        cid = self.container_id(service)
        started_at = self.inspect_started(cid)
        init_at, cold_seen = wait_for_marker(monitor, "T6_BENCH_INIT", 120.0)
        time.sleep(1.0)

        restart_monitor = LineMonitor(log_path)
        sent_at = self.send_rcon(net_port, "map_rotate")
        restart_init_at, restart_seen = wait_for_marker(
            restart_monitor, "T6_BENCH_INIT", 60.0
        )

        cold_initgame = first_time(cold_seen, "InitGame:")
        cold_main = first_time(cold_seen, "T6_BENCH_MAIN")
        restart_shutdown = first_time(restart_seen, "ShutdownGame:")
        restart_initgame = first_time(restart_seen, "InitGame:")
        restart_main = first_time(restart_seen, "T6_BENCH_MAIN")
        phases = self.parse_supervisor_phases(cid)
        wineprefix_ts = phases["wineprefix"]
        spawn_ts = phases["spawn"]

        result = {
            "service": service,
            "map": cfg["map"],
            "cold": {
                "container_start_to_init_s": delta(started_at, init_at),
                "compose_up_call_to_init_s": delta(up_called, init_at),
                "wineboot_reported_s": phases["wineboot_reported_s"],
                "container_start_to_spawn_s": delta(started_at, spawn_ts),
                "container_start_to_initgame_s": delta(started_at, cold_initgame),
                "spawn_to_initgame_s": delta(spawn_ts, cold_initgame),
                "spawn_to_init_s": delta(spawn_ts, init_at),
                "container_start_to_main_s": delta(started_at, cold_main),
                "main_to_init_s": delta(cold_main, init_at),
                "initgame_to_init_s": delta(cold_initgame, init_at),
                "main_present": cold_main is not None,
            },
            "restart": {
                "rcon_send_to_init_s": delta(sent_at, restart_init_at),
                "rcon_send_to_shutdown_s": delta(sent_at, restart_shutdown),
                "rcon_send_to_initgame_s": delta(sent_at, restart_initgame),
                "shutdown_to_init_s": delta(restart_shutdown, restart_init_at),
                "shutdown_to_initgame_s": delta(restart_shutdown, restart_initgame),
                "initgame_to_init_s": delta(restart_initgame, restart_init_at),
                "main_to_init_s": delta(restart_main, restart_init_at),
                "main_present": restart_main is not None,
            },
        }
        self.compose("rm", "-sf", service, check=False)
        return result


def summarize(values: list[float]) -> dict:
    values = sorted(values)
    n = len(values)
    return {
        "n": n,
        "min": round(values[0], 4),
        "median": round(
            values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2, 4
        ),
        "mean": round(sum(values) / n, 4),
        "max": round(values[-1], 4),
        "values": [round(v, 4) for v in values],
    }


def aggregate(runs: list[dict]) -> dict:
    out = {"runs": len(runs), "cold": {}, "restart": {}}
    for phase in ("cold", "restart"):
        for key in runs[0][phase]:
            vals = [run[phase][key] for run in runs]
            if isinstance(vals[0], bool):
                out[phase][key] = all(vals)
            elif any(value is None for value in vals):
                out[phase][key] = None
            else:
                out[phase][key] = summarize(vals)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3, help="medições por serviço")
    parser.add_argument(
        "--warmup", type=int, default=1, help="execuções descartadas antes das medições"
    )
    parser.add_argument("--services", nargs="+", choices=["mp", "zm"], default=["mp", "zm"])
    parser.add_argument("--image", default="t6-server:latest")
    parser.add_argument("--game-dir", default=str(LINUX_ROOT / "game"))
    parser.add_argument("--output", default=None, help="arquivo JSON de saída")
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args()
    if args.runs < 1 or args.warmup < 0:
        parser.error("--runs deve ser >= 1 e --warmup >= 0")

    project = f"t6-boot-bench-{os.getpid()}"
    workdir = Path(tempfile.mkdtemp(prefix="t6-boot-bench-"))
    subnet = pick_subnet()
    bench = Bench(workdir, project, args.image, Path(args.game_dir).resolve(), subnet)
    output: dict = {
        "environment": {
            "image": args.image,
            "runs_per_service": args.runs,
            "warmup_runs": args.warmup,
            "maps": {key: SERVICES[key]["map"] for key in args.services},
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
        "results": {},
    }
    try:
        bench.setup(args.services)
        image_result = subprocess.run(
            ["docker", "image", "inspect", args.image, "--format", "{{.Id}} {{.Architecture}}"],
            capture_output=True, text=True, check=False,
        )
        output["environment"]["image_info"] = image_result.stdout.strip()

        for key in args.services:
            for warm_index in range(args.warmup):
                print(f"[{key}] warmup {warm_index + 1}/{args.warmup}", flush=True)
                bench.run_once(key)
            runs = []
            for index in range(args.runs):
                print(f"[{key}] run {index + 1}/{args.runs}", flush=True)
                run = bench.run_once(key)
                runs.append(run)
                print(json.dumps(run, ensure_ascii=False), flush=True)
            output["results"][key] = {"summary": aggregate(runs), "raw": runs}
    finally:
        bench.compose("down", check=False)
        if not args.keep_workdir:
            shutil.rmtree(workdir, ignore_errors=True)
        else:
            print(f"workdir preservado em {workdir}", file=sys.stderr)

    print("\n=== SUMMARY ===")
    for key, data in output["results"].items():
        print(key)
        print(json.dumps(data["summary"], indent=2, ensure_ascii=False))
    if args.output:
        out_path = Path(args.output)
        out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"resultados salvos em {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
