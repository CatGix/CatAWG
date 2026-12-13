# CatAWG — Локальный сетевой шлюз-диспетчер для macOS (Apple Silicon)

Десктопное приложение на **Python (PySide6)** и едином ядре **Mihomo (darwin arm64)**, объединяющее несколько VPN-подключений (**AmneziaVPN / AmneziaWG / WireGuard / VLESS / VMess / Trojan / Shadowsocks / Clash Verge**) под управлением **одного виртуального TUN-интерфейса (`utun19`)**.

Полный функциональный и визуальный порт версии CatAWG v1.01 с Windows 11 на **macOS Apple Silicon (M1/M2/M3/M4)**.

---

## Возможности

- **Один `utun` вместо конфликтующих клиентов:** единое ядро `mihomo` (arm64) без дублирующихся маршрутов.
- **Трёхполосная маршрутизация:**
  - `DIRECT` — российский трафик (`.ru`, `.рф`, `geosite:category-ru`, банки, Госуслуги, Steam, BitTorrent, LAN) напрямую через физический адаптер (`en0` / Wi-Fi / Ethernet).
  - `TUNNEL-1` — основной зарубежный VPN-поток (перехват AmneziaVPN `utun` или встроенный профиль) — маршрут по умолчанию `MATCH`.
  - `TUNNEL-2` — выделенный VPN-поток для выбранных доменов, IP-подсетей и приложений (`.app`).
- **Защита от сетевых петель (Loop Prevention) и аварийный откат:**
  - Автоопределение физического интерфейса macOS (`en0` / `networksetup`) и жёсткая привязка исходящих сокетов (`interface-name`).
  - Автоматический парсинг `/32` маршрутов и сокетов VPN-серверов в приоритетный `DIRECT`.
  - Привилегированный супервизор macOS (один запрос Touch ID / пароля при старте) — при закрытии или аварийном завершении GUI гарантированно останавливает `mihomo` и восстанавливает маршруты и системный DNS macOS.
- **Чистый DNS без утечек:** режим `fake-ip` (`198.19.0.1/16`), `dns-hijack`, DNS-щит macOS (`networksetup -setdnsservers` с автоматическим откатом).

---

## Запуск из исходного кода (macOS Apple Silicon)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Запуск юнит-тестов:

```bash
python -m unittest discover -s tests -v
```

---

## Сборка `.pkg`-установщика для Apple Silicon

```bash
chmod +x build/build_pkg.sh
./build/build_pkg.sh
```

Результат: `dist/CatAWG-1.01-macOS-arm64.pkg` — нативный установщик macOS (только `arm64`), устанавливающий `CatAWG.app` в `/Applications/CatAWG.app`.
