"""Diagnostics & Live Logs page: unified route checker + batched, zero-jank filterable Mihomo logs."""

from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config_builder.models import AppConfig, StreamType
from network.route_tester import RouteTestResult, test_route
from ui.theme import ThemePalette
from ui.widgets.flow_layout import FlowLayout
from utils.i18n import get_language


class _RouteTestWorker(QThread):
    """Runs test_route (including optional DNS resolution) off the GUI thread."""

    result_ready = Signal(object)  # RouteTestResult
    error_occurred = Signal(str)

    def __init__(self, kwargs: dict[str, object], parent=None) -> None:
        super().__init__(parent)
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            res = test_route(**self._kwargs)  # type: ignore[arg-type]
            self.result_ready.emit(res)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class DiagnosticsPage(QWidget):
    """Provides interactive route inspection and live color-coded Mihomo core logs (batched at 140ms)."""

    preview_config_requested = Signal()
    log_recording_toggled = Signal(bool)  # True = recording active, False = paused

    def __init__(self, config: AppConfig, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.setMinimumWidth(0)
        self._config = config
        self._palette = palette
        self._physical_interface = ""
        self._external_vpn_interface = ""
        self._external_vpn_dns: list[str] = []
        self._external_vpn_host_cidrs: list[str] = []
        self._has_geodata = True
        self._gateway_running = False

        # O(1) bounded ring buffer + batched UI flush (eliminates GUI jank under 200+ logs/sec)
        self._log_buffer: deque[tuple[str, str, str]] = deque(maxlen=2000)
        self._pending_batch: list[tuple[str, str, str]] = []
        self._dirty_while_hidden = False
        self._active_level_filter = "ALL"
        self._last_route_result: Optional[RouteTestResult] = None
        self._route_worker: Optional[_RouteTestWorker] = None
        self._fmt_cache: dict[str, QTextCharFormat] = {}

        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(140)
        self._flush_timer.timeout.connect(self._flush_pending_logs)

        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(160)
        self._search_debounce.timeout.connect(self._rerender_logs)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        # Header
        header = FlowLayout(margin=0, h_spacing=12, v_spacing=8)
        h_box = QWidget()
        h_col = QVBoxLayout(h_box)
        h_col.setContentsMargins(0, 0, 0, 0)
        h_col.setSpacing(2)
        self._title_lbl = QLabel("Диагностика и логи ядра")
        self._title_lbl.setObjectName("PageTitle")
        self._title_lbl.setWordWrap(True)
        self._subtitle_lbl = QLabel("Проверка маршрута для любого домена/IP/приложения и живой поток событий Mihomo")
        self._subtitle_lbl.setObjectName("MutedLabel")
        self._subtitle_lbl.setWordWrap(True)
        self._subtitle_lbl.setMinimumWidth(0)
        h_col.addWidget(self._title_lbl)
        h_col.addWidget(self._subtitle_lbl)
        header.addWidget(h_box)

        self._preview_btn = QPushButton("📄 Просмотр runtime_config.yaml")
        self._preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preview_btn.clicked.connect(self.preview_config_requested.emit)
        header.addWidget(self._preview_btn)
        root.addLayout(header)

        # Route Tester Card
        tester_card = QFrame()
        tester_card.setObjectName("Card")
        t_layout = QVBoxLayout(tester_card)
        t_layout.setContentsMargins(18, 16, 18, 16)
        t_layout.setSpacing(12)

        self._t_title = QLabel("Проверка маршрута (куда пойдёт трафик)")
        self._t_title.setObjectName("SectionTitle")
        t_layout.addWidget(self._t_title)

        query_row = QHBoxLayout()
        query_row.setSpacing(10)
        self._query_input = QLineEdit()
        self._query_input.setPlaceholderText(
            "Введите домен, IP или программу (напр. sberbank.ru, chatgpt.com, youtube.com, discord.exe)"
        )
        self._query_input.returnPressed.connect(self._run_route_test)
        query_row.addWidget(self._query_input, 1)

        self._test_btn = QPushButton("🔎 Проверить маршрут")
        self._test_btn.setObjectName("PrimaryButton")
        self._test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._test_btn.clicked.connect(self._run_route_test)
        query_row.addWidget(self._test_btn)
        t_layout.addLayout(query_row)

        # Result container
        self._result_frame = QFrame()
        self._result_frame.setObjectName("CardAlt")
        res_layout = QVBoxLayout(self._result_frame)
        res_layout.setContentsMargins(14, 12, 14, 12)
        res_layout.setSpacing(6)

        top_verdict = QHBoxLayout()
        self._verdict_badge = QLabel("")
        top_verdict.addWidget(self._verdict_badge)
        self._verdict_node = QLabel("")
        self._verdict_node.setStyleSheet("font-weight: 700; font-size: 14px;")
        top_verdict.addWidget(self._verdict_node, 1)
        res_layout.addLayout(top_verdict)

        self._verdict_details = QLabel("")
        self._verdict_details.setWordWrap(True)
        self._verdict_details.setStyleSheet("font-size: 12px;")
        res_layout.addWidget(self._verdict_details)

        self._result_frame.hide()
        t_layout.addWidget(self._result_frame)
        root.addWidget(tester_card)

        # Live Core Logs Card
        logs_card = QFrame()
        logs_card.setObjectName("Card")
        l_layout = QVBoxLayout(logs_card)
        l_layout.setContentsMargins(18, 14, 18, 14)
        l_layout.setSpacing(10)

        log_toolbar = FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        self._log_title = QLabel("Живой лог ядра Mihomo")
        self._log_title.setObjectName("SectionTitle")
        log_toolbar.addWidget(self._log_title)

        self._filter_buttons: dict[str, QPushButton] = {}
        for lvl, lbl in (("ALL", "Все"), ("INFO", "INFO"), ("WARNING", "WARN"), ("ERROR", "Ошибки")):
            btn = QPushButton(lbl)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(28)
            btn.clicked.connect(lambda _c=False, lv=lvl: self._set_level_filter(lv))
            self._filter_buttons[lvl] = btn
            log_toolbar.addWidget(btn)

        self._log_search = QLineEdit()
        self._log_search.setPlaceholderText("Фильтр текста...")
        self._log_search.setFixedWidth(155)
        self._log_search.textChanged.connect(lambda _txt: self._search_debounce.start())
        log_toolbar.addWidget(self._log_search)

        self._autoscroll_chk = QCheckBox("Автопрокрутка")
        self._autoscroll_chk.setChecked(True)
        log_toolbar.addWidget(self._autoscroll_chk)

        self._logs_paused = True
        self._pause_btn = QPushButton("▶")
        self._pause_btn.setCheckable(True)
        self._pause_btn.setChecked(True)
        self._pause_btn.setFixedSize(36, 30)
        self._pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pause_btn.toggled.connect(self._on_pause_toggled)
        log_toolbar.addWidget(self._pause_btn)

        self._copy_btn = QPushButton("Копировать")
        self._copy_btn.clicked.connect(self._copy_logs)
        log_toolbar.addWidget(self._copy_btn)

        self._clear_btn = QPushButton("Очистить")
        self._clear_btn.clicked.connect(self._clear_logs)
        log_toolbar.addWidget(self._clear_btn)
        l_layout.addLayout(log_toolbar)

        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        mono = QFont("Cascadia Mono", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._log_view.setFont(mono)
        self._log_view.setMaximumBlockCount(2000)
        l_layout.addWidget(self._log_view, 1)

        root.addWidget(logs_card, 1)
        self.apply_theme(palette)
        self.retranslate_ui()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty_while_hidden:
            self._dirty_while_hidden = False
            self._pending_batch.clear()
            self._rerender_logs()
        elif self._pending_batch:
            self._flush_pending_logs()

    def retranslate_ui(self) -> None:
        en = get_language() == "en"
        self._title_lbl.setText("Diagnostics & Core Logs" if en else "Диагностика и логи ядра")
        self._subtitle_lbl.setText(
            "Check routing for any domain/IP/.exe and view live Mihomo events"
            if en
            else "Проверка маршрута для любого домена/IP/.exe и живой поток событий Mihomo"
        )
        self._preview_btn.setText(
            "📄 View runtime_config.yaml" if en else "📄 Просмотр runtime_config.yaml"
        )
        self._t_title.setText(
            "Route Check (where traffic will go)" if en else "Проверка маршрута (куда пойдёт трафик)"
        )
        self._query_input.setPlaceholderText(
            "Enter domain, IP or app (e.g. sberbank.ru, chatgpt.com, youtube.com, discord.exe)"
            if en
            else "Введите домен, IP или программу (напр. sberbank.ru, chatgpt.com, youtube.com, discord.exe)"
        )
        self._test_btn.setText("🔎 Check Route" if en else "🔎 Проверить маршрут")
        self._log_title.setText("Live Mihomo Core Log" if en else "Живой лог ядра Mihomo")
        self._filter_buttons["ALL"].setText("All" if en else "Все")
        self._filter_buttons["ERROR"].setText("Errors" if en else "Ошибки")
        self._log_search.setPlaceholderText("Filter text..." if en else "Фильтр текста...")
        self._autoscroll_chk.setText("Auto-scroll" if en else "Автопрокрутка")
        self._refresh_pause_button()
        self._copy_btn.setText("Copy" if en else "Копировать")
        self._clear_btn.setText("Clear" if en else "Очистить")
        if self._result_frame.isVisible() and self._query_input.text().strip():
            self._run_route_test()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._fmt_cache = self._build_color_format_cache()
        self._refresh_filter_buttons()
        self._refresh_pause_button()
        if self._last_route_result is not None and self._result_frame.isVisible():
            self._display_route_result(self._last_route_result)
        if self.isVisible():
            self._rerender_logs()
        else:
            self._dirty_while_hidden = True

    def set_runtime_context(
        self,
        physical_interface: str,
        gateway_running: bool,
        external_vpn_interface: str = "",
        external_vpn_dns: Optional[list[str]] = None,
        external_vpn_host_cidrs: Optional[list[str]] = None,
        has_geodata: bool = True,
    ) -> None:
        self._physical_interface = physical_interface
        self._gateway_running = gateway_running
        self._external_vpn_interface = external_vpn_interface
        if external_vpn_dns is not None:
            self._external_vpn_dns = list(external_vpn_dns)
        if external_vpn_host_cidrs is not None:
            self._external_vpn_host_cidrs = list(external_vpn_host_cidrs)
        self._has_geodata = has_geodata

    def _run_route_test(self) -> None:
        query = self._query_input.text().strip()
        if not query:
            return
        if self._route_worker is not None and self._route_worker.isRunning():
            return
        self._test_btn.setEnabled(False)
        worker = _RouteTestWorker(
            {
                "raw_query": query,
                "app_config": self._config,
                "physical_interface": self._physical_interface,
                "gateway_running": self._gateway_running,
                "external_vpn_interface": self._external_vpn_interface,
                "external_vpn_host_cidrs": list(self._external_vpn_host_cidrs),
                "external_vpn_dns": list(self._external_vpn_dns),
                "has_geodata": self._has_geodata,
            },
            parent=self,
        )
        worker.result_ready.connect(self._on_route_test_result)
        worker.error_occurred.connect(self._on_route_test_error)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._on_route_worker_finished)
        self._route_worker = worker
        worker.start()

    def _on_route_worker_finished(self) -> None:
        self._route_worker = None
        self._test_btn.setEnabled(True)

    def _on_route_test_result(self, res: RouteTestResult) -> None:
        self._last_route_result = res
        self._display_route_result(res)

    def _on_route_test_error(self, err: str) -> None:
        title = "Route Check" if get_language() == "en" else "Проверка маршрута"
        QMessageBox.warning(self, title, err)

    def _display_route_result(self, res: RouteTestResult) -> None:
        en = get_language() == "en"
        p = self._palette
        if res.is_rejected:
            fg, bg = p.danger, p.danger_bg
            badge_txt = " REJECT "
        else:
            colors = {
                StreamType.DIRECT: (p.direct_color, p.direct_bg),
                StreamType.TUNNEL_1: (p.tunnel1_color, p.tunnel1_bg),
                StreamType.TUNNEL_2: (p.tunnel2_color, p.tunnel2_bg),
            }
            fg, bg = colors[res.target_stream]
            badge_txt = f" {res.target_stream.value} "

        self._verdict_badge.setText(badge_txt)
        self._verdict_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1.5px solid {fg}; "
            "border-radius: 8px; padding: 3px 10px; font-weight: 700; font-size: 12px;"
        )
        self._verdict_node.setText(res.egress_node)

        ips_str = ", ".join(res.resolved_ips) if res.resolved_ips else "—"
        if en:
            lines = [
                f"<b>Target:</b> {res.normalized_query}   |   <b>IP:</b> {ips_str}",
                f"<b>Matched rule:</b> <code>{res.matched_rule}</code> ({res.layer_name})",
                f"<b>Egress interface:</b> {res.egress_interface}",
                f"<b>DNS resolver:</b> {res.dns_resolver}",
            ]
            if res.notes:
                lines.append(f"<b>Note:</b> {res.notes}")
        else:
            lines = [
                f"<b>Объект:</b> {res.normalized_query}   |   <b>IP:</b> {ips_str}",
                f"<b>Сработавшее правило:</b> <code>{res.matched_rule}</code> ({res.layer_name})",
                f"<b>Интерфейс выхода:</b> {res.egress_interface}",
                f"<b>DNS-резолвер:</b> {res.dns_resolver}",
            ]
            if res.notes:
                lines.append(f"<b>Примечание:</b> {res.notes}")
        self._verdict_details.setText("<br>".join(lines))
        self._result_frame.show()

    def _set_level_filter(self, level: str) -> None:
        self._active_level_filter = level
        self._refresh_filter_buttons()
        self._refresh_pause_button()
        self._rerender_logs()

    def _refresh_filter_buttons(self) -> None:
        p = self._palette
        for lvl, btn in self._filter_buttons.items():
            if lvl == self._active_level_filter:
                btn.setStyleSheet(
                    f"background-color: {p.tunnel1_bg}; color: {p.accent}; "
                    f"border: 1.5px solid {p.accent}; border-radius: 7px; padding: 0 10px; font-weight: 700;"
                )
            else:
                btn.setStyleSheet(
                    f"background-color: transparent; color: {p.text_muted}; "
                    f"border: 1px solid {p.border}; border-radius: 7px; padding: 0 10px;"
                )

    @property
    def logs_recording_enabled(self) -> bool:
        return not self._logs_paused

    def _on_pause_toggled(self, paused: bool) -> None:
        self._logs_paused = bool(paused)
        self._refresh_pause_button()
        self.log_recording_toggled.emit(not self._logs_paused)

    def _refresh_pause_button(self) -> None:
        en = get_language() == "en"
        p = self._palette
        if self._logs_paused:
            self._pause_btn.setText("▶")
            self._pause_btn.setToolTip("Start log recording" if en else "Включить запись логов")
            self._pause_btn.setStyleSheet(
                f"background-color: {p.warning_bg}; color: {p.warning}; "
                f"border: 1.5px solid {p.warning}; border-radius: 7px; padding: 0px; font-size: 14px; font-weight: 700;"
            )
        else:
            self._pause_btn.setText("⏸")
            self._pause_btn.setToolTip("Stop log recording" if en else "Остановить запись логов")
            self._pause_btn.setStyleSheet(
                f"background-color: {p.bg_card_alt}; color: {p.text_primary}; "
                f"border: 1px solid {p.border_strong}; border-radius: 7px; padding: 0px; font-size: 14px; font-weight: 700;"
            )

    def append_log(self, level: str, message: str) -> None:
        if self._logs_paused:
            return
        lvl = level.upper()
        if lvl == "WARN":
            lvl = "WARNING"
        ts = datetime.now().strftime("%H:%M:%S")
        entry = (ts, lvl, message)
        self._log_buffer.append(entry)

        if not self.isVisible():
            self._dirty_while_hidden = True
            return

        if self._matches_filter(lvl, message):
            self._pending_batch.append(entry)
            if not self._flush_timer.isActive():
                self._flush_timer.start()

    def _matches_filter(self, level: str, message: str) -> bool:
        if self._active_level_filter != "ALL":
            if self._active_level_filter == "ERROR":
                if level not in ("ERROR", "FATAL"):
                    return False
            elif level != self._active_level_filter:
                return False
        search = self._log_search.text().strip().lower()
        if search and search not in message.lower() and search not in level.lower():
            return False
        return True

    def _build_color_format_cache(self) -> dict[str, QTextCharFormat]:
        p = self._palette
        mapping = {
            "ERROR": p.danger,
            "FATAL": p.danger,
            "WARNING": p.warning,
            "INFO": p.text_primary,
            "DEFAULT": p.text_secondary,
        }
        out: dict[str, QTextCharFormat] = {}
        for key, hex_col in mapping.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(hex_col))
            out[key] = fmt
        return out

    def _flush_pending_logs(self) -> None:
        if not self._pending_batch:
            return
        batch = self._pending_batch
        self._pending_batch = []
        fmts = self._fmt_cache or self._build_color_format_cache()

        cursor = self._log_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        for ts, level, message in batch:
            fmt = fmts.get(level, fmts["DEFAULT"])
            cursor.insertText(f"[{ts}] [{level:<7}] {message}\n", fmt)
        cursor.endEditBlock()

        if self._autoscroll_chk.isChecked():
            vbar = self._log_view.verticalScrollBar()
            vbar.setValue(vbar.maximum())

    def _rerender_logs(self) -> None:
        self._pending_batch.clear()
        self._log_view.setUpdatesEnabled(False)
        try:
            self._log_view.clear()
            fmts = self._fmt_cache or self._build_color_format_cache()
            cursor = self._log_view.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.beginEditBlock()
            for ts, lvl, msg in self._log_buffer:
                if self._matches_filter(lvl, msg):
                    cursor.insertText(f"[{ts}] [{lvl:<7}] {msg}\n", fmts.get(lvl, fmts["DEFAULT"]))
            cursor.endEditBlock()
        finally:
            self._log_view.setUpdatesEnabled(True)

        if self._autoscroll_chk.isChecked():
            vbar = self._log_view.verticalScrollBar()
            vbar.setValue(vbar.maximum())

    def _clear_logs(self) -> None:
        self._pending_batch.clear()
        self._log_buffer.clear()
        self._log_view.clear()

    def _copy_logs(self) -> None:
        QApplication.clipboard().setText(self._log_view.toPlainText())
