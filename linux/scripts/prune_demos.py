#!/usr/bin/env python3
"""Remove demos e metadados associados mais antigos que o período de retenção."""

from __future__ import annotations

import argparse
import os
import stat
import sys
import time
from pathlib import Path

DEFAULT_DAYS = 14
DEFAULT_INTERVAL_SECONDS = 0
DEMO_SUFFIXES = {".demo", ".data", ".json"}


def _log(message: str, *, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    print(f"[prune-demos] {message}", file=stream, flush=True)


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("deve ser um inteiro") from None
    if parsed < 1:
        raise argparse.ArgumentTypeError("deve ser maior que zero")
    return parsed


def _non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("deve ser um inteiro") from None
    if parsed < 0:
        raise argparse.ArgumentTypeError("deve ser zero ou maior")
    return parsed


def prune_demos(
    root: str | Path,
    *,
    days: int = DEFAULT_DAYS,
    dry_run: bool = False,
    now: float | None = None,
    verbose: bool = False,
) -> dict:
    """Agrupa arquivos por demo e remove os grupos cujo mtime mais novo expirou."""
    root_path = Path(root)
    if not root_path.exists():
        return {
            "root": str(root_path),
            "missing": True,
            "groups": 0,
            "files": 0,
            "bytes": 0,
            "errors": [],
        }
    if not root_path.is_dir():
        raise NotADirectoryError(f"diretório de demos inválido: {root_path}")

    current = time.time() if now is None else now
    cutoff = current - days * 86400
    groups: dict[tuple[str, str], list[tuple[Path, int, float]]] = {}
    errors: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dirnames[:] = sorted(
            name
            for name in dirnames
            if not os.path.islink(os.path.join(dirpath, name))
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() not in DEMO_SUFFIXES:
                continue
            try:
                info = path.lstat()
            except OSError as exc:
                errors.append(f"{path}: {exc.strerror or exc}")
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            groups.setdefault((dirpath, path.stem), []).append(
                (path, info.st_size, info.st_mtime)
            )

    removed_groups = 0
    removed_files = 0
    removed_bytes = 0
    for key in sorted(groups):
        entries = groups[key]
        newest = max(entry[2] for entry in entries)
        if newest >= cutoff:
            continue
        expired = True
        group_bytes = 0
        for path, size, _mtime in entries:
            if dry_run:
                group_bytes += size
                if verbose:
                    _log(f"seria removido: {path}")
                continue
            try:
                os.unlink(path)
            except FileNotFoundError:
                continue
            except OSError as exc:
                expired = False
                errors.append(f"{path}: {exc.strerror or exc}")
                continue
            removed_files += 1
            removed_bytes += size
            group_bytes += size
            if verbose:
                _log(f"removido: {path}")
        if dry_run:
            removed_files += len(entries)
            removed_bytes += group_bytes
            if expired:
                removed_groups += 1
        elif expired:
            removed_groups += 1

    return {
        "root": str(root_path),
        "missing": False,
        "groups": removed_groups,
        "files": removed_files,
        "bytes": removed_bytes,
        "errors": errors,
    }


def _log_result(result: dict, *, days: int, dry_run: bool) -> None:
    if result["missing"]:
        _log(
            f"diretório de demos não encontrado: {result['root']} (nada a fazer)"
        )
        return
    action = "seriam removidos" if dry_run else "removidos"
    _log(
        f"root={result['root']} dias={days} {action}: "
        f"{result['groups']} demo(s), {result['files']} arquivo(s), "
        f"{result['bytes']} byte(s); erros={len(result['errors'])}"
    )
    for error in result["errors"]:
        _log(f"erro: {error}", error=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Remove arquivos .demo/.data/.json com mais de N dias de uma árvore "
            "de demos (padrão: 14 dias)."
        )
    )
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent / "demos"),
        help="diretório raiz das demos (padrão: demos/ ao lado de scripts/)",
    )
    parser.add_argument(
        "--days",
        type=_positive_int,
        default=DEFAULT_DAYS,
        help="retenção em dias (padrão: 14)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="apenas lista o que seria removido",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="lista cada arquivo removido",
    )
    parser.add_argument(
        "--interval",
        type=_non_negative_int,
        default=DEFAULT_INTERVAL_SECONDS,
        metavar="SEGUNDOS",
        help="repete a limpeza a cada N segundos (0 executa uma vez)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    def run_once() -> int:
        try:
            result = prune_demos(
                args.root,
                days=args.days,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
        except OSError as exc:
            _log(f"erro: {exc}", error=True)
            return 2
        _log_result(result, days=args.days, dry_run=args.dry_run)
        return 1 if result["errors"] else 0

    if args.interval == 0:
        return run_once()

    try:
        while True:
            run_once()
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
