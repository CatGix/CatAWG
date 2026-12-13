"""Built-in routing presets: RFC1918 local networks, RU direct, router-level LAN Steam bypass, and Torrent bypass."""

from __future__ import annotations

# Private / link-local / loopback subnets excluded from VPN tunneling.
# NOTE: 100.64.0.0/10 (CGNAT) is intentionally NOT here because AmneziaVPN / WireGuard
# uses 100.64.0.0/10 for its own tunnel IP (e.g. 100.81.x.x) and internal SmartDNS (100.64.0.1)!
PRIVATE_SUBNETS: list[str] = [
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "224.0.0.0/4",
]

# Flat domain suffixes for Russian banking, government services, and marketplaces
RU_DIRECT_DOMAIN_SUFFIXES: list[str] = [
    # Top-level Russian zones
    "ru",
    "su",
    "xn--p1ai",  # .рф (punycode)
    "xn--p1acf",  # .рус
    "xn--80adxhks",  # .москва
    # Government & public services
    "gosuslugi.ru",
    "nalog.gov.ru",
    "mos.ru",
    "esia.gosuslugi.ru",
    # Major banks & payment systems
    "sberbank.ru",
    "sber.ru",
    "tbank.ru",
    "tinkoff.ru",
    "alfabank.ru",
    "vtb.ru",
    "gazprombank.ru",
    "raiffeisen.ru",
    "ozon.ru",
    "wildberries.ru",
    "yandex.ru",
    "ya.ru",
    "vk.com",
    "vk.me",
    "mail.ru",
    "avito.ru",
    "kinopoisk.ru",
    "2gis.ru",
]

# =========================================================================
# Router-level LAN Steam / Valve bypass (catches Steam on THIS PC and ANY PC in the LAN!)
# =========================================================================
STEAM_DIRECT_DOMAIN_SUFFIXES: list[str] = [
    "steampowered.com",
    "steamcommunity.com",
    "steamstatic.com",
    "steamcontent.com",
    "steamgames.com",
    "steam-chat.com",
    "steamserver.net",
    "steamusercontent.com",
    "steam-usercontent.com",
    "steamvideo.com",
    "steam-api.com",
    "steamcdn-a.akamaihd.net",
    "steampipe.akamaized.net",
    "steampipe-kr.akamaized.net",
    "steampipe-partner.akamaized.net",
    "valvesoftware.com",
    "valve.net",
    "s.team",
    "steamdb.info",
    "dota2.com",
    "counter-strike.net",
    "underlords.com",
    "playartifact.com",
    "csgo.wmsj.cn",
    "wmsjsteam.com",
]

# Official Valve Corporation (AS32590) IPv4 CIDR blocks — intercepts raw-IP Steam CM, SDR relays & game traffic
# from ANY device in the local network even when Steam runs on another PC!
STEAM_VALVE_CIDRS: list[str] = [
    "45.121.184.0/22",
    "103.10.124.0/23",
    "103.28.54.0/23",
    "146.66.152.0/21",
    "155.133.224.0/19",
    "162.254.192.0/21",
    "185.25.180.0/22",
    "190.217.32.0/22",
    "192.69.96.0/22",
    "205.196.6.0/24",
    "208.64.200.0/22",
    "208.78.164.0/22",
]

# Steam client / Steam Datagram Relay / P2P / CM network ports (router-level L4 interception across LAN)
STEAM_DIRECT_PORTS: list[str] = [
    "27000-27100",
    "4380",
]

STEAM_DIRECT_PROCESSES: list[str] = [
    "steam.exe",
    "steamwebhelper.exe",
    "steamservice.exe",
    "steam_osx",
    "Steam",
    "steamwebhelper",
]

# =========================================================================
# BitTorrent / P2P bypass (toggleable independently from Steam)
# =========================================================================
TORRENT_DIRECT_PROCESSES: list[str] = [
    "qbittorrent.exe",
    "uTorrent.exe",
    "BitTorrent.exe",
    "transmission-qt.exe",
    "Deluge.exe",
    "Zona.exe",
    "MediaGet.exe",
    "tixati.exe",
    "BiglyBT.exe",
    "qbittorrent",
    "Transmission",
    "uTorrent Web",
    "Deluge",
    "Folx",
]

TORRENT_DIRECT_PORTS: list[str] = [
    "6881-6889",
    "6969",
    "51413",
]

TORRENT_TRACKER_DOMAINS: list[str] = [
    "router.bittorrent.com",
    "dht.transmissionbt.com",
    "router.utorrent.com",
    "tracker.opentrackr.org",
    "open.stealth.si",
]

