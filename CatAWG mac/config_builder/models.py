"""Data models for CatAWG 3-mode routing, rules, and application configuration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from utils.formatting import normalize_cidr, normalize_process_name, sanitize_domain

DEFAULT_GEOIP_URL = "https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.dat"
DEFAULT_GEOSITE_URL = "https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.dat"
DEFAULT_MIHOMO_REPO = "MetaCubeX/mihomo"


class RoutingMode(str, Enum):
    """Three core operating modes for CatAWG."""

    SPLIT_RU_VPN = "SPLIT_RU_VPN"  # Режим 1: RU -> физ. адаптер, зарубежный -> AmneziaVPN
    ALL_VPN = "ALL_VPN"            # Режим 2: Всё через AmneziaVPN (кроме LAN и Anti-Loop)
    ALL_DIRECT = "ALL_DIRECT"      # Режим 3: Всё через физический адаптер (мимо AmneziaVPN)

    @property
    def title_ru(self) -> str:
        return {
            RoutingMode.SPLIT_RU_VPN: "Разделение: RU напрямую + зарубежный через VPN",
            RoutingMode.ALL_VPN: "Всё через AmneziaVPN",
            RoutingMode.ALL_DIRECT: "Всё через RU-трафик (напрямую)",
        }[self]

    @property
    def short_label_ru(self) -> str:
        return {
            RoutingMode.SPLIT_RU_VPN: "RU + VPN (Разделение)",
            RoutingMode.ALL_VPN: "Всё через VPN",
            RoutingMode.ALL_DIRECT: "Всё напрямую (RU)",
        }[self]

    @property
    def short_label_en(self) -> str:
        return {
            RoutingMode.SPLIT_RU_VPN: "RU + VPN (Split)",
            RoutingMode.ALL_VPN: "All via VPN",
            RoutingMode.ALL_DIRECT: "All Direct (RU)",
        }[self]


class StreamType(str, Enum):
    """Traffic streams managed by CatAWG."""

    DIRECT = "DIRECT"
    TUNNEL_1 = "TUNNEL-1"
    TUNNEL_2 = "TUNNEL-2"

    @property
    def label_ru(self) -> str:
        return {
            StreamType.DIRECT: "Прямо (RU)",
            StreamType.TUNNEL_1: "Через VPN",
            StreamType.TUNNEL_2: "Туннель 2",
        }[self]


class RuleType(str, Enum):
    """Supported flat rule types (strictly no wildcard '*')."""

    DOMAIN_SUFFIX = "DOMAIN-SUFFIX"
    DOMAIN = "DOMAIN"
    IP_CIDR = "IP-CIDR"
    PROCESS_NAME = "PROCESS-NAME"

    @property
    def label_ru(self) -> str:
        return {
            RuleType.DOMAIN_SUFFIX: "Домен + поддомены",
            RuleType.DOMAIN: "Точный домен",
            RuleType.IP_CIDR: "IP / Подсеть",
            RuleType.PROCESS_NAME: "Программа (.app)",
        }[self]


@dataclass
class TunnelProfile:
    """Normalized proxy profile (kept for backwards compatibility and tests)."""

    name: str
    protocol: str
    server: str
    port: int
    raw_proxy: dict[str, Any]
    source_format: str = "uri"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol,
            "server": self.server,
            "port": self.port,
            "raw_proxy": self.raw_proxy,
            "source_format": self.source_format,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TunnelProfile":
        return cls(
            id=data.get("id", uuid.uuid4().hex[:12]),
            name=str(data.get("name", "Unnamed")),
            protocol=str(data.get("protocol", "unknown")),
            server=str(data.get("server", "")),
            port=int(data.get("port", 0)),
            raw_proxy=dict(data.get("raw_proxy", {})),
            source_format=str(data.get("source_format", "uri")),
        )


@dataclass
class RoutingRule:
    """Optional custom override rule assigning a domain, CIDR, or .exe to DIRECT or VPN."""

    rule_type: RuleType
    value: str
    target: StreamType
    enabled: bool = True
    comment: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    def to_mihomo_rule(self) -> str:
        if self.rule_type == RuleType.IP_CIDR:
            return f"IP-CIDR,{self.value},{self.target.value},no-resolve"
        return f"{self.rule_type.value},{self.value},{self.target.value}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_type": self.rule_type.value,
            "value": self.value,
            "target": self.target.value,
            "enabled": self.enabled,
            "comment": self.comment,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RoutingRule":
        rt = RuleType(data["rule_type"])
        raw_val = str(data["value"]).strip()
        if any(ch in raw_val for ch in (",", "\r", "\n")):
            raise ValueError(f"Invalid characters in routing rule: {raw_val!r}")
        if rt in (RuleType.DOMAIN, RuleType.DOMAIN_SUFFIX):
            clean_val = sanitize_domain(raw_val)
        elif rt == RuleType.IP_CIDR:
            clean_val = normalize_cidr(raw_val)
        else:
            clean_val = normalize_process_name(raw_val)
        if any(ch in clean_val for ch in (",", "\r", "\n")):
            raise ValueError(f"Normalized rule value contains delimiters: {clean_val!r}")
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:10]),
            rule_type=rt,
            value=clean_val,
            target=StreamType(data["target"]),
            enabled=bool(data.get("enabled", True)),
            comment=str(data.get("comment", "")),
        )


@dataclass
class AppConfig:
    """Persistent configuration state of CatAWG."""

    routing_mode: RoutingMode = RoutingMode.SPLIT_RU_VPN
    tunnel_1_id: Optional[str] = None
    tunnel_2_id: Optional[str] = None
    profiles: list[TunnelProfile] = field(default_factory=list)
    rules: list[RoutingRule] = field(default_factory=list)
    default_stream: StreamType = StreamType.TUNNEL_1
    ru_preset_enabled: bool = True
    bypass_steam: bool = True
    bypass_torrents: bool = True
    selected_interface: str = "AUTO"
    intercept_external_vpn: bool = True
    external_vpn_adapter: str = "AUTO"
    auto_intercept_on_connect: bool = False
    direct_dns_mode: str = "google_cloudflare"  # google_cloudflare | system_physical
    api_port: int = 9090
    mixed_port: int = 7897
    tun_mtu: int = 1500
    tun_mtu_user_set: bool = False
    tun_stack: str = "mixed"
    theme: str = "dark"
    language: str = "ru"
    sidebar_collapsed: bool = False
    # Advanced YAML / routing / anti-leak settings (all editable in Settings UI)
    fake_ip_range: str = "198.19.0.1/16"
    all_dns_via_amnezia: bool = True
    block_browser_doh: bool = True
    force_google_ai_via_vpn: bool = True
    ai_killswitch_when_offline: bool = True
    sniffer_override_destination: bool = True
    smhnr_dns_shield: bool = True
    enforce_strong_host: bool = True
    use_split_slash1_routes: bool = True
    tcp_concurrent: bool = False
    geoip_url: str = DEFAULT_GEOIP_URL
    geosite_url: str = DEFAULT_GEOSITE_URL

    def get_profile(self, profile_id: Optional[str]) -> Optional[TunnelProfile]:
        if not profile_id:
            return None
        for profile in self.profiles:
            if profile.id == profile_id:
                return profile
        return None

    @property
    def tunnel_1(self) -> Optional[TunnelProfile]:
        return self.get_profile(self.tunnel_1_id)

    @property
    def tunnel_2(self) -> Optional[TunnelProfile]:
        return self.get_profile(self.tunnel_2_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "routing_mode": self.routing_mode.value,
            "tunnel_1_id": self.tunnel_1_id,
            "tunnel_2_id": self.tunnel_2_id,
            "profiles": [p.to_dict() for p in self.profiles],
            "rules": [r.to_dict() for r in self.rules],
            "default_stream": self.default_stream.value,
            "ru_preset_enabled": self.ru_preset_enabled,
            "bypass_steam": self.bypass_steam,
            "bypass_torrents": self.bypass_torrents,
            "selected_interface": self.selected_interface,
            "intercept_external_vpn": self.intercept_external_vpn,
            "external_vpn_adapter": self.external_vpn_adapter,
            "auto_intercept_on_connect": self.auto_intercept_on_connect,
            "direct_dns_mode": self.direct_dns_mode,
            "api_port": self.api_port,
            "mixed_port": self.mixed_port,
            "tun_mtu": self.tun_mtu,
            "tun_mtu_user_set": self.tun_mtu_user_set,
            "tun_stack": self.tun_stack,
            "theme": self.theme,
            "language": self.language,
            "sidebar_collapsed": self.sidebar_collapsed,
            "fake_ip_range": self.fake_ip_range,
            "all_dns_via_amnezia": self.all_dns_via_amnezia,
            "block_browser_doh": self.block_browser_doh,
            "force_google_ai_via_vpn": self.force_google_ai_via_vpn,
            "ai_killswitch_when_offline": self.ai_killswitch_when_offline,
            "sniffer_override_destination": self.sniffer_override_destination,
            "smhnr_dns_shield": self.smhnr_dns_shield,
            "enforce_strong_host": self.enforce_strong_host,
            "use_split_slash1_routes": self.use_split_slash1_routes,
            "tcp_concurrent": self.tcp_concurrent,
            "geoip_url": self.geoip_url,
            "geosite_url": self.geosite_url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        profiles: list[TunnelProfile] = []
        for p in (data.get("profiles") or []):
            if isinstance(p, dict):
                try:
                    profiles.append(TunnelProfile.from_dict(p))
                except (KeyError, ValueError, TypeError):
                    continue

        rules: list[RoutingRule] = []
        for r in (data.get("rules") or []):
            if isinstance(r, dict):
                try:
                    rules.append(RoutingRule.from_dict(r))
                except (KeyError, ValueError, TypeError):
                    continue

        mode_raw = data.get("routing_mode", RoutingMode.SPLIT_RU_VPN.value)
        try:
            routing_mode = RoutingMode(mode_raw)
        except ValueError:
            routing_mode = RoutingMode.SPLIT_RU_VPN

        default_stream_raw = data.get("default_stream", StreamType.TUNNEL_1.value)
        try:
            default_stream = StreamType(default_stream_raw)
        except ValueError:
            default_stream = StreamType.TUNNEL_1

        mtu_user_set = bool(data.get("tun_mtu_user_set", False))
        raw_mtu = int(data.get("tun_mtu", 1500))
        if not mtu_user_set and raw_mtu == 1280:
            raw_mtu = 1500

        return cls(
            routing_mode=routing_mode,
            tunnel_1_id=data.get("tunnel_1_id"),
            tunnel_2_id=data.get("tunnel_2_id"),
            profiles=profiles,
            rules=rules,
            default_stream=default_stream,
            ru_preset_enabled=bool(data.get("ru_preset_enabled", True)),
            bypass_steam=bool(data.get("bypass_steam", True)),
            bypass_torrents=bool(data.get("bypass_torrents", True)),
            selected_interface=str(data.get("selected_interface", "AUTO")),
            intercept_external_vpn=bool(data.get("intercept_external_vpn", True)),
            external_vpn_adapter=str(data.get("external_vpn_adapter", "AUTO")),
            auto_intercept_on_connect=False,
            direct_dns_mode=str(data.get("direct_dns_mode", "google_cloudflare")),
            api_port=int(data.get("api_port", 9090)),
            mixed_port=int(data.get("mixed_port", 7897)),
            tun_mtu=raw_mtu,
            tun_mtu_user_set=mtu_user_set,
            tun_stack=str(data.get("tun_stack", "mixed")),
            theme=str(data.get("theme", "dark")),
            language=str(data.get("language", "ru")),
            sidebar_collapsed=bool(data.get("sidebar_collapsed", False)),
            fake_ip_range=str(data.get("fake_ip_range", "198.19.0.1/16")),
            all_dns_via_amnezia=bool(data.get("all_dns_via_amnezia", True)),
            block_browser_doh=bool(data.get("block_browser_doh", True)),
            force_google_ai_via_vpn=bool(data.get("force_google_ai_via_vpn", True)),
            ai_killswitch_when_offline=bool(data.get("ai_killswitch_when_offline", True)),
            sniffer_override_destination=bool(data.get("sniffer_override_destination", True)),
            smhnr_dns_shield=bool(data.get("smhnr_dns_shield", True)),
            enforce_strong_host=bool(data.get("enforce_strong_host", True)),
            use_split_slash1_routes=bool(data.get("use_split_slash1_routes", True)),
            tcp_concurrent=bool(data.get("tcp_concurrent", False)),
            geoip_url=str(data.get("geoip_url", DEFAULT_GEOIP_URL) or DEFAULT_GEOIP_URL),
            geosite_url=str(data.get("geosite_url", DEFAULT_GEOSITE_URL) or DEFAULT_GEOSITE_URL),
        )
