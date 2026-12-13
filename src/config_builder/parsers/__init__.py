"""Unified entry points for importing VPN profiles from URIs, WireGuard/AmneziaWG .conf, and Clash YAML."""

from __future__ import annotations

from pathlib import Path

from config_builder.models import TunnelProfile
from config_builder.parsers.clash_parser import parse_clash_yaml
from config_builder.parsers.uri_parser import parse_proxy_uris
from config_builder.parsers.wireguard_parser import parse_wireguard_conf


def import_profiles_from_text(text: str, default_name: str = "Imported") -> list[TunnelProfile]:
    """Auto-detect format (URI list, WireGuard/AmneziaWG .conf, or Clash YAML) and parse profiles."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("Пустой текст конфигурации")

    # 1. WireGuard / AmneziaWG INI format
    if "[Interface]" in stripped and "[Peer]" in stripped:
        return [parse_wireguard_conf(stripped, profile_name=default_name)]

    # 2. Proxy URI links (vless://, vmess://, trojan://, ss://)
    lower = stripped.lower()
    if any(
        lower.startswith(scheme) or f"\n{scheme}" in lower
        for scheme in ("vless://", "vmess://", "trojan://", "ss://")
    ):
        return parse_proxy_uris(stripped)

    # 3. Clash / Clash Verge YAML
    if "proxies:" in stripped or ("type:" in stripped and "server:" in stripped):
        return parse_clash_yaml(stripped)

    # 4. Fallback: maybe base64-encoded subscription of URIs
    return parse_proxy_uris(stripped)


def import_profiles_from_file(file_path: str | Path) -> list[TunnelProfile]:
    """Read a .conf, .yaml/.yml, or .txt file and parse tunnel profiles."""
    path = Path(file_path)
    content = path.read_text(encoding="utf-8-sig")
    suffix = path.suffix.lower()

    if suffix == ".conf":
        return [parse_wireguard_conf(content, profile_name=path.stem)]
    if suffix in (".yaml", ".yml"):
        return parse_clash_yaml(content)

    return import_profiles_from_text(content, default_name=path.stem)


__all__ = [
    "import_profiles_from_file",
    "import_profiles_from_text",
    "parse_clash_yaml",
    "parse_proxy_uris",
    "parse_wireguard_conf",
]
