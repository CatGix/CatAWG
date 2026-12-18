"""Automatic CatAWG application update checker and installer launcher via GitHub Releases."""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import re
import sys
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests
from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("netgate.app_updater")

APP_VERSION = "1.03"
APP_RELEASES_API = "https://api.github.com/repos/CatGix/CatAWG/releases/latest"
APP_RELEASES_PAGE = "https://github.com/CatGix/CatAWG/releases"
USER_AGENT = f"CatAWG-Updater/{APP_VERSION}"

_TRUSTED_GITHUB_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
)
_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:(-[A-Za-z0-9._-]+))?(?:\+[A-Za-z0-9._-]+)?$")


def is_trusted_github_url(url: str) -> bool:
    """Return True only for HTTPS URLs hosted on official GitHub download domains."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host in _TRUSTED_GITHUB_HOSTS


def parse_version_tuple(version_str: str) -> tuple[int, ...]:
    """Parse the numeric core of a semver-like tag (e.g. 'v1.03', '1.04-beta1' -> (1, 4))."""
    m = _VERSION_RE.match((version_str or "").strip())
    if not m:
        return ()
    return tuple(int(p) for p in m.group(1).split("."))


def _is_prerelease(version_str: str) -> bool:
    m = _VERSION_RE.match((version_str or "").strip())
    return bool(m and m.group(2))


def is_newer_version(latest_tag: str, current_version: str = APP_VERSION) -> bool:
    """Return True if latest_tag represents a strictly newer version than current_version."""
    latest = parse_version_tuple(latest_tag)
    current = parse_version_tuple(current_version)
    if not latest or not current:
        return False
    max_len = max(len(latest), len(current))
    latest_padded = latest + (0,) * (max_len - len(latest))
    current_padded = current + (0,) * (max_len - len(current))
    if latest_padded != current_padded:
        return latest_padded > current_padded
    # Equal core numbers: final release is newer than a pre-release (e.g. 1.03 > 1.03-beta1)
    return _is_prerelease(current_version) and not _is_prerelease(latest_tag)


def _extract_asset_sha256(asset: dict) -> str:
    digest = str(asset.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        hex_part = digest[7:].strip()
        if re.fullmatch(r"[0-9a-f]{64}", hex_part):
            return hex_part
    return ""


def pick_release_asset(
    assets: list[dict],
    platform_name: Optional[str] = None,
    arch_name: Optional[str] = None,
) -> tuple[str, str]:
    """Pick the best installer (name, download_url) for the current OS/arch from GitHub release assets."""
    name, url, _ = pick_release_asset_with_digest(assets, platform_name=platform_name, arch_name=arch_name)
    return name, url


def pick_release_asset_with_digest(
    assets: list[dict],
    platform_name: Optional[str] = None,
    arch_name: Optional[str] = None,
) -> tuple[str, str, str]:
    """Pick the best installer (name, download_url, sha256_or_empty) for the current OS/arch."""
    plat = platform_name or sys.platform
    arch = (arch_name or platform.machine() or "").lower()
    is_arm = "arm" in arch or "aarch64" in arch
    candidates: list[tuple[int, str, str, str]] = []
    for asset in assets or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not name or not url or not is_trusted_github_url(url):
            continue
        sha256 = _extract_asset_sha256(asset)
        low = name.lower()
        if plat == "win32" and low.endswith(".exe"):
            score = 10
            if "windows" in low or "win" in low:
                score += 5
            if (is_arm and "arm64" in low) or (not is_arm and ("x64" in low or "amd64" in low)):
                score += 3
            candidates.append((score, name, url, sha256))
        elif plat == "darwin" and (low.endswith(".pkg") or low.endswith(".dmg")):
            score = 10 if low.endswith(".pkg") else 8
            if "macos" in low or "darwin" in low:
                score += 5
            if (is_arm and "arm64" in low) or (not is_arm and ("x86_64" in low or "intel" in low)):
                score += 3
            candidates.append((score, name, url, sha256))
    if not candidates:
        return "", "", ""
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, best_name, best_url, best_sha = candidates[0]
    return best_name, best_url, best_sha


class AppUpdateCheckWorker(QThread):
    """Checks https://api.github.com/repos/CatGix/CatAWG/releases/latest off the UI thread."""

    finished_check = Signal(bool, str, str, str, str, str)  # ok, latest_tag, asset_name, asset_url, sha256, release_url

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

    def run(self) -> None:
        try:
            resp = requests.get(
                APP_RELEASES_API,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/vnd.github+json",
                },
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("Unexpected GitHub API payload")
            latest_tag = str(data.get("tag_name") or "").strip()
            html_url = str(data.get("html_url") or APP_RELEASES_PAGE).strip()
            if not is_trusted_github_url(html_url):
                html_url = APP_RELEASES_PAGE
            assets = data.get("assets") if isinstance(data.get("assets"), list) else []
            asset_name, asset_url, asset_sha = pick_release_asset_with_digest(assets)
            self.finished_check.emit(True, latest_tag, asset_name, asset_url, asset_sha, html_url)
        except Exception as exc:
            logger.debug("CatAWG release check skipped/failed: %s", exc)
            self.finished_check.emit(False, "", "", "", "", APP_RELEASES_PAGE)


