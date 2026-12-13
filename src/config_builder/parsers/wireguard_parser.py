"""Parser for standard WireGuard and AmneziaWG (.conf) files into Mihomo wireguard proxy dicts."""

from __future__ import annotations

import ipaddress
from typing import Any

from config_builder.models import TunnelProfile

# AmneziaWG integer options
_AWG_INT_KEYS = {
    "jc": "jc",
    "jmin": "jmin",
    "jmax": "jmax",
    "s1": "s1",
    "s2": "s2",
    "s3": "s3",
    "s4": "s4",
}

# AmneziaWG header options (integer in AWG 1.0/1.5, integer or range string like '1000-2000' in AWG 2.0)
_AWG_HEADER_KEYS = {
    "h1": "h1",
    "h2": "h2",
    "h3": "h3",
    "h4": "h4",
}

# AmneziaWG v1.5+ CPS signature packets
_AWG_CPS_KEYS = {
    "i1": "i1",
    "i2": "i2",
    "i3": "i3",
    "i4": "i4",
    "i5": "i5",
}


def _split_endpoint(endpoint: str) -> tuple[str, int]:
    ep = endpoint.strip()
    if ep.startswith("[") and "]:" in ep:
        host, port_str = ep[1:].split("]:", 1)
        return host.strip(), int(port_str.strip())
    if ":" in ep:
        host, port_str = ep.rsplit(":", 1)
        return host.strip(), int(port_str.strip())
    raise ValueError(f"Некорректный Endpoint в WireGuard конфиге: {endpoint}")


def _extract_client_ips(address_value: str) -> tuple[str | None, str | None]:
    ipv4_addr: str | None = None
    ipv6_addr: str | None = None
    for raw_item in address_value.split(","):
        item = raw_item.strip()
        if not item:
            continue
        ip_part = item.split("/")[0].strip()
        try:
            ip_obj = ipaddress.ip_address(ip_part)
        except ValueError:
            continue
        if ip_obj.version == 4 and not ipv4_addr:
            ipv4_addr = str(ip_obj)
        elif ip_obj.version == 6 and not ipv6_addr:
            ipv6_addr = str(ip_obj)
    return ipv4_addr, ipv6_addr


def parse_wireguard_conf(conf_text: str, profile_name: str = "AmneziaWG") -> TunnelProfile:
    """Parse a WireGuard or AmneziaWG .conf file into a Mihomo-compatible TunnelProfile."""
    section = ""
    iface: dict[str, str] = {}
    peer: dict[str, str] = {}

    for raw_line in conf_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key_l = key.strip().lower()
        val_s = val.strip()
        if section == "interface":
            iface[key_l] = val_s
        elif section == "peer":
            peer[key_l] = val_s

    private_key = iface.get("privatekey")
    public_key = peer.get("publickey")
    endpoint = peer.get("endpoint")
    address = iface.get("address", "")

    if not private_key or not public_key or not endpoint:
        raise ValueError(
            "Конфиг WireGuard/AmneziaWG неполный: требуются PrivateKey, PublicKey и Endpoint"
        )

    server, port = _split_endpoint(endpoint)
    ipv4_addr, ipv6_addr = _extract_client_ips(address)
    if not ipv4_addr and not ipv6_addr:
        raise ValueError("В секции [Interface] не найден корректный IP в поле Address")

    # Parse AmneziaWG obfuscation parameters
    awg_opts: dict[str, Any] = {}
    for src_key, dst_key in _AWG_INT_KEYS.items():
        if src_key in iface and iface[src_key] != "":
            awg_opts[dst_key] = int(iface[src_key])

    for src_key, dst_key in _AWG_HEADER_KEYS.items():
        if src_key in iface and iface[src_key] != "":
            raw_h = iface[src_key].strip()
            awg_opts[dst_key] = int(raw_h) if raw_h.isdigit() else raw_h

    for src_key, dst_key in _AWG_CPS_KEYS.items():
        if src_key in iface and iface[src_key] != "":
            awg_opts[dst_key] = iface[src_key]

    is_amnezia = bool(awg_opts)
    protocol = "amnezia-wg" if is_amnezia else "wireguard"

    proxy: dict[str, Any] = {
        "name": profile_name,
        "type": "wireguard",
        "server": server,
        "port": port,
        "private-key": private_key,
        "public-key": public_key,
        "udp": True,
        "remote-dns-resolve": True,
        "dns": ["8.8.8.8", "1.1.1.1"],
    }

    if ipv4_addr:
        proxy["ip"] = ipv4_addr
    if ipv6_addr:
        proxy["ipv6"] = ipv6_addr

    if "presharedkey" in peer and peer["presharedkey"]:
        proxy["pre-shared-key"] = peer["presharedkey"]

    if "mtu" in iface and iface["mtu"].isdigit():
        proxy["mtu"] = int(iface["mtu"])
    else:
        proxy["mtu"] = 1280 if is_amnezia else 1420

    keepalive = peer.get("persistentkeepalive", "")
    if keepalive.isdigit() and int(keepalive) > 0:
        proxy["persistent-keepalive"] = int(keepalive)
    else:
        proxy["persistent-keepalive"] = 25

    if "allowedips" in peer and peer["allowedips"]:
        allowed = [x.strip() for x in peer["allowedips"].split(",") if x.strip()]
        if allowed:
            proxy["allowed-ips"] = allowed

    if is_amnezia:
        proxy["amnezia-wg-option"] = awg_opts

    return TunnelProfile(
        name=profile_name,
        protocol=protocol,
        server=server,
        port=port,
        raw_proxy=proxy,
        source_format="wg-conf",
    )
