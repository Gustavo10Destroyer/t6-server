#!/usr/bin/env python3
"""Ponto de entrada do supervisor T6: prepara a instância e inicia o servidor.

As opções de caminhos são internas (testes/integração nativa); o entrypoint da
imagem não as utiliza e mantém os padrões de /opt/plutonium, /data, /config etc.
"""

from __future__ import annotations

import argparse
import os
import sys

from config import ConfigError, Paths
from prepare import prepare
from supervisor import run_supervisor


def _build_paths(args: argparse.Namespace) -> Paths:
    defaults = Paths()
    return Paths(
        plutonium_dir=args.plutonium_dir if args.plutonium_dir else defaults.plutonium_dir,
        storage_dist_dir=args.storage_dist if args.storage_dist else defaults.storage_dist_dir,
        data_dir=args.data_dir if args.data_dir else defaults.data_dir,
        config_dir=args.config_dir if args.config_dir else defaults.config_dir,
        game_dir=args.game_dir if args.game_dir else defaults.game_dir,
        shared_dir=args.shared_dir if args.shared_dir else defaults.shared_dir,
        run_dir=args.run_dir if args.run_dir else defaults.run_dir,
        heartbeat_src=args.heartbeat_src if args.heartbeat_src else defaults.heartbeat_src,
        wineprefix=args.wineprefix if args.wineprefix else defaults.wineprefix,
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="t6-supervisor",
        description="Supervisor headless do Plutonium T6 em container.",
    )
    parser.add_argument("--plutonium-dir", default=None, help="instalação Plutonium (padrão /opt/plutonium)")
    parser.add_argument("--storage-dist", default=None, help="baseline do storage (padrão <plutonium>/storage/t6.dist)")
    parser.add_argument("--data-dir", default=None, help="storage persistente da instância (padrão /data)")
    parser.add_argument("--config-dir", default=None, help="diretório de CFGs (padrão /config)")
    parser.add_argument("--game-dir", default=None, help="arquivos originais do jogo (padrão /game)")
    parser.add_argument("--shared-dir", default=None, help="recursos compartilhados (padrão /shared)")
    parser.add_argument("--run-dir", default=None, help="estado temporário (padrão /run/t6)")
    parser.add_argument("--heartbeat-src", default=None, help="GSC do heartbeat (padrão /opt/t6/heartbeat.gsc)")
    parser.add_argument("--wineprefix", default=None, help="WINEPREFIX (padrão /run/t6/wineprefix)")
    parser.add_argument(
        "--skip-wineboot",
        action="store_true",
        help="não executar wineboot -i (uso interno de testes)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    paths = _build_paths(args)
    try:
        runtime = prepare(os.environ, paths, run_wineboot=not args.skip_wineboot)
    except ConfigError as exc:
        print(f"[t6] erro de preparação: {exc}", file=sys.stderr, flush=True)
        return 1
    return run_supervisor(runtime, paths, os.environ)


if __name__ == "__main__":
    sys.exit(main())
