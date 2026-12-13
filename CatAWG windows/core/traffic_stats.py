"""Persistent per-interface traffic statistics (1h / 1d / 1m) stored as minute buckets."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Literal

from utils.logger import get_app_data_dir

logger = logging.getLogger("netgate.traffic_stats")

RETENTION_SECONDS = 31 * 24 * 3600  # 31 days
SAVE_INTERVAL_SEC = 10.0

PeriodKey = Literal["1h", "1d", "1m"]


class TrafficStatsStore:
    """Tracks cumulative RU (DIRECT) and AmneziaVPN (TUNNEL-1/2) traffic with independent per-period resets."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_app_data_dir() / "traffic_stats.json")
        # Map minute_epoch (int) -> [ru_rx, ru_tx, vpn_rx, vpn_tx]
        self._buckets: dict[int, list[int]] = {}
        # Map period ("1h" | "1d" | "1m") -> {"cutoff_min": int, "sub": [ru_rx, ru_tx, vpn_rx, vpn_tx]}
        self._resets: dict[str, dict[str, object]] = {}
        self._dirty = False
        self._last_save_ts = 0.0
        self.load()

    def load(self) -> None:
        if not self._path.is_file():
            self._buckets = {}
            self._resets = {}
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            buckets_raw = raw.get("buckets") if isinstance(raw, dict) else {}
            parsed: dict[int, list[int]] = {}
            cutoff_min = int((time.time() - RETENTION_SECONDS) // 60)
            if isinstance(buckets_raw, dict):
                for k, v in buckets_raw.items():
                    try:
                        m = int(k)
                        if m < cutoff_min or not isinstance(v, list) or len(v) != 4:
                            continue
                        parsed[m] = [max(0, int(x)) for x in v]
                    except (TypeError, ValueError):
                        continue
            self._buckets = parsed

            resets_raw = raw.get("resets") if isinstance(raw, dict) else {}
            parsed_resets: dict[str, dict[str, object]] = {}
            if isinstance(resets_raw, dict):
                for pkey in ("1h", "1d", "1m"):
                    entry = resets_raw.get(pkey)
                    if isinstance(entry, dict):
                        c_min = int(entry.get("cutoff_min", 0) or 0)
                        sub = entry.get("sub")
                        if isinstance(sub, list) and len(sub) == 4:
                            parsed_resets[pkey] = {
                                "cutoff_min": c_min,
                                "sub": [max(0, int(x)) for x in sub],
                            }
            self._resets = parsed_resets
        except Exception as exc:
            logger.warning("Failed to load traffic_stats.json: %s", exc)
            self._buckets = {}
            self._resets = {}

    def save(self, force: bool = False) -> None:
        if not self._dirty and not force:
            return
        now = time.monotonic()
        if not force and (now - self._last_save_ts < SAVE_INTERVAL_SEC):
            return
        self._prune()
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "buckets": {str(k): v for k, v in self._buckets.items()},
                "resets": self._resets,
            }
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            tmp.replace(self._path)
            self._dirty = False
            self._last_save_ts = now
        except Exception as exc:
            logger.debug("Failed to save traffic_stats.json: %s", exc)

    def _prune(self) -> None:
        cutoff_min = int((time.time() - RETENTION_SECONDS) // 60)
        stale = [m for m in self._buckets if m < cutoff_min]
        for m in stale:
            self._buckets.pop(m, None)

    def record_delta(self, ru_rx: int, ru_tx: int, vpn_rx: int, vpn_tx: int) -> None:
        if ru_rx <= 0 and ru_tx <= 0 and vpn_rx <= 0 and vpn_tx <= 0:
            return
        cur_min = int(time.time() // 60)
        bucket = self._buckets.get(cur_min)
        if bucket is None:
            bucket = [0, 0, 0, 0]
            self._buckets[cur_min] = bucket
        bucket[0] += max(0, int(ru_rx))
        bucket[1] += max(0, int(ru_tx))
        bucket[2] += max(0, int(vpn_rx))
        bucket[3] += max(0, int(vpn_tx))
        self._dirty = True
        self.save(force=False)

    def get_totals(self, period: PeriodKey) -> tuple[int, int, int, int]:
        """Return (ru_rx, ru_tx, vpn_rx, vpn_tx) in bytes for '1h', '1d', or '1m'."""
        seconds = {"1h": 3600, "1d": 24 * 3600, "1m": 30 * 24 * 3600}[period]
        window_start_min = int((time.time() - seconds) // 60)

        reset_info = self._resets.get(period)
        reset_min = int(reset_info.get("cutoff_min", 0)) if reset_info else 0  # type: ignore[arg-type]
        effective_start_min = max(window_start_min, reset_min)

        ru_rx = ru_tx = vpn_rx = vpn_tx = 0
        for m, b in self._buckets.items():
            if m >= effective_start_min:
                ru_rx += b[0]
                ru_tx += b[1]
                vpn_rx += b[2]
                vpn_tx += b[3]

        if reset_info and reset_min >= window_start_min:
            sub = reset_info.get("sub") or [0, 0, 0, 0]
            ru_rx = max(0, ru_rx - int(sub[0]))  # type: ignore[index]
            ru_tx = max(0, ru_tx - int(sub[1]))  # type: ignore[index]
            vpn_rx = max(0, vpn_rx - int(sub[2]))  # type: ignore[index]
            vpn_tx = max(0, vpn_tx - int(sub[3]))  # type: ignore[index]

        return ru_rx, ru_tx, vpn_rx, vpn_tx

    def reset(self, period: PeriodKey = "1m") -> None:
        """Reset only the specified period ('1h', '1d', or '1m') without affecting other periods."""
        cur_min = int(time.time() // 60)
        cur_bucket = self._buckets.get(cur_min, [0, 0, 0, 0])
        self._resets[period] = {
            "cutoff_min": cur_min,
            "sub": [int(cur_bucket[0]), int(cur_bucket[1]), int(cur_bucket[2]), int(cur_bucket[3])],
        }
        self._dirty = True
        self.save(force=True)