# Backwards-compatible combined alias
RU_DIRECT_PROCESSES: list[str] = STEAM_DIRECT_PROCESSES + TORRENT_DIRECT_PROCESSES

# Fake-IP filter entries: domains that require real IP resolution for OS & LAN stability
FAKE_IP_FILTER: list[str] = [
    "+.lan",
    "+.local",
    "+.home.arpa",
    "localhost.ptlogin2.qq.com",
    "dns.msftncsi.com",
    "www.msftncsi.com",
    "ipv6.msftncsi.com",
    "www.msftconnecttest.com",
    "ipv6.msftconnecttest.com",
    "time.windows.com",
    "time.nist.gov",
    "time.apple.com",
    "pool.ntp.org",
    "+.ntp.org",
    "stun.*",
    "+.stun.*.*",
    "+.stun.*.*.*",
]


# High-priority AI, LLM & ALL Google domains (ALWAYS forced strictly through AmneziaVPN above RU preset!)
AI_VPN_DOMAIN_SUFFIXES: list[str] = [
    # ALL Google & Gemini / AI Studio / YouTube / Accounts (including google.ru so it NEVER leaks via .ru!)
    "google.com",
    "google.ru",
    "googleapis.com",
    "gstatic.com",
    "googleusercontent.com",
    "googlevideo.com",
    "youtube.com",
    "youtu.be",
    "ggpht.com",
    "gvt1.com",
    "gvt2.com",
    "1e100.net",
    "withgoogle.com",
    "deepmind.com",
    "deepmind.google",
    "labs.google",
    "notebooklm.google",
    "notebooklm.google.com",
    "ai.google.dev",
    "gemini.google.com",
    "aistudio.google.com",
    "generativelanguage.googleapis.com",
    "alkalimakersuite-pa.clients6.google.com",
    "proactivebackend-pa.googleapis.com",
    "clients6.google.com",
    "g.co",
    "goo.gl",
    # OpenAI / ChatGPT / Sora + Auth / Captcha / Telemetry
    "openai.com",
    "chatgpt.com",
    "oaistatic.com",
    "oaiusercontent.com",
    "openaiapi-site.azureedge.net",
    "sora.com",
    "auth0.com",
    "identrust.com",
    "arkoselabs.com",
    "challenges.cloudflare.com",
    "statsigapi.net",
    "featuregates.org",
    "intercom.io",
    "intercomcdn.com",
    "sentry.io",
    # Anthropic / Claude
    "anthropic.com",
    "claude.ai",
    "claude.com",
    "claudeusercontent.com",
    # Other popular AI platforms
    "perplexity.ai",
    "midjourney.com",
    "x.ai",
    "grok.com",
    "copilot.microsoft.com",
    "cursor.sh",
    "cursor.com",
    "poe.com",
    "elevenlabs.io",
    "suno.com",
    "suno.ai",
    "runwayml.com",
    "huggingface.co",
    # DNS/IP leak test sites
    "dnsleaktest.com",
    "ipleak.net",
    "browserleaks.com",
    "whoer.net",
]

# Browser Secure DNS (DoH) endpoints blocked in Mode 1 & Mode 2 so Chrome/Edge/Firefox
# cannot bypass AmneziaVPN's internal 100.64.0.1 SmartDNS!
BROWSER_DOH_BLOCK_DOMAINS: list[str] = [
    "dns.google",
    "dns.google.com",
    "cloudflare-dns.com",
    "chrome.cloudflare-dns.com",
    "mozilla.cloudflare-dns.com",
    "one.one.one.one",
    "dns.quad9.net",
    "doh.opendns.com",
    "dns.adguard-dns.com",
    "dns.adguard.com",
    "dns.yandex.ru",
    "common.dot.dns.yandex.net",
    "dns.nextdns.io",
]

# Desktop AI client executables forced strictly through AmneziaVPN in Mode 1
AI_VPN_PROCESSES: list[str] = [
    "ChatGPT.exe",
    "Gemini.exe",
    "Claude.exe",
    "Cursor.exe",
    "ChatGPT",
    "Gemini",
    "Claude",
    "Cursor",
]


def build_doh_block_rules() -> list[str]:
    """Reject third-party browser DoH/DoT so 100% of DNS queries go through CatAWG -> AmneziaVPN."""
    rules = [f"DOMAIN,{dom},REJECT" for dom in BROWSER_DOH_BLOCK_DOMAINS]
    rules.append("DST-PORT,853,REJECT")
    return rules


