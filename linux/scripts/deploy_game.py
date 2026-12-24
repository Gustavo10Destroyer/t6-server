#!/usr/bin/env python3
"""Copia para linux/game somente os arquivos do BO2 necessários ao servidor T6."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = ROOT / "game"
REQUIRED_ROOT_FILES = (
    "binkw32.dll",
    "localization_mp.txt",
    "localization_zm.txt",
)
ZONE_NAMES = ("all", "english")
CAMPAIGN_MARKERS = ("_rts_", "_tut_", "_cmp_")
MODE_TOKEN_RE = re.compile(r"(?:^|_)(?:mp|zm)(?:_|$)")
WINDOWS_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
WINDOWS_MOUNT_RE = re.compile(r"^/mnt/[A-Za-z](?:/|$)")
PLACEHOLDER_NAMES = {".gitkeep"}


class DeployError(RuntimeError):
    pass


@dataclass(frozen=True)
class PlannedFile:
    src: Path
    rel: Path
    size: int


@dataclass
class DeploymentPlan:
    files: list[PlannedFile]
    skipped_ipak: int = 0
    skipped_campaign: int = 0
    skipped_other: int = 0

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.files)

    @property
    def skipped_total(self) -> int:
        return self.skipped_ipak + self.skipped_campaign + self.skipped_other


@dataclass(frozen=True)
class DeployResult:
    dest: Path
    files: int
    bytes: int
    skipped_ipak: int
    skipped_campaign: int
    skipped_other: int
    dry_run: bool = False


def format_bytes(value: int) -> str:
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{value} B"


def skip_reason(zone_name: str, filename: str) -> str | None:
    lower = filename.lower()
    if lower.endswith(".ipak"):
        return "ipak"
    if zone_name == "all" and lower.startswith(("weapons.", "weapon_")):
        if lower.endswith((".ff", ".clump")):
            return None
    if not lower.endswith(".ff"):
        return "other"
    stem = lower[:-3]
    if any(marker in stem for marker in CAMPAIGN_MARKERS):
        return "campaign"
    if MODE_TOKEN_RE.search(stem):
        return None
    return "campaign"


def resolve_source_path(raw: str) -> Path:
    text = raw.strip().strip('"')
    if not text:
        raise DeployError("informe o diretório da instalação do BO2")
    candidate = Path(os.path.expanduser(text))
    if candidate.is_dir():
        return candidate.resolve()
    if os.name != "nt" and (WINDOWS_PATH_RE.match(text) or text.startswith("\\\\")):
        wslpath = shutil.which("wslpath")
        if not wslpath:
            raise DeployError(
                "caminho do Windows informado, mas wslpath não está disponível; "
                "use o caminho no WSL, como /mnt/d/..."
            )
        completed = subprocess.run(
            [wslpath, "-u", text],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        converted = completed.stdout.strip()
        if completed.returncode != 0 or not converted:
            detail = completed.stderr.strip() or f"rc={completed.returncode}"
            raise DeployError(f"não foi possível converter o caminho {text}: {detail}")
        path = Path(converted)
        if path.is_dir():
            return path.resolve()
        raise DeployError(f"diretório do jogo não encontrado: {converted} (convertido de {text})")
    raise DeployError(f"diretório do jogo não encontrado: {text}")


def build_plan(source: Path) -> DeploymentPlan:
    source = Path(source)
    if not source.is_dir():
        raise DeployError(f"diretório do jogo não encontrado: {source}")

    missing: list[str] = []
    root_files: list[PlannedFile] = []
    for name in REQUIRED_ROOT_FILES:
        path = source / name
        if path.is_file():
            root_files.append(PlannedFile(path, Path(name), path.stat().st_size))
        else:
            missing.append(name)
    for zone_name in ZONE_NAMES:
        zone_dir = source / "zone" / zone_name
        if not zone_dir.is_dir():
            missing.append(f"zone/{zone_name}")
    if missing:
        raise DeployError(
            "diretório não parece ser uma instalação completa do BO2; faltam: "
            + ", ".join(missing)
        )

    plan = DeploymentPlan(files=list(root_files))
    for zone_name in ZONE_NAMES:
        zone_dir = source / "zone" / zone_name
        kept = 0
        entries = sorted(os.scandir(zone_dir), key=lambda entry: entry.name.lower())
        for entry in entries:
            if not entry.is_file():
                continue
            reason = skip_reason(zone_name, entry.name)
            if reason == "ipak":
                plan.skipped_ipak += 1
                continue
            if reason == "campaign":
                plan.skipped_campaign += 1
                continue
            if reason == "other":
                plan.skipped_other += 1
                continue
            stat = entry.stat()
            plan.files.append(
                PlannedFile(Path(entry.path), Path("zone") / zone_name / entry.name, stat.st_size)
            )
            kept += 1
        if kept == 0:
            raise DeployError(
                f"nenhum fastfile de MP/ZM encontrado em {zone_dir}; "
                "verifique se a instalação do BO2 está completa"
            )
    return plan


def _finalize_permissions(root: Path) -> None:
    os.chmod(root, 0o755)
    for current, dirs, files in os.walk(root):
        for name in dirs:
            os.chmod(os.path.join(current, name), 0o755)
        for name in files:
            os.chmod(os.path.join(current, name), 0o644)


def _is_placeholder(path: Path) -> bool:
    return path.name in PLACEHOLDER_NAMES and path.is_file() and not path.is_symlink()


def _has_real_entries(directory: Path) -> bool:
    return any(not _is_placeholder(entry) for entry in directory.iterdir())


def _replace_destination(staging: Path, dest: Path, force: bool) -> None:
    backup: Path | None = None
    if dest.exists():
        if dest.is_symlink() or not dest.is_dir():
            raise DeployError(f"diretório de destino inválido: {dest}")
        if _has_real_entries(dest) and not force:
            raise DeployError(
                f"diretório de destino já existe e não está vazio: {dest}; "
                "use --force para substituir"
            )
        backup = dest.with_name(f".{dest.name}.backup-{os.getpid()}")
        if backup.exists():
            if backup.is_dir() and not backup.is_symlink():
                shutil.rmtree(backup)
            else:
                backup.unlink()
        os.replace(dest, backup)
    try:
        os.replace(staging, dest)
    except OSError:
        if backup is not None and backup.exists() and not dest.exists():
            os.replace(backup, dest)
            backup = None
        raise
    if backup is not None and backup.exists():
        if backup.is_dir() and not backup.is_symlink():
            shutil.rmtree(backup)
        else:
            backup.unlink()


def deploy_game(
    source: Path,
    dest: Path = DEFAULT_DEST,
    *,
    force: bool = False,
    dry_run: bool = False,
    log=print,
) -> DeployResult:
    source = Path(source).resolve()
    dest = Path(os.path.abspath(os.path.expanduser(str(dest))))
    if os.name != "nt" and WINDOWS_MOUNT_RE.match(dest.as_posix()):
        raise DeployError(
            f"diretório de destino está no filesystem do Windows ({dest}); "
            "execute o script a partir do clone no WSL (ex.: ~/t6-server/linux) "
            "ou passe --dest ~/t6-server/linux/game"
        )
    plan = build_plan(source)

    if dest == source or source in dest.parents or dest in source.parents:
        raise DeployError(f"diretório de destino não pode ficar dentro/sobre a origem: {dest}")

    if dest.exists() and (dest.is_symlink() or not dest.is_dir()):
        raise DeployError(f"diretório de destino inválido: {dest}")

    dest_existing = dest.exists() and _has_real_entries(dest)
    placeholders = (
        [entry for entry in dest.iterdir() if _is_placeholder(entry)]
        if dest.exists()
        else []
    )
    if not dry_run:
        if dest_existing and not force:
            raise DeployError(
                f"diretório de destino já existe e não está vazio: {dest}; "
                "use --force para substituir"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".game-deploy-", dir=str(dest.parent)))
        try:
            log(f"Copiando {len(plan.files)} arquivo(s) ({format_bytes(plan.total_bytes)}) de {source} para {dest}...")
            for item in plan.files:
                target = staging / item.rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item.src, target)
                log(f"  {item.rel.as_posix()} ({format_bytes(item.size)})")
            for placeholder in placeholders:
                shutil.copy2(placeholder, staging / placeholder.name)
            _finalize_permissions(staging)
            _replace_destination(staging, dest, force)
            staging = None
        finally:
            if staging is not None and staging.exists():
                shutil.rmtree(staging)

    result = DeployResult(
        dest=dest,
        files=len(plan.files),
        bytes=plan.total_bytes,
        skipped_ipak=plan.skipped_ipak,
        skipped_campaign=plan.skipped_campaign,
        skipped_other=plan.skipped_other,
        dry_run=dry_run,
    )
    if dry_run:
        log(
            f"Simulação: {result.files} arquivo(s), {format_bytes(result.bytes)}; "
            f"ignorados em zone/: ipak={result.skipped_ipak}, "
            f"campanha/outros={result.skipped_campaign}, não-FF={result.skipped_other}"
        )
    else:
        log(
            f"Deploy concluído em {dest}: {result.files} arquivo(s), "
            f"{format_bytes(result.bytes)}; ignorados em zone/: "
            f"ipak={result.skipped_ipak}, campanha/outros={result.skipped_campaign}, "
            f"não-FF={result.skipped_other}"
        )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Copia somente os arquivos necessários do BO2 (binkw32.dll, "
            "localization_mp/zm.txt e fastfiles MP/ZM de zone/all e zone/english) "
            "para o diretório game/ do servidor T6."
        )
    )
    parser.add_argument(
        "source",
        help="diretório da instalação de PC do BO2 (ex.: /mnt/d/... ou D:\\...)",
    )
    parser.add_argument(
        "--dest",
        default=str(DEFAULT_DEST),
        help=f"diretório de destino (padrão: {DEFAULT_DEST})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="substitui um destino existente e não vazio",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="apenas calcula o que seria copiado, sem gravar arquivos",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        source = resolve_source_path(args.source)
        deploy_game(
            source,
            Path(args.dest),
            force=args.force,
            dry_run=args.dry_run,
        )
    except DeployError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrompido.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
