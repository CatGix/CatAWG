# CatAWG — Локальный сетевой шлюз-диспетчер для Windows 11

Десктопное приложение на **Python (PySide6)** и едином ядре **Mihomo**, объединяющее несколько VPN-подключений (**AmneziaWG / WireGuard / VLESS / VMess / Trojan / Shadowsocks / Clash Verge**) под управлением **одного виртуального TUN-адаптера (`CatAWG`)**.

---

## Возможности

- **Один TUN вместо конфликтующих клиентов:** единое ядро `mihomo.exe` + `wintun.dll` без дублирующихся маршрутов.
- **Трёхполосная маршрутизация:**
  - `DIRECT` — российский трафик (`.ru`, `.рф`, `geosite:category-ru`, банки, Госуслуги, Steam, BitTorrent, LAN) напрямую через физический адаптер.
  - `TUNNEL-1` — основной зарубежный VPN-поток (например, AmneziaWG / VLESS) — маршрут по умолчанию `MATCH`.
  - `TUNNEL-2` — выделенный VPN-поток (например, узел из Clash Verge) для выбранных доменов, IP-подсетей и `.exe`-программ.
- **Защита от сетевых петель (Loop Prevention):**
  - Автоопределение физического адаптера Windows (Ethernet / Wi-Fi) и жёсткая привязка исходящих сокетов (`interface-name`).
  - Автоматический парсинг IP/доменов всех VPN-серверов в приоритетный `DIRECT` и `tun.route-exclude-address`.
  - `Win32 Job Object` (`KILL_ON_JOB_CLOSE`) + `Graceful Shutdown` — гарантированная очистка `CatAWG` и таблицы маршрутизации Windows.
- **Чистый DNS без утечек:** режим `fake-ip`, `dns-hijack`, `respect-rules: true`, для зарубежных туннелей строго **Google DNS (`https://dns.google/dns-query`)** и **Cloudflare DNS (`https://cloudflare-dns.com/dns-query`)**.

---

## Подготовка бинарников ядра

Перед запуском скачайте и поместите файлы (Windows x64):

1. В `assets/bin/`:
   - **`mihomo.exe`** — последний релиз `mihomo-windows-amd64` (v1.19+, с поддержкой `amnezia-wg-option`): https://github.com/MetaCubeX/mihomo/releases
   - **`wintun.dll`** — драйвер `bin/amd64/wintun.dll`: https://www.wintun.net/
2. В `assets/geodata/` *(рекомендуется для `GEOSITE,category-ru` и `GEOIP,RU`)*:
   - **`geoip.dat`** и **`geosite.dat`**: https://github.com/MetaCubeX/meta-rules-dat/releases

---

## Запуск из исходного кода (Windows 11)

Откройте PowerShell **от имени Администратора** (требуется для создания `CatAWG`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Запуск юнит-тестов парсеров, генератора конфига и тестера маршрутов:

```powershell
python -m unittest discover -s tests -v
```

---

## Сборка в автономный `.exe` с UAC-манифестом

### Вариант 1: PyInstaller (рекомендуется)

```powershell
.\build\build_exe.ps1
```

Результат: `dist\CatAWG.exe` — автономный `.exe` со встроенным манифестом `build\app.manifest` (`requireAdministrator`, `PerMonitorV2` DPI) и автоматически упакованными `mihomo.exe`, `wintun.dll`, `geoip.dat`, `geosite.dat` (если они лежат в `assets/`).

### Вариант 2: Nuitka (компиляция в нативный C-код)

```powershell
.\build\build_exe.ps1 -Engine nuitka
```