class AppUpdateDownloadWorker(QThread):
    """Downloads the CatAWG installer asset into an isolated 0o700 temporary directory and verifies SHA-256."""

    progress_percent = Signal(int)
    finished_download = Signal(bool, str, str)  # ok, local_path_or_empty, error_message

    def __init__(
        self,
        asset_name: str,
        asset_url: str,
        expected_sha256: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._asset_name = asset_name
        self._asset_url = asset_url
        self._expected_sha256 = (expected_sha256 or "").strip().lower()

    def run(self) -> None:
        tmp_path: Optional[Path] = None
        try:
            if not is_trusted_github_url(self._asset_url):
                raise ValueError("URL загрузки не принадлежит доверенным доменам GitHub.")

            update_dir = Path(tempfile.mkdtemp(prefix="CatAWGUpdate_"))
            try:
                os.chmod(update_dir, 0o700)
            except OSError:
                pass

            safe_name = Path(self._asset_name).name
            if not safe_name or safe_name in (".", ".."):
                raise ValueError("Некорректное имя файла обновления.")
            dest_path = update_dir / safe_name
            tmp_path = update_dir / f"{safe_name}.part"

            hasher = hashlib.sha256()
            with requests.get(
                self._asset_url,
                headers={"User-Agent": USER_AGENT},
                stream=True,
                timeout=30,
            ) as resp:
                resp.raise_for_status()
                if not is_trusted_github_url(resp.url):
                    raise ValueError(f"Недоверенный редирект при загрузке: {resp.url}")
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                last_pct = -1
                with tmp_path.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=131072):
                        if self.isInterruptionRequested():
                            tmp_path.unlink(missing_ok=True)
                            self.finished_download.emit(False, "", "Загрузка отменена.")
                            return
                        if not chunk:
                            continue
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = min(100, int(downloaded * 100 / total))
                            if pct != last_pct:
                                last_pct = pct
                                self.progress_percent.emit(pct)

            if self._expected_sha256:
                actual_sha = hasher.hexdigest().lower()
                if actual_sha != self._expected_sha256:
                    tmp_path.unlink(missing_ok=True)
                    raise ValueError(
                        f"Контрольная сумма SHA-256 установщика не совпадает (ожидалось {self._expected_sha256[:12]}...)."
                    )

            tmp_path.replace(dest_path)
            self.finished_download.emit(True, str(dest_path), "")
        except Exception as exc:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            logger.warning("Failed to download CatAWG update: %s", exc)
            self.finished_download.emit(False, "", str(exc))
