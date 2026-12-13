"""Background WebSocket, event-driven latency & zero-overhead adapter workers for PySide6 UI."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote

import psutil
import websocket
from PySide6.QtCore import QThread, Signal

from config_builder.generator import (
    DIRECT_PHYSICAL_PROXY_NAME,
    TUN_DEVICE_NAME,
    TUNNEL_1_PROXY_NAME,
    TUNNEL_2_PROXY_NAME,
)
from config_builder.models import StreamType
from core.api_client import MihomoApiClient
from network.interface_detector import NetworkAdapterInfo, detect_active_external_vpn

logger = logging.getLogger("netgate.ws_streams")


@dataclass
class StreamTrafficSnapshot:
    """Instantaneous throughput (bytes/sec) and active connection count per stream."""

    rx_bps: dict[StreamType, float] = field(
        default_factory=lambda: {
            StreamType.DIRECT: 0.0,
            StreamType.TUNNEL_1: 0.0,
            StreamType.TUNNEL_2: 0.0,
        }
    )
    tx_bps: dict[StreamType, float] = field(
        default_factory=lambda: {
            StreamType.DIRECT: 0.0,
            StreamType.TUNNEL_1: 0.0,
            StreamType.TUNNEL_2: 0.0,
        }
    )
    connections: dict[StreamType, int] = field(
        default_factory=lambda: {
            StreamType.DIRECT: 0,
            StreamType.TUNNEL_1: 0,
            StreamType.TUNNEL_2: 0,
        }
    )
    rx_delta_bytes: dict[StreamType, int] = field(
        default_factory=lambda: {
            StreamType.DIRECT: 0,
            StreamType.TUNNEL_1: 0,
            StreamType.TUNNEL_2: 0,
        }
    )
    tx_delta_bytes: dict[StreamType, int] = field(
        default_factory=lambda: {
            StreamType.DIRECT: 0,
            StreamType.TUNNEL_1: 0,
            StreamType.TUNNEL_2: 0,
        }
    )
    total_download_bytes: int = 0
    total_upload_bytes: int = 0


def _classify_chains(chains: list[str]) -> StreamType:
    """Map Mihomo connection chains to one of our 3 independent streams."""
    for raw in chains:
        c = str(raw).upper()
        if c == DIRECT_PHYSICAL_PROXY_NAME:
            return StreamType.DIRECT
        if c in (StreamType.TUNNEL_2.value, TUNNEL_2_PROXY_NAME):
            return StreamType.TUNNEL_2
        if c in (StreamType.TUNNEL_1.value, TUNNEL_1_PROXY_NAME):
            return StreamType.TUNNEL_1
    return StreamType.DIRECT


class ConnectionsTelemetryWorker(QThread):
    """Subscribes to Mihomo WS /connections to compute real-time RX/TX per stream."""

    snapshot_ready = Signal(object)  # StreamTrafficSnapshot

    def __init__(self, port: int, secret: str, parent=None) -> None:
        super().__init__(parent)
        self._port = port
        self._secret = secret
        self._running = True
        self._stop_evt = threading.Event()
        self._ws: Optional[websocket.WebSocket] = None

    def stop(self) -> None:
        """Non-blocking stop: never call ws.close() synchronously on the GUI thread."""
        self._running = False
        self._stop_evt.set()
        ws = self._ws
        self._ws = None
        if ws is not None:
            def _abort_ws() -> None:
                try:
                    ws.abort()
                except Exception:
                    try:
                        ws.close()
                    except Exception:
                        pass

            threading.Thread(target=_abort_ws, daemon=True).start()

    def run(self) -> None:
        token_q = f"?token={quote(self._secret)}" if self._secret else ""
        url = f"ws://127.0.0.1:{self._port}/connections{token_q}"

        prev_conn_bytes: dict[str, tuple[int, int]] = {}
        last_ts = time.monotonic()

        while self._running:
            try:
                ws = websocket.WebSocket()
                ws.settimeout(0.8)
                ws.connect(url, http_proxy_host=None, http_proxy_port=None)
                self._ws = ws
                prev_conn_bytes.clear()
                last_ts = time.monotonic()
                first_tick = True

                while self._running:
                    try:
                        raw = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if not raw:
                        break

                    now = time.monotonic()
                    dt = max(0.2, now - last_ts)
                    last_ts = now

                    data = json.loads(raw)
                    conns = data.get("connections") or []
                    snap = StreamTrafficSnapshot(
                        total_download_bytes=int(data.get("downloadTotal", 0)),
                        total_upload_bytes=int(data.get("uploadTotal", 0)),
                    )

                    active_ids: set[str] = set()
                    for conn in conns:
                        cid = str(conn.get("id", ""))
                        if not cid:
                            continue
                        active_ids.add(cid)
                        dl = int(conn.get("download", 0))
                        ul = int(conn.get("upload", 0))
                        stream = _classify_chains(conn.get("chains") or [])
                        snap.connections[stream] += 1

                        if cid in prev_conn_bytes:
                            prev_dl, prev_ul = prev_conn_bytes[cid]
                        elif first_tick:
                            prev_dl, prev_ul = dl, ul
                        else:
                            prev_dl, prev_ul = 0, 0

                        delta_dl = max(0, dl - prev_dl)
                        delta_ul = max(0, ul - prev_ul)
                        snap.rx_delta_bytes[stream] += delta_dl
                        snap.tx_delta_bytes[stream] += delta_ul
                        snap.rx_bps[stream] += delta_dl / dt
                        snap.tx_bps[stream] += delta_ul / dt
                        prev_conn_bytes[cid] = (dl, ul)

                    first_tick = False

                    if len(prev_conn_bytes) > len(active_ids):
                        for stale_id in list(prev_conn_bytes.keys()):
                            if stale_id not in active_ids:
                                prev_conn_bytes.pop(stale_id, None)

                    if self._running:
                        self.snapshot_ready.emit(snap)
            except Exception as exc:
                if self._running:
                    logger.debug("Connections WS reconnecting: %s", exc)
                    self._stop_evt.wait(1.2)
            finally:
                if self._ws is not None:
                    try:
                        self._ws.close()
                    except Exception:
                        pass
                    self._ws = None


class CoreLogWorker(QThread):
    """Streams live Mihomo logs over WS /logs into the Diagnostics page."""

    log_received = Signal(str, str)  # (level, message)

    def __init__(self, port: int, secret: str, parent=None) -> None:
        super().__init__(parent)
        self._port = port
        self._secret = secret
        self._running = True
        self._stop_evt = threading.Event()
        self._ws: Optional[websocket.WebSocket] = None

    def stop(self) -> None:
        """Non-blocking stop: never call ws.close() synchronously on the GUI thread."""
        self._running = False
        self._stop_evt.set()
        ws = self._ws
        self._ws = None
        if ws is not None:
            def _abort_ws() -> None:
                try:
                    ws.abort()
                except Exception:
                    try:
                        ws.close()
                    except Exception:
                        pass

            threading.Thread(target=_abort_ws, daemon=True).start()

    def run(self) -> None:
        token_part = f"&token={quote(self._secret)}" if self._secret else ""
        url = f"ws://127.0.0.1:{self._port}/logs?level=info{token_part}"

        while self._running:
            try:
                ws = websocket.WebSocket()
                ws.settimeout(0.8)
                ws.connect(url, http_proxy_host=None, http_proxy_port=None)
                self._ws = ws

                while self._running:
                    try:
                        raw = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if not raw:
                        break
                    data = json.loads(raw)
                    level = str(data.get("type", "info")).upper()
                    payload = str(data.get("payload", ""))
                    if payload and self._running:
                        self.log_received.emit(level, payload)
            except Exception as exc:
                if self._running:
                    logger.debug("Logs WS reconnecting: %s", exc)
                    self._stop_evt.wait(1.5)
            finally:
                if self._ws is not None:
                    try:
                        self._ws.close()
                    except Exception:
                        pass
                    self._ws = None


class LatencyProbeWorker(QThread):
    """Event-driven on-demand latency probe (0% CPU while idle, thread-safe queue)."""

    latencies_ready = Signal(dict)  # dict[StreamType, Optional[int]]

    def __init__(
        self,
        api_client: MihomoApiClient,
        has_t1: bool,
        has_t2: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._api = api_client
        self._has_t1 = has_t1
        self._has_t2 = has_t2
        self._running = True
        self._lock = threading.Lock()
        self._wake_event = threading.Event()
        self._pending_streams: list[StreamType] = []

    def update_tunnel_presence(self, has_t1: bool, has_t2: bool) -> None:
        with self._lock:
            self._has_t1 = has_t1
            self._has_t2 = has_t2

    def trigger_stream(self, stream: StreamType) -> None:
        with self._lock:
            if stream not in self._pending_streams:
                self._pending_streams.append(stream)
        self._wake_event.set()

    def trigger_now(self) -> None:
        with self._lock:
            for s in (StreamType.DIRECT, StreamType.TUNNEL_1):
                if s not in self._pending_streams:
                    self._pending_streams.append(s)
        self._wake_event.set()

    def stop(self) -> None:
        self._running = False
        self._wake_event.set()

    def run(self) -> None:
        while self._running:
            self._wake_event.wait()
            self._wake_event.clear()
            if not self._running:
                return

            while self._running:
                with self._lock:
                    if not self._pending_streams:
                        break
                    batch = list(self._pending_streams)
                    self._pending_streams.clear()
                    has_t1 = self._has_t1
                    has_t2 = self._has_t2

                results: dict[StreamType, Optional[int]] = {}
                for stream in batch:
                    if not self._running:
                        return
                    results[stream] = self._api.test_stream_latency(
                        stream,
                        has_tunnel_1=has_t1,
                        has_tunnel_2=has_t2,
                    )
                if self._running and results:
                    self.latencies_ready.emit(results)


class ExternalVpnWatcher(QThread):
    """Watches Windows network interfaces using zero-cost `psutil` checks and refreshes via PowerShell ONLY on change."""

    external_vpn_changed = Signal(object)  # Optional[NetworkAdapterInfo]

    def __init__(self, preferred_name: str = "AUTO", interval_ms: int = 1500, parent=None) -> None:
        super().__init__(parent)
        self._preferred_name = preferred_name
        self._interval_sec = max(0.5, interval_ms / 1000.0)
        self._running = True
        self._stop_evt = threading.Event()
        self._force_rescan = threading.Event()
        self._last_key: Optional[tuple[str, str, str, int, str, str]] = None

    def set_preferred_name(self, preferred_name: str) -> None:
        self._preferred_name = preferred_name
        self._force_rescan.set()

    def stop(self) -> None:
        self._running = False
        self._stop_evt.set()

    @staticmethod
    def _fast_nic_signature() -> tuple[tuple[str, bool, tuple[str, ...]], ...]:
        """0.15ms syscall-only NIC state fingerprint (spawns ZERO child processes)."""
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        sig: list[tuple[str, bool, tuple[str, ...]]] = []
        for name, st in stats.items():
            if name.lower() == TUN_DEVICE_NAME.lower():
                continue
            ips = tuple(
                sorted(
                    snic.address
                    for snic in addrs.get(name, ())
                    if getattr(snic.family, "name", "") == "AF_INET"
                )
            )
            sig.append((name, bool(st.isup), ips))
        sig.sort(key=lambda item: item[0])
        return tuple(sig)

    def run(self) -> None:
        from network.interface_detector import list_network_adapters

        first_run = True
        pending_handshake = False
        last_fast_sig: Optional[tuple[tuple[str, bool, tuple[str, ...]], ...]] = None
        last_full_ps_ts = 0.0

        while self._running:
            try:
                cur_fast_sig = self._fast_nic_signature()
                forced = self._force_rescan.is_set()
                if forced:
                    self._force_rescan.clear()

                now = time.monotonic()
                need_ps_refresh = (
                    first_run
                    or forced
                    or pending_handshake
                    or (cur_fast_sig != last_fast_sig)
                    or ((now - last_full_ps_ts) >= 30.0)
                )

                if need_ps_refresh:
                    last_fast_sig = cur_fast_sig
                    last_full_ps_ts = now
                    list_network_adapters(TUN_DEVICE_NAME, force_refresh=True)
                    adapter: Optional[NetworkAdapterInfo] = detect_active_external_vpn(
                        preferred_name=self._preferred_name,
                        own_tun_name=TUN_DEVICE_NAME,
                    )
                    # If AmneziaVPN adapter just appeared but hasn't finished assigning IPv4 + DNS/route yet,
                    # keep checking until handshake completes before hijacking routes.
                    if adapter is not None and (
                        not adapter.ipv4 or (not adapter.dns_servers and not adapter.has_default_route)
                    ):
                        pending_handshake = True
                        adapter = None
                    else:
                        pending_handshake = False

                    primary_dns = adapter.dns_servers[0] if (adapter and adapter.dns_servers) else ""
                    cur_key = (
                        (
                            adapter.name,
                            adapter.ipv4,
                            adapter.gateway,
                            adapter.interface_index,
                            primary_dns,
                            adapter.description,
                        )
                        if adapter
                        else None
                    )
                    if first_run or forced or cur_key != self._last_key:
                        first_run = False
                        self._last_key = cur_key
                        if self._running:
                            self.external_vpn_changed.emit(adapter)
            except Exception as exc:
                logger.debug("ExternalVpnWatcher poll error: %s", exc)

            self._stop_evt.wait(self._interval_sec)
            if not self._running:
                return
