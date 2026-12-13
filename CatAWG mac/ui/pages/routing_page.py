"""Routing Mode page: 3-mode selector + read-only YAML viewer tab."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config_builder.models import AppConfig, RoutingMode, RoutingRule, RuleType, StreamType
from ui.theme import ThemePalette
from ui.widgets.flow_layout import FlowLayout
from utils.formatting import normalize_cidr, normalize_process_name, sanitize_domain


class ModeOptionCard(QFrame):
    """Clickable Windows 11 card representing one of the 3 routing modes."""

    clicked = Signal(object)  # RoutingMode

    def __init__(
        self,
        mode: RoutingMode,
        number_badge: str,
        title: str,
        description: str,
        palette: ThemePalette,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self._palette = palette
        self._selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 16, 18, 16)
        row.setSpacing(14)

        self._radio = QLabel("○")
        self._radio.setFixedWidth(24)
        self._radio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self._radio)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self._badge = QLabel(number_badge)
        top_row.addWidget(self._badge)

        self._title = QLabel(title)
        self._title.setStyleSheet("font-size: 16px; font-weight: 700;")
        self._title.setWordWrap(True)
        self._title.setMinimumWidth(0)
        top_row.addWidget(self._title, 1)

        self._desc = QLabel(description)
        self._desc.setObjectName("MutedLabel")
        self._desc.setWordWrap(True)
        self._desc.setMinimumWidth(0)

        text_col.addLayout(top_row)
        text_col.addWidget(self._desc)
        row.addLayout(text_col, 1)

        self.apply_theme(palette)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self.mode)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._refresh_style()

    def set_texts(self, badge: str, title: str, description: str) -> None:
        self._badge.setText(badge)
        self._title.setText(title)
        self._desc.setText(description)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._refresh_style()

    def _refresh_style(self) -> None:
        p = self._palette
        accent_map = {
            RoutingMode.SPLIT_RU_VPN: (p.accent, p.tunnel1_bg),
            RoutingMode.ALL_VPN: (p.tunnel2_color, p.tunnel2_bg),
            RoutingMode.ALL_DIRECT: (p.direct_color, p.direct_bg),
        }
        fg, bg = accent_map[self.mode]

        if self._selected:
            self.setStyleSheet(
                f"ModeOptionCard {{ background-color: {bg}; border: 2px solid {fg}; border-radius: 12px; }}"
            )
            self._radio.setText("●")
            self._radio.setStyleSheet(f"font-size: 18px; color: {fg}; background: transparent; border: none;")
            self._badge.setStyleSheet(
                f"background-color: {fg}; color: {p.accent_text}; padding: 2px 8px; "
                "border-radius: 6px; font-size: 11px; font-weight: 800; border: none;"
            )
        else:
            self.setStyleSheet(
                f"ModeOptionCard {{ background-color: {p.bg_card}; border: 1px solid {p.border}; border-radius: 12px; }}"
                f"ModeOptionCard:hover {{ border-color: {p.border_strong}; }}"
            )
            self._radio.setText("○")
            self._radio.setStyleSheet(f"font-size: 18px; color: {p.text_muted}; background: transparent; border: none;")
            self._badge.setStyleSheet(
                f"background-color: {p.bg_card_alt}; color: {p.text_secondary}; padding: 2px 8px; "
                "border-radius: 6px; font-size: 11px; font-weight: 700; border: none;"
            )


class RoutingPage(QWidget):
    """3-mode routing selector with a dedicated read-only YAML settings tab."""

    mode_changed = Signal(object)  # RoutingMode
    bypass_steam_changed = Signal(bool)
    bypass_torrents_changed = Signal(bool)
    config_changed = Signal()
    yaml_tab_opened = Signal()

    def __init__(self, config: AppConfig, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.setMinimumWidth(0)
        self._config = config
        self._palette = palette
        self._mode_cards: dict[RoutingMode, ModeOptionCard] = {}
        self._active_tab = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)

        # Header with inline tab switcher: [ Режимы и правила | YAML-настройки ]
        header_row = QHBoxLayout()
        header_col = QVBoxLayout()
        header_col.setSpacing(2)
        self._title_lbl = QLabel("Маршрутизация трафика")
        self._title_lbl.setObjectName("PageTitle")
        self._title_lbl.setWordWrap(True)
        self._subtitle_lbl = QLabel("Выберите один из трёх режимов — переключение применяется мгновенно без разрыва соединения.")
        self._subtitle_lbl.setObjectName("MutedLabel")
        self._subtitle_lbl.setWordWrap(True)
        self._subtitle_lbl.setMinimumWidth(0)
        header_col.addWidget(self._title_lbl)
        header_col.addWidget(self._subtitle_lbl)
        header_row.addLayout(header_col, 1)

        tab_box = QFrame()
        tab_box.setObjectName("CardAlt")
        tab_layout = QHBoxLayout(tab_box)
        tab_layout.setContentsMargins(4, 4, 4, 4)
        tab_layout.setSpacing(4)

        self._tab_modes_btn = QPushButton("Режимы")
        self._tab_modes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tab_modes_btn.setFixedHeight(32)
        self._tab_modes_btn.clicked.connect(lambda: self._switch_subtab(0))

        self._tab_yaml_btn = QPushButton("📄 YAML-настройки")
        self._tab_yaml_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tab_yaml_btn.setFixedHeight(32)
        self._tab_yaml_btn.clicked.connect(lambda: self._switch_subtab(1))

        tab_layout.addWidget(self._tab_modes_btn)
        tab_layout.addWidget(self._tab_yaml_btn)
        tab_box.hide()
        header_row.addWidget(tab_box)
        root.addLayout(header_row)

        # Sub-pages stack
        self._sub_stack = QStackedWidget()
        root.addWidget(self._sub_stack, 1)

        # ---- Tab 0: 3 Modes + optional exceptions ----
        modes_page = QWidget()
        m_layout = QVBoxLayout(modes_page)
        m_layout.setContentsMargins(0, 0, 0, 0)
        m_layout.setSpacing(14)

        modes_spec = [
            (
                RoutingMode.SPLIT_RU_VPN,
                "РЕЖИМ 1",
                "Разделение: RU-трафик напрямую + Google/ИИ/зарубежный через AmneziaVPN",
                "100% DNS-запросов, весь Google (вкл. Gemini, YouTube, google.ru) и все ИИ (ChatGPT, Claude, Cursor) "
                "идут строго через AmneziaVPN. Российские сайты, банки, Госуслуги, Steam и торренты — напрямую через ваш адаптер.",
            ),
            (
                RoutingMode.ALL_VPN,
                "РЕЖИМ 2",
                "Всё через AmneziaVPN",
                "Весь интернет-трафик целиком направляется через туннель AmneziaVPN "
                "(локальная сеть LAN и сам клиент Amnezia защищены от петли).",
            ),
            (
                RoutingMode.ALL_DIRECT,
                "РЕЖИМ 3",
                "Всё через RU-трафик (напрямую)",
                "Весь трафик идёт напрямую через ваш физический сетевой адаптер в обход AmneziaVPN, "
                "даже если клиент AmneziaVPN остаётся запущенным.",
            ),
        ]

        for mode, badge, m_title, m_desc in modes_spec:
            card = ModeOptionCard(mode, badge, m_title, m_desc, palette)
            card.clicked.connect(self._on_mode_card_clicked)
            self._mode_cards[mode] = card
            m_layout.addWidget(card)

        bypass_card = QFrame()
        bypass_card.setObjectName("Card")
        bypass_row = FlowLayout(bypass_card, margin=12, h_spacing=18, v_spacing=8)

        self._bypass_lbl = QLabel("Мимо VPN (Режим 1):")
        self._bypass_lbl.setStyleSheet("font-weight: 700;")
        bypass_row.addWidget(self._bypass_lbl)

        self._steam_chk = QCheckBox("Steam мимо VPN (вся локальная сеть)")
        self._steam_chk.setChecked(bool(config.bypass_steam))
        self._steam_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._steam_chk.toggled.connect(self._on_steam_toggled)
        bypass_row.addWidget(self._steam_chk)

        self._torrent_chk = QCheckBox("Торренты мимо VPN")
        self._torrent_chk.setChecked(bool(config.bypass_torrents))
        self._torrent_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._torrent_chk.toggled.connect(self._on_torrent_toggled)
        bypass_row.addWidget(self._torrent_chk)
        m_layout.addWidget(bypass_card)

        dns_card = QFrame()
        dns_card.setObjectName("Card")
        dns_row = FlowLayout(dns_card, margin=12, h_spacing=12, v_spacing=8)

        self._dns_lbl = QLabel("DNS для прямого (RU) трафика (Режим 3):")
        self._dns_lbl.setStyleSheet("font-weight: 600;")
        dns_row.addWidget(self._dns_lbl)

        self._dns_combo = QComboBox()
        self._dns_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._dns_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._dns_combo.addItem("DoH Cloudflare & Google (1.1.1.1 / 8.8.8.8 — защита от подмены)", "google_cloudflare")
        self._dns_combo.addItem("Системный DNS физического адаптера / роутера", "system_physical")
        for i in range(self._dns_combo.count()):
            if self._dns_combo.itemData(i) == config.direct_dns_mode:
                self._dns_combo.setCurrentIndex(i)
                break
        self._dns_combo.currentIndexChanged.connect(self._on_dns_changed)
        dns_row.addWidget(self._dns_combo)
        m_layout.addWidget(dns_card)

        exc_header = QHBoxLayout()
        self._exc_title = QLabel("Личные исключения для Режима 1 (опционально)")
        self._exc_title.setObjectName("SectionTitle")
        self._exc_title.setWordWrap(True)
        exc_header.addWidget(self._exc_title, 1)
        m_layout.addLayout(exc_header)

        add_card = QFrame()
        add_card.setObjectName("Card")
        add_row = FlowLayout(add_card, margin=12, h_spacing=8, v_spacing=8)

        self._type_combo = QComboBox()
        self._type_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for rt in (RuleType.DOMAIN_SUFFIX, RuleType.DOMAIN, RuleType.IP_CIDR, RuleType.PROCESS_NAME):
            self._type_combo.addItem(rt.label_ru, rt)
        self._type_combo.currentIndexChanged.connect(self._on_rule_type_changed)
        add_row.addWidget(self._type_combo)

        self._val_input = QLineEdit()
        self._val_input.setMinimumWidth(150)
        self._val_input.setPlaceholderText("Например: site.com или game.exe")
        self._val_input.returnPressed.connect(self._add_exception)
        add_row.addWidget(self._val_input)

        self._browse_btn = QPushButton("Выбрать .exe")
        self._browse_btn.clicked.connect(self._pick_exe)
        self._browse_btn.hide()
        add_row.addWidget(self._browse_btn)

        self._target_combo = QComboBox()
        self._target_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._target_combo.setMinimumContentsLength(10)
        self._target_combo.addItem("Напрямую (RU)", StreamType.DIRECT)
        self._target_combo.addItem("Через AmneziaVPN", StreamType.TUNNEL_1)
        add_row.addWidget(self._target_combo)

        self._add_btn = QPushButton("＋ Добавить")
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._add_exception)
        add_row.addWidget(self._add_btn)
        m_layout.addWidget(add_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 4, 0)
        self._list_layout.setSpacing(6)
        self._list_layout.addStretch()
        scroll.setWidget(self._list_container)
        m_layout.addWidget(scroll, 1)

        self._sub_stack.addWidget(modes_page)

        # ---- Tab 1: Read-Only YAML Viewer ----
        yaml_page = QFrame()
        yaml_page.setObjectName("Card")
        y_layout = QVBoxLayout(yaml_page)
        y_layout.setContentsMargins(18, 16, 18, 16)
        y_layout.setSpacing(10)

        y_bar = FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        y_info = QLabel("Текущая конфигурация Mihomo (только просмотр — редактирование отключено)")
        y_info.setObjectName("MutedLabel")
        y_info.setWordWrap(True)
        y_info.setMinimumWidth(0)
        y_bar.addWidget(y_info)

        refresh_yaml_btn = QPushButton("↻ Обновить")
        refresh_yaml_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_yaml_btn.clicked.connect(self.yaml_tab_opened.emit)
        y_bar.addWidget(refresh_yaml_btn)

        copy_yaml_btn = QPushButton("Копировать YAML")
        copy_yaml_btn.setObjectName("PrimaryButton")
        copy_yaml_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_yaml_btn.clicked.connect(self._copy_yaml)
        y_bar.addWidget(copy_yaml_btn)
        y_layout.addLayout(y_bar)

        self._yaml_viewer = QPlainTextEdit()
        self._yaml_viewer.setReadOnly(True)
        self._yaml_viewer.setUndoRedoEnabled(False)
        self._yaml_viewer.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        mono = QFont("Cascadia Mono", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._yaml_viewer.setFont(mono)
        y_layout.addWidget(self._yaml_viewer, 1)

        self._sub_stack.addWidget(yaml_page)

        self.set_routing_mode(config.routing_mode)
        self.refresh_exceptions()
        self._switch_subtab(0)
        self.retranslate_ui()

    def _switch_subtab(self, index: int) -> None:
        self._active_tab = index
        self._sub_stack.setCurrentIndex(index)
        self._refresh_tab_buttons()
        if index == 1:
            self.yaml_tab_opened.emit()

    def _refresh_tab_buttons(self) -> None:
        p = self._palette
        for idx, btn in ((0, self._tab_modes_btn), (1, self._tab_yaml_btn)):
            if idx == self._active_tab:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.bg_card}; color: {p.accent}; "
                    f"border: 1.5px solid {p.accent}; border-radius: 7px; padding: 0 14px; font-weight: 700; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: transparent; color: {p.text_secondary}; "
                    "border: 1px solid transparent; border-radius: 7px; padding: 0 14px; font-weight: 500; }}"
                    f"QPushButton:hover {{ color: {p.text_primary}; }}"
                )

    def set_yaml_content(self, yaml_text: str) -> None:
        self._yaml_viewer.setPlainText(yaml_text)

    def _copy_yaml(self) -> None:
        QApplication.clipboard().setText(self._yaml_viewer.toPlainText())

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        for card in self._mode_cards.values():
            card.apply_theme(palette)
        self._refresh_tab_buttons()
        self.refresh_exceptions()

    def set_routing_mode(self, mode: RoutingMode) -> None:
        for m, card in self._mode_cards.items():
            card.set_selected(m == mode)

    def set_bypass_flags(self, bypass_steam: bool, bypass_torrents: bool) -> None:
        self._steam_chk.blockSignals(True)
        self._steam_chk.setChecked(bool(bypass_steam))
        self._steam_chk.blockSignals(False)
        self._torrent_chk.blockSignals(True)
        self._torrent_chk.setChecked(bool(bypass_torrents))
        self._torrent_chk.blockSignals(False)

    def _on_steam_toggled(self, checked: bool) -> None:
        self._config.bypass_steam = bool(checked)
        self.bypass_steam_changed.emit(bool(checked))

    def _on_torrent_toggled(self, checked: bool) -> None:
        self._config.bypass_torrents = bool(checked)
        self.bypass_torrents_changed.emit(bool(checked))

    def _on_mode_card_clicked(self, mode: RoutingMode) -> None:
        if self._config.routing_mode == mode:
            return
        self._config.routing_mode = mode
        self.set_routing_mode(mode)
        self.mode_changed.emit(mode)

    def _on_dns_changed(self) -> None:
        val = self._dns_combo.currentData()
        if val:
            self._config.direct_dns_mode = str(val)
            self.config_changed.emit()

    def _on_rule_type_changed(self) -> None:
        rt: RuleType = self._type_combo.currentData()
        self._browse_btn.setVisible(rt == RuleType.PROCESS_NAME)

    def _pick_exe(self) -> None:
        if sys.platform == "darwin":
            path = QFileDialog.getExistingDirectory(
                self,
                "Выберите приложение (.app)",
                "/Applications",
                QFileDialog.Option.DontResolveSymlinks,
            )
            if not path:
                path, _ = QFileDialog.getOpenFileName(
                    self,
                    "Выберите приложение или бинарник",
                    "/Applications",
                    "Приложения macOS (*.app);;Все файлы (*)",
                )
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Выберите программу", "", "Программы Windows (*.exe)")
        if path:
            self._val_input.setText(normalize_process_name(path))

    def _add_exception(self) -> None:
        raw = self._val_input.text().strip()
        if not raw:
            return
        rt: RuleType = self._type_combo.currentData()
        target: StreamType = self._target_combo.currentData()

        try:
            if rt in (RuleType.DOMAIN_SUFFIX, RuleType.DOMAIN):
                val = sanitize_domain(raw)
            elif rt == RuleType.IP_CIDR:
                val = normalize_cidr(raw)
            else:
                val = normalize_process_name(raw)
        except ValueError as exc:
            QMessageBox.warning(self, "Некорректное правило", str(exc))
            return

        existing = next(
            (r for r in self._config.rules if r.rule_type == rt and r.value.lower() == val.lower()),
            None,
        )
        if existing:
            existing.target = target
            existing.enabled = True
        else:
            self._config.rules.insert(0, RoutingRule(rule_type=rt, value=val, target=target))

        self._val_input.clear()
        self.refresh_exceptions()
        self.config_changed.emit()

    def _toggle_rule_target(self, rule_id: str, new_target: StreamType) -> None:
        for r in self._config.rules:
            if r.id == rule_id:
                r.target = new_target
                break
        self.refresh_exceptions()
        self.config_changed.emit()

    def _delete_rule(self, rule_id: str) -> None:
        self._config.rules = [r for r in self._config.rules if r.id != rule_id]
        self.refresh_exceptions()
        self.config_changed.emit()

    def refresh_exceptions(self) -> None:
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        p = self._palette
        if not self._config.rules:
            from utils.i18n import get_language
            en = get_language() == "en"
            lbl = QLabel(
                "No custom exceptions — built-in rules for the selected mode are active."
                if en else
                "Личных исключений нет — работают встроенные правила выбранного режима."
            )
            lbl.setObjectName("MutedLabel")
            lbl.setWordWrap(True)
            lbl.setMinimumWidth(0)
            lbl.setContentsMargins(6, 8, 6, 8)
            self._list_layout.insertWidget(0, lbl)
            return

        from utils.i18n import get_language
        en = get_language() == "en"
        for idx, rule in enumerate(self._config.rules):
            row_frame = QFrame()
            row_frame.setObjectName("CardAlt")
            row = QHBoxLayout(row_frame)
            row.setContentsMargins(12, 7, 12, 7)
            row.setSpacing(10)

            val_lbl = QLabel(f"{rule.value}")
            val_lbl.setStyleSheet("font-weight: 600;")
            row.addWidget(val_lbl, 1)

            for st, txt, fg, bg in (
                (StreamType.DIRECT, "Direct (RU)" if en else "Напрямую (RU)", p.direct_color, p.direct_bg),
                (StreamType.TUNNEL_1, "Via VPN" if en else "Через VPN", p.tunnel1_color, p.tunnel1_bg),
            ):
                btn = QPushButton(txt)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFixedHeight(28)
                active = (rule.target == st) or (st == StreamType.TUNNEL_1 and rule.target == StreamType.TUNNEL_2)
                if active:
                    btn.setStyleSheet(
                        f"background-color: {bg}; color: {fg}; border: 1.5px solid {fg}; "
                        "border-radius: 7px; padding: 0 10px; font-weight: 700; font-size: 12px;"
                    )
                else:
                    btn.setStyleSheet(
                        f"background-color: transparent; color: {p.text_muted}; border: 1px solid {p.border}; "
                        "border-radius: 7px; padding: 0 10px; font-size: 12px;"
                    )
                btn.clicked.connect(lambda _c=False, rid=rule.id, s=st: self._toggle_rule_target(rid, s))
                row.addWidget(btn)

            del_btn = QPushButton("✕")
            del_btn.setFixedSize(28, 28)
            del_btn.clicked.connect(lambda _c=False, rid=rule.id: self._delete_rule(rid))
            row.addWidget(del_btn)

            self._list_layout.insertWidget(idx, row_frame)

    def retranslate_ui(self) -> None:
        from utils.i18n import get_language
        en = get_language() == "en"
        self._title_lbl.setText("Traffic Routing" if en else "Маршрутизация трафика")
        self._subtitle_lbl.setText(
            "Choose one of three modes — switching applies immediately without dropping connections."
            if en else
            "Выберите один из трёх режимов — переключение применяется мгновенно без разрыва соединения."
        )
        modes_i18n = {
            RoutingMode.SPLIT_RU_VPN: (
                "MODE 1" if en else "РЕЖИМ 1",
                "Split: RU traffic direct + Google/AI/foreign via AmneziaVPN"
                if en else
                "Разделение: RU-трафик напрямую + Google/ИИ/зарубежный через AmneziaVPN",
                "100% of DNS queries, all Google (incl. Gemini, YouTube) and AI services (ChatGPT, Claude, Cursor) "
                "go strictly via AmneziaVPN. Russian sites, banks, Steam, and torrents go directly via your adapter."
                if en else
                "100% DNS-запросов, весь Google (вкл. Gemini, YouTube, google.ru) и все ИИ (ChatGPT, Claude, Cursor) "
                "идут строго через AmneziaVPN. Российские сайты, банки, Госуслуги, Steam и торренты — напрямую через ваш адаптер.",
            ),
            RoutingMode.ALL_VPN: (
                "MODE 2" if en else "РЕЖИМ 2",
                "All via AmneziaVPN" if en else "Всё через AmneziaVPN",
                "All internet traffic is routed through the AmneziaVPN tunnel "
                "(local LAN and the Amnezia client itself are protected from loops)."
                if en else
                "Весь интернет-трафик целиком направляется через туннель AmneziaVPN "
                "(локальная сеть LAN и сам клиент Amnezia защищены от петли).",
            ),
            RoutingMode.ALL_DIRECT: (
                "MODE 3" if en else "РЕЖИМ 3",
                "All Direct (RU)" if en else "Всё через RU-трафик (напрямую)",
                "All traffic goes directly through your physical network adapter bypassing AmneziaVPN, "
                "even while AmneziaVPN remains running."
                if en else
                "Весь трафик идёт напрямую через ваш физический сетевой адаптер в обход AmneziaVPN, "
                "даже если клиент AmneziaVPN остаётся запущенным.",
            ),
        }
        for mode, (badge, m_title, m_desc) in modes_i18n.items():
            if mode in self._mode_cards:
                self._mode_cards[mode].set_texts(badge, m_title, m_desc)

        self._bypass_lbl.setText("Bypass VPN (Mode 1):" if en else "Мимо VPN (Режим 1):")
        self._steam_chk.setText(
            "Steam direct (entire LAN)" if en else "Steam мимо VPN (вся локальная сеть)"
        )
        self._torrent_chk.setText("Torrents direct" if en else "Торренты мимо VPN")
        self._dns_lbl.setText(
            "DNS for direct (RU) traffic (Mode 3):"
            if en else
            "DNS для прямого (RU) трафика (Режим 3):"
        )
        self._dns_combo.blockSignals(True)
        self._dns_combo.setItemText(
            0,
            "DoH Cloudflare & Google (1.1.1.1 / 8.8.8.8 — anti-spoofing)"
            if en else
            "DoH Cloudflare & Google (1.1.1.1 / 8.8.8.8 — защита от подмены)",
        )
        self._dns_combo.setItemText(
            1,
            "System DNS of physical adapter / router"
            if en else
            "Системный DNS физического адаптера / роутера",
        )
        self._dns_combo.blockSignals(False)
        self._dns_combo.updateGeometry()

        self._exc_title.setText(
            "Custom exceptions for Mode 1 (optional)"
            if en else
            "Личные исключения для Режима 1 (опционально)"
        )
        self._val_input.setPlaceholderText(
            "e.g.: site.com or Telegram" if en else "Например: site.com или Telegram"
        )
        self._browse_btn.setText("Browse .app" if en else "Выбрать .app")
        self._target_combo.setItemText(0, "Direct (RU)" if en else "Напрямую (RU)")
        self._target_combo.setItemText(1, "Via AmneziaVPN" if en else "Через AmneziaVPN")
        self._add_btn.setText("＋ Add" if en else "＋ Добавить")
        self.refresh_exceptions()
