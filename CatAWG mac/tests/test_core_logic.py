"""Unit tests verifying 3 routing modes, IP-DoH/198.19 Fake-IP, AmneziaVPN interception, and route tester."""

from __future__ import annotations

import unittest

import yaml

from config_builder.generator import (
    DIRECT_PHYSICAL_PROXY_NAME,
    GOOGLE_CLOUDFLARE_DOH,
    NETGATE_FAKE_IP_RANGE,
    TUN_DEVICE_NAME,
    TUNNEL_1_PROXY_NAME,
    generate_mihomo_config,
)
from config_builder.models import AppConfig, RoutingMode, RoutingRule, RuleType, StreamType
from network.route_tester import test_route
from utils.formatting import sanitize_domain


class TestCatAWGThreeModes(unittest.TestCase):
    def test_sanitize_domain_flat_rules(self) -> None:
        self.assertEqual(sanitize_domain("https://YouTube.com/watch?v=123"), "youtube.com")
        self.assertEqual(sanitize_domain("*.openai.com"), "openai.com")
        self.assertEqual(sanitize_domain("госуслуги.рф"), "xn--c1aapkosapc.xn--p1ai")
        with self.assertRaises(ValueError):
            sanitize_domain("sub.*.example.com")

    def test_mode_1_split_ru_vpn(self) -> None:
        """Mode 1: RU -> Ethernet 3, Foreign -> AmneziaVPN, Fake-IP 198.19/16, IP-DoH, Sniffer ON."""
        cfg = AppConfig(routing_mode=RoutingMode.SPLIT_RU_VPN, intercept_external_vpn=True)
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_host_cidrs=["153.76.151.108/32"],
            external_vpn_dns=["100.64.0.1", "8.8.4.4"],
        )
        parsed = yaml.safe_load(res.yaml_text)

        # 100% ALL DNS strictly via AmneziaVPN's internal SmartDNS (100.64.0.1) — ZERO direct DNS leaks!
        self.assertEqual(parsed["dns"]["fake-ip-range"], NETGATE_FAKE_IP_RANGE)
        self.assertFalse(parsed["dns"]["respect-rules"])
        self.assertEqual(
            parsed["dns"]["nameserver"],
            [
                "udp://100.64.0.1:53#TUNNEL-1",
                "tcp://100.64.0.1:53#TUNNEL-1",
            ],
        )
        self.assertNotIn("direct-nameserver", parsed["dns"])
        self.assertNotIn("nameserver-policy", parsed["dns"])
        self.assertTrue(parsed["sniffer"]["enable"])
        self.assertTrue(parsed["sniffer"]["sniff"]["TLS"]["override-destination"])
        self.assertTrue(parsed["sniffer"]["sniff"]["QUIC"]["override-destination"])
        self.assertEqual(parsed["tun"]["device"], TUN_DEVICE_NAME)
        self.assertFalse(parsed["tun"]["strict-route"])
        self.assertEqual(parsed["tun"]["mtu"], 1500)
        self.assertEqual(parsed["tun"]["route-address"], ["0.0.0.0/2", "64.0.0.0/2", "128.0.0.0/2", "192.0.0.0/2"])
        self.assertNotIn("route-exclude-address", parsed["tun"])
        # Anti-FakeIP-Poisoning: dns-hijack MUST NOT hijack 100.64.0.1:53 or use wildcard any:53!
        hijack = parsed["tun"]["dns-hijack"]
        self.assertNotIn("any:53", hijack)
        self.assertNotIn("100.64.0.1:53", hijack)
        self.assertIn("1.1.1.1:53", hijack)
        self.assertIn("198.19.0.2:53", hijack)

        proxies = {p["name"]: p for p in parsed["proxies"]}
        self.assertEqual(proxies[DIRECT_PHYSICAL_PROXY_NAME]["interface-name"], "Ethernet 3")
        self.assertTrue(proxies[DIRECT_PHYSICAL_PROXY_NAME]["udp"])
        self.assertEqual(proxies[TUNNEL_1_PROXY_NAME]["interface-name"], "AmneziaVPN")
        self.assertTrue(proxies[TUNNEL_1_PROXY_NAME]["udp"])

        rules = parsed["rules"]
        self.assertEqual(rules[0], f"IP-CIDR,153.76.151.108/32,{DIRECT_PHYSICAL_PROXY_NAME},no-resolve")
        # mihomo.exe must NOT be routed to DIRECT-PHYSICAL (prevents silent loopback leak)
        self.assertNotIn(f"PROCESS-NAME,mihomo.exe,{DIRECT_PHYSICAL_PROXY_NAME}", rules)
        # 100.64.0.1 and 100.64.0.0/10 MUST route into TUNNEL-1
        self.assertIn("IP-CIDR,100.64.0.1/32,TUNNEL-1,no-resolve", rules)
        self.assertIn("IP-CIDR,100.64.0.0/10,TUNNEL-1,no-resolve", rules)
        # Third-party browser DoH/DoT blocked so Chrome/Edge/Firefox use 100.64.0.1
        self.assertIn("DOMAIN,dns.google,REJECT", rules)
        self.assertIn("DOMAIN,cloudflare-dns.com,REJECT", rules)
        self.assertIn("DST-PORT,853,REJECT", rules)
        # All Google (incl. google.ru) & AI MUST appear before RU preset
        google_ru_idx = rules.index("DOMAIN-SUFFIX,google.ru,TUNNEL-1")
        ai_idx = rules.index("DOMAIN-SUFFIX,chatgpt.com,TUNNEL-1")
        ru_idx = rules.index(f"GEOSITE,category-ru,{DIRECT_PHYSICAL_PROXY_NAME}")
        self.assertLess(google_ru_idx, ru_idx)
        self.assertLess(ai_idx, ru_idx)
        self.assertIn("GEOSITE,google,TUNNEL-1", rules)
        self.assertIn("GEOSITE,openai,TUNNEL-1", rules)
        self.assertEqual(rules[-1], "MATCH,TUNNEL-1")

    def test_ai_killswitch_when_amnezia_offline(self) -> None:
        """When AmneziaVPN is NOT connected, AI domains must be REJECTed (zero region leak!)."""
        cfg = AppConfig(routing_mode=RoutingMode.SPLIT_RU_VPN, intercept_external_vpn=True)
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="",
        )
        parsed = yaml.safe_load(res.yaml_text)
        rules = parsed["rules"]
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com,REJECT", rules)
        self.assertIn("DOMAIN-SUFFIX,gemini.google.com,REJECT", rules)
        self.assertIn("PROCESS-NAME,Gemini.exe,REJECT", rules)
        self.assertFalse(parsed["tun"]["strict-route"])

    def test_mode_2_all_vpn(self) -> None:
        """Mode 2: All internet traffic goes through AmneziaVPN (only LAN & Anti-Loop go DIRECT)."""
        cfg = AppConfig(routing_mode=RoutingMode.ALL_VPN, intercept_external_vpn=True)
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_host_cidrs=["153.76.151.108/32"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        rules = parsed["rules"]
        self.assertNotIn(f"GEOSITE,category-ru,{DIRECT_PHYSICAL_PROXY_NAME}", rules)
        self.assertIn(f"PROCESS-NAME,AmneziaVPN.exe,{DIRECT_PHYSICAL_PROXY_NAME}", rules)
        self.assertEqual(rules[-1], "MATCH,TUNNEL-1")

    def test_mode_3_all_direct_ru(self) -> None:
        """Mode 3: All internet traffic goes directly through Ethernet 3 bypassing AmneziaVPN."""
        cfg = AppConfig(routing_mode=RoutingMode.ALL_DIRECT, intercept_external_vpn=True)
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
        )
        parsed = yaml.safe_load(res.yaml_text)
        self.assertEqual(parsed["rules"][-1], f"MATCH,{DIRECT_PHYSICAL_PROXY_NAME}")

    def test_route_tester_all_three_modes(self) -> None:
        # Mode 1: split
        cfg1 = AppConfig(
            routing_mode=RoutingMode.SPLIT_RU_VPN,
            rules=[RoutingRule(RuleType.DOMAIN_SUFFIX, "custom-direct.com", StreamType.DIRECT)],
        )
        self.assertEqual(
            test_route("online.sberbank.ru", cfg1, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.DIRECT,
        )
        self.assertEqual(
            test_route("chatgpt.com", cfg1, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )
        self.assertEqual(
            test_route("claude.ai", cfg1, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )
        self.assertEqual(
            test_route("youtube.com", cfg1, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )
        self.assertEqual(
            test_route("custom-direct.com", cfg1, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.DIRECT,
        )

        # Mode 2: all VPN (even sberbank.ru -> VPN, but AmneziaVPN.exe still Anti-Loop DIRECT)
        cfg2 = AppConfig(routing_mode=RoutingMode.ALL_VPN)
        self.assertEqual(
            test_route("online.sberbank.ru", cfg2, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )
        self.assertEqual(
            test_route("AmneziaVPN.exe", cfg2, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.DIRECT,
        )

        # Mode 3: all direct (even youtube.com -> DIRECT)
        cfg3 = AppConfig(routing_mode=RoutingMode.ALL_DIRECT)
        self.assertEqual(
            test_route("youtube.com", cfg3, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.DIRECT,
        )

    def test_custom_settings_and_yaml_mtu(self) -> None:
        """Custom MTU, Fake-IP, DoH/AI toggles, and GeoIP/GeoSite URLs persist and reflect in YAML."""
        cfg = AppConfig(
            routing_mode=RoutingMode.SPLIT_RU_VPN,
            tun_mtu=1380,
            tun_stack="gvisor",
            fake_ip_range="198.20.0.1/16",
            all_dns_via_amnezia=False,
            block_browser_doh=False,
            force_google_ai_via_vpn=False,
            ai_killswitch_when_offline=False,
            sniffer_override_destination=False,
            use_split_slash1_routes=False,
            tcp_concurrent=True,
            geoip_url="https://example.com/custom-geoip.dat",
            geosite_url="https://example.com/custom-geosite.dat",
        )
        restored = AppConfig.from_dict(cfg.to_dict())
        self.assertEqual(restored.tun_mtu, 1380)
        self.assertEqual(restored.tun_stack, "gvisor")
        self.assertEqual(restored.fake_ip_range, "198.20.0.1/16")
        self.assertFalse(restored.all_dns_via_amnezia)
        self.assertFalse(restored.block_browser_doh)
        self.assertFalse(restored.force_google_ai_via_vpn)
        self.assertFalse(restored.ai_killswitch_when_offline)
        self.assertFalse(restored.sniffer_override_destination)
        self.assertFalse(restored.use_split_slash1_routes)
        self.assertTrue(restored.tcp_concurrent)
        self.assertEqual(restored.geoip_url, "https://example.com/custom-geoip.dat")
        self.assertEqual(restored.geosite_url, "https://example.com/custom-geosite.dat")

        res = generate_mihomo_config(
            app_config=restored,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        self.assertEqual(parsed["tun"]["mtu"], 1380)
        self.assertEqual(parsed["tun"]["stack"], "gvisor")
        self.assertNotIn("route-address", parsed["tun"])
        self.assertEqual(parsed["dns"]["fake-ip-range"], "198.20.0.1/16")
        self.assertTrue(parsed["tcp-concurrent"])
        self.assertFalse(parsed["sniffer"]["sniff"]["TLS"]["override-destination"])
        self.assertNotIn("DOMAIN,dns.google,REJECT", parsed["rules"])
        self.assertNotIn("DOMAIN-SUFFIX,chatgpt.com,TUNNEL-1", parsed["rules"])

    def test_mtu_default_1500_and_state_store_persistence(self) -> None:
        """Default MTU is 1500; user-modified MTU persists across restarts (even 1280); legacy unedited 1280 migrates."""
        import json
        import tempfile
        from pathlib import Path

        from core.state_store import StateStore

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "catawg_state.json"
            store = StateStore(path=state_path)

            # Fresh config defaults to MTU = 1500
            fresh = store.load()
            self.assertEqual(fresh.tun_mtu, 1500)
            self.assertFalse(fresh.tun_mtu_user_set)

            # User changes MTU to 1360 -> persists across restart
            fresh.tun_mtu = 1360
            fresh.tun_mtu_user_set = True
            store.save(fresh)
            reloaded = StateStore(path=state_path).load()
            self.assertEqual(reloaded.tun_mtu, 1360)
            self.assertTrue(reloaded.tun_mtu_user_set)

            # User explicitly picks 1280 -> persists as 1280 across restart
            reloaded.tun_mtu = 1280
            reloaded.tun_mtu_user_set = True
            store.save(reloaded)
            reloaded_1280 = StateStore(path=state_path).load()
            self.assertEqual(reloaded_1280.tun_mtu, 1280)
            self.assertTrue(reloaded_1280.tun_mtu_user_set)

            # Legacy JSON with old hardcoded default 1280 and no tun_mtu_user_set migrates to 1500
            legacy_raw = {"routing_mode": "SPLIT_RU_VPN", "tun_mtu": 1280}
            state_path.write_text(json.dumps(legacy_raw), encoding="utf-8")
            migrated = StateStore(path=state_path).load()
            self.assertEqual(migrated.tun_mtu, 1500)

    def test_amnezia_vless_mode_dns_and_antiloop(self) -> None:
        """AmneziaVPN VLESS uses strictly Amnezia adapter DNS on port 53 (UDP+TCP) inside TUNNEL-1 & Amnezia path bypass."""
        cfg = AppConfig(routing_mode=RoutingMode.SPLIT_RU_VPN, intercept_external_vpn=True)
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="tun2",
            external_vpn_host_cidrs=["185.10.20.30/32"],
            external_vpn_dns=["1.1.1.1", "1.0.0.1"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        self.assertEqual(
            parsed["dns"]["nameserver"],
            [
                "udp://1.1.1.1:53#TUNNEL-1",
                "tcp://1.1.1.1:53#TUNNEL-1",
            ],
        )
        self.assertNotIn("any:53", parsed["tun"]["dns-hijack"])
        self.assertNotIn("1.1.1.1:53", parsed["tun"]["dns-hijack"])
        self.assertIn("198.19.0.2:53", parsed["tun"]["dns-hijack"])
        self.assertIn(f"PROCESS-PATH-REGEX,(?i).*amneziavpn.*,{DIRECT_PHYSICAL_PROXY_NAME}", parsed["rules"])
        self.assertIn(f"PROCESS-NAME,xray.exe,{DIRECT_PHYSICAL_PROXY_NAME}", parsed["rules"])
        self.assertIn(f"IP-CIDR,185.10.20.30/32,{DIRECT_PHYSICAL_PROXY_NAME},no-resolve", parsed["rules"])

    def test_v101_unified_route_tester_reject_and_antiloop(self) -> None:
        """Route tester mirrors real Mihomo rules: DoH REJECT, offline AI KillSwitch REJECT, and /32 VPN endpoint bypass."""
        cfg = AppConfig(
            routing_mode=RoutingMode.SPLIT_RU_VPN,
            intercept_external_vpn=True,
            rules=[RoutingRule(RuleType.DOMAIN_SUFFIX, "youtube.com", StreamType.DIRECT)],
        )
        # 1. Browser DoH endpoint must report REJECT
        doh_res = test_route("dns.google", cfg, "Ethernet 3", True, "AmneziaVPN")
        self.assertTrue(doh_res.is_rejected)
        self.assertEqual(doh_res.matched_rule, "DOMAIN,dns.google,REJECT")

        # 2. Google/AI priority sits ABOVE custom user rules in Mode 1 (matches real Mihomo generator!)
        yt_res = test_route("youtube.com", cfg, "Ethernet 3", True, "AmneziaVPN")
        self.assertFalse(yt_res.is_rejected)
        self.assertEqual(yt_res.target_stream, StreamType.TUNNEL_1)

        # 3. When AmneziaVPN is offline, AI KillSwitch reports REJECT (not fallback DIRECT!)
        ai_offline = test_route("chatgpt.com", cfg, "Ethernet 3", True, "")
        self.assertTrue(ai_offline.is_rejected)
        self.assertIn("REJECT", ai_offline.matched_rule)

        # 4. External VPN server /32 endpoint reports Anti-Loop DIRECT
        ep_res = test_route(
            "185.10.20.30",
            cfg,
            "Ethernet 3",
            True,
            "AmneziaVPN",
            external_vpn_host_cidrs=["185.10.20.30/32"],
        )
        self.assertFalse(ep_res.is_rejected)
        self.assertEqual(ep_res.target_stream, StreamType.DIRECT)

    def test_v101_adapter_classification_and_injection_guards(self) -> None:
        """Word-boundary virtual detection, Tailscale/bridge exclusion, CIDR & iface sanitization, and rule validation."""
        from network.interface_detector import (
            _is_external_vpn_name,
            _is_virtual_name,
        )
        from network.route_guard import _sanitize_iface, _sanitize_ipv4_cidrs

        # "Fortuna" / "NetTuning" must NOT match short 'tun' keyword
        self.assertFalse(_is_virtual_name("Fortuna Ethernet", "Realtek PCIe GbE NetTuning"))
        # macOS utun / bridge / awdl are virtual
        self.assertTrue(_is_virtual_name("utun3", ""))
        self.assertTrue(_is_virtual_name("awdl0", ""))
        # Radmin VPN / Tailscale / WSL must NOT be hijacked as AmneziaVPN internet tunnel
        self.assertFalse(_is_external_vpn_name("Radmin VPN", "Famatech Radmin VPN Ethernet Adapter"))
        self.assertFalse(_is_external_vpn_name("Tailscale", "Tailscale Tunnel"))
        self.assertFalse(_is_external_vpn_name("vEthernet (WSL)", "Hyper-V Virtual Ethernet Adapter"))
        # Legitimate AmneziaVPN / utun adapters MUST match (and own utun19 must NOT match)
        self.assertTrue(_is_external_vpn_name("utun4", "External VPN (AmneziaVPN / WireGuard)"))
        self.assertFalse(_is_external_vpn_name("utun19", "", own_tun_name="utun19"))
        self.assertTrue(_is_external_vpn_name("AmneziaVPN", "AmneziaWG Tunnel"))
        self.assertTrue(_is_external_vpn_name("tun2", "Userspace Tunnel"))

        # Interface sanitization blocks shell injection
        self.assertEqual(_sanitize_iface("en0"), "en0")
        self.assertEqual(_sanitize_iface("utun4"), "utun4")
        self.assertEqual(_sanitize_iface("en0; rm -rf /"), "")

        # Untrusted/injected strings in backup JSON are stripped by _sanitize_ipv4_cidrs
        cleaned_cidrs = _sanitize_ipv4_cidrs(
            [
                "100.64.0.1/32",
                "1.2.3.4/32'); Start-Process calc.exe; #/32",
                "$(whoami)",
                "100.64.0.0/10",
            ]
        )
        self.assertEqual(cleaned_cidrs, ["100.64.0.1/32", "100.64.0.0/10"])

        # Corrupted or comma-injected rules in catawg_state.json are safely rejected without crashing AppConfig.from_dict
        dirty_state = {
            "routing_mode": "SPLIT_RU_VPN",
            "rules": [
                {"rule_type": "DOMAIN", "value": "evil.com,DIRECT,no-resolve", "target": "DIRECT"},
                {"rule_type": "DOMAIN-SUFFIX", "value": "valid-example.org", "target": "DIRECT"},
            ],
        }
        loaded_cfg = AppConfig.from_dict(dirty_state)
        self.assertEqual(len(loaded_cfg.rules), 1)
        self.assertEqual(loaded_cfg.rules[0].value, "valid-example.org")

    def test_macos_native_env_and_binary(self) -> None:
        """Verify macOS arm64 mihomo binary, utun19 device name, and macOS app process routing."""
        from core.engine import GatewayEngine

        self.assertEqual(TUN_DEVICE_NAME, "utun19")
        engine = GatewayEngine()
        ver, bin_path = engine.get_local_mihomo_version()
        self.assertIsNotNone(bin_path)
        self.assertTrue(ver.startswith("v"), f"Expected semver tag, got: {ver}")

        cfg = AppConfig(routing_mode=RoutingMode.SPLIT_RU_VPN, intercept_external_vpn=True)
        self.assertEqual(
            test_route("qbittorrent", cfg, "en0", True, "utun4").target_stream,
            StreamType.DIRECT,
        )
        self.assertEqual(
            test_route("AmneziaVPN", cfg, "en0", True, "utun4").target_stream,
            StreamType.DIRECT,
        )
        self.assertEqual(
            test_route("Claude", cfg, "en0", True, "utun4").target_stream,
            StreamType.TUNNEL_1,
        )

    def test_v101_steam_lan_router_bypass_and_torrent_toggles(self) -> None:
        """Steam (entire LAN via Valve AS32590 CIDRs/domains/ports) and Torrents toggle cleanly between DIRECT and VPN."""
        # 1. Both checked (default): Steam & Torrents -> DIRECT-PHYSICAL
        cfg_direct = AppConfig(
            routing_mode=RoutingMode.SPLIT_RU_VPN,
            intercept_external_vpn=True,
            bypass_steam=True,
            bypass_torrents=True,
        )
        res_direct = generate_mihomo_config(
            app_config=cfg_direct,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed_d = yaml.safe_load(res_direct.yaml_text)
        self.assertTrue(parsed_d["allow-lan"])
        self.assertIn(f"IP-CIDR,155.133.224.0/19,{DIRECT_PHYSICAL_PROXY_NAME},no-resolve", parsed_d["rules"])
        self.assertIn(f"DST-PORT,27000-27100,{DIRECT_PHYSICAL_PROXY_NAME}", parsed_d["rules"])
        self.assertIn(f"DOMAIN-SUFFIX,steamcontent.com,{DIRECT_PHYSICAL_PROXY_NAME}", parsed_d["rules"])
        self.assertIn(f"GEOSITE,steam,{DIRECT_PHYSICAL_PROXY_NAME}", parsed_d["rules"])
        self.assertIn(f"PROCESS-NAME,qbittorrent.exe,{DIRECT_PHYSICAL_PROXY_NAME}", parsed_d["rules"])
        self.assertIn(f"DST-PORT,6881-6889,{DIRECT_PHYSICAL_PROXY_NAME}", parsed_d["rules"])

        # Route tester confirms LAN Steam (raw Valve IP, CDN domain, game port) & Torrents go DIRECT
        self.assertEqual(test_route("155.133.248.34", cfg_direct, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.DIRECT)
        self.assertEqual(test_route("cache1.steamcontent.com", cfg_direct, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.DIRECT)
        self.assertEqual(test_route("203.0.113.10:27015", cfg_direct, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.DIRECT)
        self.assertEqual(test_route("qbittorrent.exe", cfg_direct, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.DIRECT)

        # 2. Both unchecked: Steam & Torrents go strictly through TUNNEL-1 (VPN)
        cfg_vpn = AppConfig.from_dict({**cfg_direct.to_dict(), "bypass_steam": False, "bypass_torrents": False})
        self.assertFalse(cfg_vpn.bypass_steam)
        self.assertFalse(cfg_vpn.bypass_torrents)
        res_vpn = generate_mihomo_config(
            app_config=cfg_vpn,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed_v = yaml.safe_load(res_vpn.yaml_text)
        self.assertIn("IP-CIDR,155.133.224.0/19,TUNNEL-1,no-resolve", parsed_v["rules"])
        self.assertIn("DST-PORT,27000-27100,TUNNEL-1", parsed_v["rules"])
        self.assertIn("DOMAIN-SUFFIX,steamcontent.com,TUNNEL-1", parsed_v["rules"])
        self.assertIn("GEOSITE,steam,TUNNEL-1", parsed_v["rules"])
        self.assertIn("PROCESS-NAME,qbittorrent.exe,TUNNEL-1", parsed_v["rules"])
        self.assertIn("DST-PORT,6881-6889,TUNNEL-1", parsed_v["rules"])

        # Route tester confirms Steam & Torrents now go via TUNNEL-1 (VPN)
        self.assertEqual(test_route("155.133.248.34", cfg_vpn, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.TUNNEL_1)
        self.assertEqual(test_route("cache1.steamcontent.com", cfg_vpn, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.TUNNEL_1)
        self.assertEqual(test_route("203.0.113.10:27015", cfg_vpn, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.TUNNEL_1)
        self.assertEqual(test_route("qbittorrent.exe", cfg_vpn, "Ethernet 3", True, "AmneziaVPN").target_stream, StreamType.TUNNEL_1)

    def test_routing_rule_str_enum_coercion_and_core_check_ts(self) -> None:
        """RoutingRule coerces raw str from QVariant into Enum so generator never hits `'str' has no attribute 'value'`."""
        rule = RoutingRule(rule_type="DOMAIN-SUFFIX", value="ggsel.net", target="DIRECT")  # type: ignore[arg-type]
        self.assertIsInstance(rule.rule_type, RuleType)
        self.assertIsInstance(rule.target, StreamType)
        cfg = AppConfig(
            routing_mode=RoutingMode.SPLIT_RU_VPN,
            rules=[rule],
            last_core_check_ts=1734000000.5,
        )
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        self.assertIn(f"DOMAIN-SUFFIX,ggsel.net,{DIRECT_PHYSICAL_PROXY_NAME}", parsed["rules"])
        restored = AppConfig.from_dict(cfg.to_dict())
        self.assertAlmostEqual(restored.last_core_check_ts, 1734000000.5)

    def test_mode_3_all_direct_with_vpn_exception(self) -> None:
        """Mode 3 (ALL_DIRECT) must still apply user custom VPN exceptions before MATCH,DIRECT-PHYSICAL."""
        cfg = AppConfig(
            routing_mode=RoutingMode.ALL_DIRECT,
            intercept_external_vpn=True,
            rules=[RoutingRule(rule_type=RuleType.DOMAIN_SUFFIX, value="chatgpt.com", target=StreamType.TUNNEL_1)],
        )
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        ns_policy = parsed["dns"]["nameserver-policy"]
        self.assertIn("+.chatgpt.com", ns_policy)
        self.assertIn("udp://100.64.0.1:53#TUNNEL-1", ns_policy["+.chatgpt.com"])
        rules = parsed["rules"]
        self.assertIn("IP-CIDR,100.64.0.1/32,TUNNEL-1,no-resolve", rules)
        idx_exc = rules.index("DOMAIN-SUFFIX,chatgpt.com,TUNNEL-1")
        idx_match = rules.index(f"MATCH,{DIRECT_PHYSICAL_PROXY_NAME}")
        self.assertLess(idx_exc, idx_match)
        self.assertEqual(
            test_route("chatgpt.com", cfg, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )
        self.assertEqual(
            test_route("vk.com", cfg, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.DIRECT,
        )

    def test_routing_lists_bulk_parsing_counts_and_mode3_dns(self) -> None:
        """RoutingList parses bulk domains + IPs, counts them, caps at 10, and routes DNS via AmneziaVPN."""
        from config_builder.models import MAX_ROUTING_LISTS, RoutingList, parse_routing_list_entries

        entries, d_cnt, ip_cnt, invalid = parse_routing_list_entries(
            [
                "youtube.com",
                "https://googlevideo.com/videoplayback",
                "# comment",
                "142.250.0.0/15",
                "8.8.4.4",
                "invalid entry with spaces",
            ]
        )
        self.assertEqual(d_cnt, 2)
        self.assertEqual(ip_cnt, 2)
        self.assertEqual(invalid, ["invalid entry with spaces"])
        self.assertEqual(entries, ["youtube.com", "googlevideo.com", "142.250.0.0/15", "8.8.4.4/32"])

        rlist = RoutingList(name="YouTube", entries=entries, target=StreamType.TUNNEL_1)
        cfg = AppConfig(
            routing_mode=RoutingMode.ALL_DIRECT,
            intercept_external_vpn=True,
            routing_lists=[rlist],
        )
        res = generate_mihomo_config(
            app_config=cfg,
            physical_interface="Ethernet 3",
            api_secret="sec",
            has_geodata=True,
            external_vpn_interface="AmneziaVPN",
            external_vpn_dns=["100.64.0.1"],
        )
        parsed = yaml.safe_load(res.yaml_text)
        self.assertIn("+.youtube.com", parsed["dns"]["nameserver-policy"])
        self.assertIn("DOMAIN-SUFFIX,youtube.com,TUNNEL-1", parsed["rules"])
        self.assertIn("IP-CIDR,142.250.0.0/15,TUNNEL-1,no-resolve", parsed["rules"])
        self.assertEqual(
            test_route("m.youtube.com", cfg, "Ethernet 3", True, "AmneziaVPN").target_stream,
            StreamType.TUNNEL_1,
        )

        # Cap at MAX_ROUTING_LISTS (10) on load
        many = [RoutingList(name=f"L{i}", entries=["example.com"]).to_dict() for i in range(15)]
        loaded = AppConfig.from_dict({"routing_lists": many})
        self.assertEqual(len(loaded.routing_lists), MAX_ROUTING_LISTS)


if __name__ == "__main__":
    unittest.main()
