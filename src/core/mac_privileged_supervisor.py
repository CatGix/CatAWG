"""Privileged macOS daemon & supervisor for CatAWG: zero-prompt LaunchDaemon + crash-safe Mihomo/utun/DNS manager."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

HELPER_SOCKET_PATH = "/var/run/catawg_helper.sock"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _is_pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _read_mihomo_error_tail(log_file: Path) -> str:
    try:
        if not log_file.is_file():
            return ""
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        errs = [
            ln.strip()
            for ln in lines
            if "level=error" in ln.lower() or "level=fatal" in ln.lower()
        ]
        if errs:
            return " | ".join(errs[-3:])
        return " | ".join(ln.strip() for ln in lines[-3:] if ln.strip())
    except Exception:
        return ""


class _ManagedMihomoSession:
    """Thread-safe controller for a single Mihomo + macOS route/DNS session (runs as root)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._log_fp: Optional[Any] = None
        self._log_file: Optional[Path] = None
        self._tun_device: str = "utun19"
        self._api_port: int = 9090
        self._api_secret: str = ""
        self._parent_pid: int = 0
        self._route_params: dict[str, Any] = {}
        self._routes_modified: bool = False
        self._stop_watchdog = threading.Event()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def start(self, session: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._proc is not None:
                self.stop()

            data_dir = str(session.get("data_dir") or "").strip()
            if data_dir:
                os.environ["CATAWG_DATA_DIR"] = data_dir

            from core.api_client import MihomoApiClient
            from network.interface_detector import is_tun_adapter_present
            from network.route_guard import (
                apply_intercept_metrics,
                cleanup_stale_tun_routes,
                pre_apply_vpn_routes,
                wait_for_tun_creation,
            )

            self._parent_pid = int(session.get("parent_pid") or 0)
            mihomo_bin = Path(str(session["mihomo_bin"]))
            home_dir = Path(str(session["home_dir"]))
            config_path = Path(str(session["config_path"]))
            log_file = Path(str(session.get("log_file") or (home_dir / "supervisor" / "mihomo.log")))
            log_file.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = log_file

            if not mihomo_bin.is_file():
                return {"ok": False, "error": f"Не найден бинарник mihomo: {mihomo_bin}"}
            if not config_path.is_file():
                return {"ok": False, "error": f"Не найден конфиг Mihomo: {config_path}"}

            self._tun_device = str(session.get("tun_device") or "utun19")
            self._api_port = int(session.get("api_port") or 9090)
            self._api_secret = str(session.get("api_secret") or "")
            self._route_params = dict(session.get("route_params") or {})
            rp = self._route_params

            try:
                if is_tun_adapter_present(self._tun_device):
                    cleanup_stale_tun_routes(self._tun_device)

                self._routes_modified = True
                pre_apply_vpn_routes(
                    external_vpn_name=str(rp.get("external_vpn_name") or ""),
                    original_metric=rp.get("original_metric"),
                    physical_adapter_name=str(rp.get("physical_adapter_name") or ""),
                    physical_gateway=str(rp.get("physical_gateway") or ""),
                    external_vpn_dns=rp.get("external_vpn_dns") or [],
                    vpn_endpoint_cidrs=rp.get("vpn_endpoint_cidrs") or [],
                    use_split_slash1=bool(rp.get("use_split_slash1", True)),
                    enforce_strong_host=bool(rp.get("enforce_strong_host", True)),
                )

                self._log_fp = open(log_file, "w", encoding="utf-8", buffering=1)
                self._proc = subprocess.Popen(
                    [str(mihomo_bin), "-d", str(home_dir), "-f", str(config_path)],
                    cwd=str(home_dir),
                    stdout=self._log_fp,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    start_new_session=True,
                )

                api_client = MihomoApiClient(port=self._api_port, secret=self._api_secret)
                deadline = time.monotonic() + 8.0
                api_ready = False
                while time.monotonic() < deadline:
                    if self._proc.poll() is not None:
                        break
                    if api_client.is_alive(timeout=0.45):
                        api_ready = True
                        break
                    time.sleep(0.15)

                if not api_ready:
                    tail = _read_mihomo_error_tail(log_file)
                    rc = self._proc.poll()
                    self.stop()
                    return {
                        "ok": False,
                        "error": f"Ядро Mihomo не смогло запуститься: {tail or f'код выхода {rc}'}",
                    }

                tun_ready = wait_for_tun_creation(self._tun_device, timeout_sec=5.0)
                if not tun_ready:
                    tail = _read_mihomo_error_tail(log_file)
                    self.stop()
                    detail = f" ({tail})" if tail else ""
                    return {
                        "ok": False,
                        "error": f"Виртуальный интерфейс {self._tun_device} не создался{detail}.",
                    }

                ok_m, msg_m = apply_intercept_metrics(
                    external_vpn_name=str(rp.get("external_vpn_name") or ""),
                    original_metric=rp.get("original_metric"),
                    physical_adapter_name=str(rp.get("physical_adapter_name") or ""),
                    physical_gateway=str(rp.get("physical_gateway") or ""),
                    tun_name=self._tun_device,
                    external_vpn_dns=rp.get("external_vpn_dns") or [],
                    vpn_endpoint_cidrs=rp.get("vpn_endpoint_cidrs") or [],
                    use_split_slash1=bool(rp.get("use_split_slash1", True)),
                    smhnr_dns_shield=bool(rp.get("smhnr_dns_shield", True)),
                    enforce_strong_host=bool(rp.get("enforce_strong_host", True)),
                    tun_dns_ip=str(rp.get("tun_dns_ip") or "198.19.0.2"),
                )

                self._stop_watchdog.clear()
                if self._parent_pid > 1:
                    threading.Thread(
                        target=self._watchdog_loop,
                        args=(self._parent_pid,),
                        daemon=True,
                    ).start()

                return {
                    "ok": True,
                    "mihomo_pid": self._proc.pid,
                    "route_ok": ok_m,
                    "route_msg": msg_m,
                }
            except Exception as exc:
                self.stop()
                return {"ok": False, "error": str(exc)}

    def reload_routes(self, new_rp: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            from network.route_guard import apply_intercept_metrics, pre_apply_vpn_routes

            self._route_params.update(new_rp)
            rp = self._route_params
            pre_apply_vpn_routes(
                external_vpn_name=str(rp.get("external_vpn_name") or ""),
                original_metric=rp.get("original_metric"),
                physical_adapter_name=str(rp.get("physical_adapter_name") or ""),
                physical_gateway=str(rp.get("physical_gateway") or ""),
                external_vpn_dns=rp.get("external_vpn_dns") or [],
                vpn_endpoint_cidrs=rp.get("vpn_endpoint_cidrs") or [],
                use_split_slash1=bool(rp.get("use_split_slash1", True)),
                enforce_strong_host=bool(rp.get("enforce_strong_host", True)),
            )
            ok_r, msg_r = apply_intercept_metrics(
                external_vpn_name=str(rp.get("external_vpn_name") or ""),
                original_metric=rp.get("original_metric"),
                physical_adapter_name=str(rp.get("physical_adapter_name") or ""),
                physical_gateway=str(rp.get("physical_gateway") or ""),
                tun_name=self._tun_device,
                external_vpn_dns=rp.get("external_vpn_dns") or [],
                vpn_endpoint_cidrs=rp.get("vpn_endpoint_cidrs") or [],
                use_split_slash1=bool(rp.get("use_split_slash1", True)),
                smhnr_dns_shield=bool(rp.get("smhnr_dns_shield", True)),
                enforce_strong_host=bool(rp.get("enforce_strong_host", True)),
                tun_dns_ip=str(rp.get("tun_dns_ip") or "198.19.0.2"),
            )
            return {"ok": True, "route_ok": ok_r, "route_msg": msg_r}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_watchdog.set()
            from core.api_client import MihomoApiClient
            from network.interface_detector import is_tun_adapter_present
            from network.route_guard import (
                cleanup_stale_tun_routes,
                remove_nrpt_dns_shield,
                restore_intercept_metrics,
                wait_for_tun_removal,
            )

            try:
                remove_nrpt_dns_shield()
            except Exception:
                pass

            if self._proc is not None and self._proc.poll() is None:
                try:
                    api_client = MihomoApiClient(port=self._api_port, secret=self._api_secret)
                    api_client.close_all_connections(timeout=0.35)
                    if api_client.disable_tun(timeout=1.2):
                        wait_for_tun_removal(self._tun_device, timeout_sec=1.5)
                except Exception:
                    pass
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=1.2)
                except Exception:
                    try:
                        self._proc.kill()
                        self._proc.wait(timeout=1.5)
                    except Exception:
                        pass

            self._proc = None
            if self._log_fp is not None:
                try:
                    self._log_fp.close()
                except Exception:
                    pass
                self._log_fp = None

            if is_tun_adapter_present(self._tun_device):
                wait_for_tun_removal(self._tun_device, timeout_sec=1.5)
            if is_tun_adapter_present(self._tun_device):
                cleanup_stale_tun_routes(self._tun_device)

            if self._routes_modified:
                rp = self._route_params
                try:
                    restore_intercept_metrics(
                        fallback_vpn_name=str(rp.get("external_vpn_name") or ""),
                        fallback_phys_name=str(rp.get("physical_adapter_name") or ""),
                        fallback_phys_gateway=str(rp.get("physical_gateway") or ""),
                    )
                except Exception:
                    pass
                self._routes_modified = False

            return {"ok": True, "message": "Шлюз остановлен. Маршруты и DNS macOS восстановлены."}

    def _watchdog_loop(self, watched_pid: int) -> None:
        while not self._stop_watchdog.is_set():
            if not _is_pid_alive(watched_pid):
                self.stop()
                return
            time.sleep(0.4)


def call_helper_daemon(payload: dict[str, Any], timeout: float = 15.0) -> Optional[dict[str, Any]]:
    """Client helper used by the non-root GUI to talk to the LaunchDaemon over Unix socket."""
    if not Path(HELPER_SOCKET_PATH).exists():
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(HELPER_SOCKET_PATH)
            sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
            raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
            if not raw:
                return None
            return json.loads(raw.splitlines()[0])
    except OSError:
        return None


def is_helper_daemon_available() -> bool:
    for _ in range(2):
        resp = call_helper_daemon({"action": "PING"}, timeout=1.2)
        if resp and resp.get("ok"):
            return True
        time.sleep(0.2)
    return False


def run_daemon() -> int:
    """Root LaunchDaemon entry point (`--catawg-daemon`) serving `/var/run/catawg_helper.sock`."""
    sock_path = Path(HELPER_SOCKET_PATH)
    if sock_path.exists():
        try:
            sock_path.unlink()
        except OSError:
            pass

    manager = _ManagedMihomoSession()
    shutdown_evt = threading.Event()

    def _on_sig(_signum: int, _frame: Any) -> None:
        shutdown_evt.set()

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(HELPER_SOCKET_PATH)
    os.chmod(HELPER_SOCKET_PATH, 0o666)
    server.listen(8)
    server.settimeout(0.5)
    print(f"CatAWG helper daemon listening on {HELPER_SOCKET_PATH} (pid={os.getpid()})", flush=True)

    try:
        while not shutdown_evt.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conn:
                conn.settimeout(5.0)
                try:
                    chunks: list[bytes] = []
                    while True:
                        data = conn.recv(65536)
                        if not data:
                            break
                        chunks.append(data)
                        if b"\n" in data:
                            break
                    raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
                    if not raw:
                        continue
                    req = json.loads(raw.splitlines()[0])
                    action = str(req.get("action") or "").upper()
                    if action == "PING":
                        resp: dict[str, Any] = {"ok": True, "running": manager.is_running}
                    elif action == "START":
                        resp = manager.start(dict(req.get("session") or {}))
                    elif action == "RELOAD_ROUTES":
                        resp = manager.reload_routes(dict(req.get("route_params") or {}))
                    elif action == "STOP":
                        resp = manager.stop()
                    else:
                        resp = {"ok": False, "error": f"Unknown action: {action}"}
                    conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
                except Exception as exc:
                    try:
                        conn.sendall((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
                    except OSError:
                        pass
    finally:
        manager.stop()
        try:
            server.close()
        except OSError:
            pass
        try:
            sock_path.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


def run_supervisor(session_dir_str: str) -> int:
    """Fallback one-shot privileged supervisor (`--catawg-supervisor <session_dir>`) when LaunchDaemon is absent."""
    session_dir = Path(session_dir_str).resolve()
    session_file = session_dir / "session.json"
    status_file = session_dir / "status.json"
    cmd_file = session_dir / "cmd.json"

    if not session_file.is_file():
        return 2

    session = json.loads(session_file.read_text(encoding="utf-8"))
    session["log_file"] = str(session_dir / "mihomo.log")
    parent_pid = int(session.get("parent_pid") or 0)
    manager = _ManagedMihomoSession()
    stop_requested = threading.Event()

    def _on_signal(_signum: int, _frame: Any) -> None:
        stop_requested.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    def _set_status(state: str, message: str = "", **extra: Any) -> None:
        payload: dict[str, Any] = {
            "state": state,
            "message": message,
            "supervisor_pid": os.getpid(),
            "ts": time.time(),
        }
        payload.update(extra)
        try:
            _write_json_atomic(status_file, payload)
        except OSError:
            pass

    _set_status("starting", "Подготовка маршрутов macOS и запуск Mihomo...")
    res = manager.start(session)
    if not res.get("ok"):
        _set_status("error", str(res.get("error") or "Ошибка запуска Mihomo."))
        return 1

    last_ack_seq = 0
    _set_status(
        "running",
        "Шлюз запущен.",
        route_ok=bool(res.get("route_ok", True)),
        route_msg=str(res.get("route_msg") or ""),
        ack_seq=last_ack_seq,
    )

    while not stop_requested.is_set():
        if parent_pid > 1 and not _is_pid_alive(parent_pid):
            break
        if not manager.is_running:
            _set_status("error", "Процесс Mihomo неожиданно завершился.")
            break
        if cmd_file.is_file():
            try:
                cmd = json.loads(cmd_file.read_text(encoding="utf-8"))
                seq = int(cmd.get("seq") or 0)
                action = str(cmd.get("action") or "").upper()
                if seq > last_ack_seq:
                    if action == "STOP":
                        last_ack_seq = seq
                        break
                    elif action == "RELOAD_ROUTES":
                        r_res = manager.reload_routes(dict(cmd.get("route_params") or {}))
                        last_ack_seq = seq
                        _set_status(
                            "running",
                            "Маршруты обновлены.",
                            route_ok=bool(r_res.get("route_ok", True)),
                            route_msg=str(r_res.get("route_msg") or ""),
                            ack_seq=last_ack_seq,
                        )
            except Exception:
                pass
        time.sleep(0.18)

    manager.stop()
    _set_status("stopped", "Шлюз остановлен. Маршруты и DNS macOS восстановлены.")
    return 0
