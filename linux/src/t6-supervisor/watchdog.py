"""Watchdog sem RCON: acompanha o game log e valida heartbeats GSC."""

from __future__ import annotations

import os
import re
import stat
import time

from status import iso_utc

HEARTBEAT_RE = re.compile(r"T6_WATCHDOG_HEARTBEAT\s+(\d+)")
SHUTDOWN_MARK = "ShutdownGame:"
INIT_MARK = "InitGame:"
MAX_READ = 256 * 1024
MAX_PARTIAL = 256 * 1024


class Watchdog:
    """Máquina de estados baseada em novos bytes do g_log e relógio monotônico.

    - No start, se o log existe, começa no EOF (heartbeats antigos não contam).
    - Se o log não existe, passa a ler do início quando for criado.
    - Linhas parciais são bufferizadas até '\\n'.
    - Truncamento (mesmo inode, tamanho < offset) reinicia offset em 0.
    - Troca de inode/caminho ausente trata rotação/substituição; arquivo com
      mtime anterior à ausência é ignorado até o EOF (defesa contra log antigo).
    """

    def __init__(
        self,
        log_path: str,
        *,
        startup_timeout: float,
        heartbeat_timeout: float,
        map_load_timeout: float,
        monotonic=time.monotonic,
        wall=time.time,
    ) -> None:
        self.log_path = log_path
        self.startup_timeout = float(startup_timeout)
        self.heartbeat_timeout = float(heartbeat_timeout)
        self.map_load_timeout = float(map_load_timeout)
        self._mono = monotonic
        self._wall = wall

        self.state = "STARTING"
        self.reason = "starting"
        self.map_changes = 0

        self._started_mono = self._mono()
        self._started_wall = self._wall()
        self._last_hb_mono: float | None = None
        self._last_hb_wall: float | None = None
        self._last_hb_seq: int | None = None
        self._loading_started: float | None = None

        self._inode: tuple[int, int] | None = None
        self._offset = 0
        self._partial = b""
        self._missing_since_wall: float | None = None

        self._attach_initial()

    # ------------------------------------------------------------------ anexo
    def _attach_initial(self) -> None:
        try:
            st = os.stat(self.log_path)
        except OSError:
            self._missing_since_wall = self._started_wall
            return
        if not stat.S_ISREG(st.st_mode):
            self._missing_since_wall = self._started_wall
            return
        self._inode = (st.st_dev, st.st_ino)
        # Ignora todo o conteúdo pré-existente (heartbeats antigos nunca contam).
        self._offset = st.st_size
        self._partial = b""

    # ------------------------------------------------------------------ API
    def poll(self) -> dict:
        if self.state in ("UNHEALTHY", "STOPPING"):
            return self.snapshot()

        now = self._mono()
        st = None
        try:
            st_candidate = os.stat(self.log_path)
            if stat.S_ISREG(st_candidate.st_mode):
                st = st_candidate
        except OSError:
            st = None

        if st is None:
            if self._inode is not None:
                self._inode = None
                self._offset = 0
                self._partial = b""
            if self._missing_since_wall is None:
                self._missing_since_wall = self._wall()
        else:
            inode = (st.st_dev, st.st_ino)
            if inode != self._inode:
                self._attach_new_file(st, inode)
            else:
                self._missing_since_wall = None
                if st.st_size < self._offset:
                    # copytruncate: mesmo arquivo, escritas seguintes recomeçam em 0.
                    self._offset = 0
                    self._partial = b""

            if self._inode is not None:
                self._read_new_bytes(now)

        self._check_timeouts(now)
        return self.snapshot()

    def stop(self, reason: str = "signal") -> None:
        if self.state != "UNHEALTHY":
            self.state = "STOPPING"
            self.reason = reason

    def snapshot(self) -> dict:
        heartbeat = None
        if self._last_hb_mono is not None:
            now = self._mono()
            heartbeat = {
                "at": iso_utc(self._last_hb_wall),
                "at_unix": self._last_hb_wall,
                "age_seconds": round(max(0.0, now - self._last_hb_mono), 3),
                "sequence": self._last_hb_seq,
            }
        return {
            "state": self.state,
            "reason": self.reason,
            "last_heartbeat": heartbeat,
            "map_changes": self.map_changes,
        }

    @property
    def is_terminal_failure(self) -> bool:
        return self.state == "UNHEALTHY"

    # ------------------------------------------------------------------ interno
    def _attach_new_file(self, st: os.stat_result, inode: tuple[int, int]) -> None:
        offset = 0
        reference = (
            self._missing_since_wall
            if self._missing_since_wall is not None
            else self._started_wall
        )
        # Arquivo que surge/substitui o log com conteúdo mais antigo que o
        # instante de referência é tratado como log antigo: ignora até o EOF.
        if st.st_mtime < reference - 1.0:
            offset = st.st_size
        self._inode = inode
        self._offset = offset
        self._partial = b""
        self._missing_since_wall = None

    def _read_new_bytes(self, now: float) -> None:
        path = self.log_path
        try:
            with open(path, "rb") as handle:
                fst = os.fstat(handle.fileno())
                if (fst.st_dev, fst.st_ino) != self._inode:
                    return
                if fst.st_size < self._offset:
                    self._offset = 0
                    self._partial = b""
                if fst.st_size <= self._offset:
                    return
                handle.seek(self._offset)
                data = handle.read(MAX_READ)
        except OSError:
            return
        if not data:
            return
        self._offset += len(data)
        buf = self._partial + data
        lines = buf.split(b"\n")
        self._partial = lines.pop()
        if len(self._partial) > MAX_PARTIAL:
            self._partial = self._partial[-MAX_PARTIAL:]
        for raw_line in lines:
            if self.state == "UNHEALTHY":
                break
            line = raw_line.rstrip(b"\r").decode("latin-1", errors="replace")
            self._handle_line(line, now)

    def _handle_line(self, line: str, now: float) -> None:
        if self.state == "UNHEALTHY":
            return
        if SHUTDOWN_MARK in line or INIT_MARK in line:
            if self.state == "HEALTHY":
                self.state = "LOADING_MAP"
                self.reason = "map_change"
                self._loading_started = now
                self.map_changes += 1
            return
        match = HEARTBEAT_RE.search(line)
        if match:
            self._last_hb_mono = now
            self._last_hb_wall = self._wall()
            try:
                self._last_hb_seq = int(match.group(1))
            except ValueError:
                self._last_hb_seq = None
            self.state = "HEALTHY"
            self.reason = "heartbeat"
            self._loading_started = None

    def _fail(self, reason: str) -> None:
        self.state = "UNHEALTHY"
        self.reason = reason

    def _check_timeouts(self, now: float) -> None:
        if self.state == "STARTING":
            if now - self._started_mono >= self.startup_timeout:
                self._fail("startup_timeout")
        elif self.state == "HEALTHY":
            if (
                self._last_hb_mono is not None
                and now - self._last_hb_mono >= self.heartbeat_timeout
            ):
                self._fail("heartbeat_timeout")
        elif self.state == "LOADING_MAP":
            reference = (
                self._loading_started
                if self._loading_started is not None
                else self._started_mono
            )
            if now - reference >= self.map_load_timeout:
                self._fail("map_load_timeout")