def build_ai_vpn_rules(vpn_target: str = "TUNNEL-1", has_geodata: bool = True) -> list[str]:
    """Generate flat PROCESS-NAME, DOMAIN-SUFFIX & GEOSITE rules forcing ALL Google & AI strictly through VPN."""
    rules = [f"PROCESS-NAME,{proc},{vpn_target}" for proc in AI_VPN_PROCESSES]
    rules.extend(f"DOMAIN-SUFFIX,{suffix},{vpn_target}" for suffix in AI_VPN_DOMAIN_SUFFIXES)
    if has_geodata:
        rules.append(f"GEOSITE,google,{vpn_target}")
        rules.append(f"GEOSITE,openai,{vpn_target}")
        rules.append(f"GEOSITE,anthropic,{vpn_target}")
    return rules


# External VPN client executables that MUST bypass CatAWG directly to the physical adapter (Anti-Loop).
EXTERNAL_VPN_CLIENT_PROCESSES: list[str] = [
    "AmneziaVPN.exe",
    "AmneziaVPN-service.exe",
    "AmneziaWG.exe",
    "amneziawg.exe",
    "awg.exe",
    "wireguard.exe",
    "wireguard-go.exe",
    "xray.exe",
    "xray-core.exe",
    "amnezia-xray.exe",
    "AmneziaXray.exe",
    "v2ray.exe",
    "openvpn.exe",
    "amnezia-openvpn.exe",
    "Outline.exe",
    "tun2socks.exe",
    "amnezia-tun2socks.exe",
    "tun2socks-windows-amd64.exe",
    "sing-box.exe",
    "ck-client.exe",
    "ss-local.exe",
    "sslocal.exe",
    # macOS native VPN client binaries
    "AmneziaVPN",
    "AmneziaVPN-service",
    "AmneziaWG",
    "amneziawg-go",
    "awg",
    "wireguard-go",
    "xray",
    "xray-core",
    "amnezia-xray",
    "v2ray",
    "openvpn",
    "amnezia-openvpn",
    "Outline",
    "tun2socks",
    "amnezia-tun2socks",
    "sing-box",
    "ck-client",
    "ss-local",
    "sslocal",
    "Happ",
]

# Full executable path regexes for VPN suites whose helper binaries live inside their install directory
EXTERNAL_VPN_PATH_REGEXES: list[str] = [
    r"(?i).*amneziavpn.*",
]


def build_steam_rules(target: str = "DIRECT-PHYSICAL", has_geodata: bool = True) -> list[str]:
    """Generate router-level LAN + local Steam rules (domains, Valve AS32590 CIDRs, L4 ports, GEOSITE, processes).

    Works identically for Steam running on THIS PC or on ANY OTHER PC in the local network!
    """
    rules: list[str] = []
    for proc in STEAM_DIRECT_PROCESSES:
        rules.append(f"PROCESS-NAME,{proc},{target}")
    for suffix in STEAM_DIRECT_DOMAIN_SUFFIXES:
        rules.append(f"DOMAIN-SUFFIX,{suffix},{target}")
    if has_geodata:
        rules.append(f"GEOSITE,steam,{target}")
    for cidr in STEAM_VALVE_CIDRS:
        rules.append(f"IP-CIDR,{cidr},{target},no-resolve")
    for port_spec in STEAM_DIRECT_PORTS:
        rules.append(f"DST-PORT,{port_spec},{target}")
    return rules


def build_torrent_rules(target: str = "DIRECT-PHYSICAL") -> list[str]:
    """Generate BitTorrent / P2P rules (local torrent clients + router-level BitTorrent DHT/tracker domains & ports)."""
    rules: list[str] = []
    for proc in TORRENT_DIRECT_PROCESSES:
        rules.append(f"PROCESS-NAME,{proc},{target}")
    for dom in TORRENT_TRACKER_DOMAINS:
        rules.append(f"DOMAIN-SUFFIX,{dom},{target}")
    for port_spec in TORRENT_DIRECT_PORTS:
        rules.append(f"DST-PORT,{port_spec},{target}")
    return rules


def build_ru_preset_rules(has_geodata: bool = True, direct_target: str = "DIRECT-PHYSICAL") -> list[str]:
    """Generate flat Mihomo rules for Russian sites, banks, and government services."""
    rules: list[str] = []

    for suffix in RU_DIRECT_DOMAIN_SUFFIXES:
        rules.append(f"DOMAIN-SUFFIX,{suffix},{direct_target}")

    if has_geodata:
        rules.append(f"GEOSITE,category-ru,{direct_target}")
        rules.append(f"GEOIP,RU,{direct_target},no-resolve")

    return rules
