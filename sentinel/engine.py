"""Runs mitmproxy on a background thread with a private CA, bound to loopback only."""
from __future__ import annotations

import asyncio
import os
import socket
import threading

from pathlib import Path

from .addon import SentinelAddon
from .edition import APP_NAME
from .runtime import Runtime

DEFAULT_PORT = 8877


def pick_port(preferred: int = DEFAULT_PORT, tries: int = 25) -> int:
    for port in range(preferred, preferred + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise OSError("No free local port found for the proxy.")


class Engine:
    def __init__(self, rt: Runtime, port: int | None = None, ssl_insecure: bool = False):
        self.rt = rt
        self._insecure = ssl_insecure  # only ever True in the test-suite
        self.port = port or pick_port()
        self.confdir = os.path.join(rt.home, "ca")
        os.makedirs(self.confdir, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.confdir, 0o700)
        self._ensure_ca()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._master = None
        self._ready = threading.Event()

    def _ensure_ca(self) -> None:
        """Create this computer's own CA once, with a recognisable name (not the generic 'mitmproxy'). It is never shipped or shared."""
        key = os.path.join(self.confdir, "mitmproxy-ca.pem")
        if os.path.exists(key):
            return
        from mitmproxy import certs
        certs.CertStore.create_store(Path(self.confdir), "mitmproxy", 2048, organization=APP_NAME, cn=f"{APP_NAME} Local CA")
        if os.name != "nt":
            for name in os.listdir(self.confdir):
                os.chmod(os.path.join(self.confdir, name), 0o600)

    @property
    def ca_cert_path(self) -> str:
        return os.path.join(self.confdir, "mitmproxy-ca-cert.cer")

    @property
    def ca_pem_path(self) -> str:
        return os.path.join(self.confdir, "mitmproxy-ca-cert.pem")

    def start(self, timeout: float = 25.0) -> None:
        self._thread = threading.Thread(target=self._run, name="sentinel-proxy", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout) or self.rt.engine_error:
            raise RuntimeError(self.rt.engine_error or "The proxy engine did not start in time.")

    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as exc:  # surfaced in the dashboard health panel
            self.rt.engine_error = f"{type(exc).__name__}: {exc}"
        finally:
            self.rt.engine_running = False
            self._ready.set()

    async def _main(self) -> None:
        from mitmproxy import options
        from mitmproxy.tools.dump import DumpMaster

        self._loop = asyncio.get_running_loop()
        opts = options.Options(
            listen_host="127.0.0.1", listen_port=self.port, confdir=self.confdir,
            ssl_insecure=self._insecure, http2=True,
        )
        master = DumpMaster(opts, with_termlog=False, with_dumper=False)
        # Addon-defined options exist only once the master is built. "lazy" means blocked sites are never contacted.
        master.options.update(connection_strategy="lazy", upstream_cert=False)
        master.addons.add(SentinelAddon(self.rt))
        self._master = master
        runner = asyncio.create_task(master.run())
        # Give the listener a moment to bind, then report ready.
        for _ in range(100):
            await asyncio.sleep(0.1)
            if runner.done():
                break
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    self.rt.proxy_port = self.port
                    self.rt.engine_running = True
                    self.rt.engine_error = None
                    self._ready.set()
                    break
            except OSError:
                continue
        await runner

    def stop(self) -> None:
        if self._loop and self._master:
            self._loop.call_soon_threadsafe(self._master.shutdown)
        if self._thread:
            self._thread.join(timeout=8)
        self.rt.engine_running = False
