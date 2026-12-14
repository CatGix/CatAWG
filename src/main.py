"""CatAWG entry point — macOS Apple Silicon Single-TUN AmneziaVPN Split-Tunneling Gateway (v1.01)."""

from __future__ import annotations

import logging
import os
import signal
import sys

# Fast-path headless entry points for macOS privileged LaunchDaemon / supervisor (zero Qt overhead)
if "--catawg-daemon" in sys.argv:
    from core.mac_privileged_supervisor import run_daemon

    raise SystemExit(run_daemon())

if "--catawg-supervisor" in sys.argv:
    _idx = sys.argv.index("--catawg-supervisor")
    if _idx + 1 < len(sys.argv):
        from core.mac_privileged_supervisor import run_supervisor

        raise SystemExit(run_supervisor(sys.argv[_idx + 1]))

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDial,
    QMessageBox,
    QScrollArea,
    QSlider,
    QTabBar,
    QWidget,
)

from ui.main_window import MainWindow
from utils.i18n import tr
from utils.logger import setup_logging
from utils.privileges import SingleInstanceGuard


class NoWheelControlFilter(QObject):
    """Global filter that prevents mouse wheel from accidentally changing combos/spinboxes/tabs while scrolling."""

    _BLOCKED_TYPES = (QComboBox, QAbstractSpinBox, QSlider, QDial, QTabBar)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(obj, QWidget):
            target: QWidget | None = None
            if isinstance(obj, self._BLOCKED_TYPES):
                target = obj
            elif isinstance(obj.parentWidget(), self._BLOCKED_TYPES):
                target = obj.parentWidget()

            if target is not None:
                parent = target.parentWidget()
                while parent is not None:
                    if isinstance(parent, QScrollArea):
                        vbar = parent.verticalScrollBar()
                        if vbar is not None and vbar.isVisible():
                            delta_y = event.angleDelta().y()  # type: ignore[attr-defined]
                            if delta_y:
                                step = int(-delta_y / 120 * max(36, vbar.singleStep() * 2))
                                vbar.setValue(vbar.value() + step)
                        break
                    parent = parent.parentWidget()
                event.ignore()
                return True
        return super().eventFilter(obj, event)


def main() -> int:
    logger = setup_logging()
    logger.info("Starting CatAWG v1.02...")

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    base_family = "SF Pro Text" if sys.platform == "darwin" else "Segoe UI"
    app_font = QFont(base_family, 10)
    app_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
    if sys.platform == "darwin":
        app_font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    else:
        app_font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    app.setFont(app_font)
    app.setApplicationName("CatAWG")
    app.setOrganizationName("CatAWG")
    app.setQuitOnLastWindowClosed(False)

    wheel_filter = NoWheelControlFilter(app)
    app.installEventFilter(wheel_filter)

    guard = SingleInstanceGuard()
    if not guard.acquire():
        QMessageBox.information(
            None,
            tr("already_running_title"),
            tr("already_running_body"),
        )
        return 0

    # Self-heal any orphaned routes or DNS shield left by a power loss / forced kill
    if sys.platform == "darwin":
        import threading
        from config_builder.generator import TUN_DEVICE_NAME
        from network.interface_detector import is_tun_adapter_present
        from network.route_guard import (
            has_pending_route_backup,
            remove_nrpt_dns_shield,
            restore_intercept_metrics,
        )

        if not is_tun_adapter_present(TUN_DEVICE_NAME) and has_pending_route_backup():
            logger.warning("Found orphaned macOS route/DNS backup on startup — restoring clean routes...")
            try:
                restore_intercept_metrics()
            except Exception as exc:
                logger.warning("Startup route recovery warning: %s", exc)
        else:
            def _cleanup_orphaned_shield() -> None:
                try:
                    if not is_tun_adapter_present(TUN_DEVICE_NAME):
                        remove_nrpt_dns_shield()
                except Exception:
                    pass

            threading.Thread(target=_cleanup_orphaned_shield, daemon=True).start()

    window = MainWindow()

    def _handle_signal(_signum, _frame) -> None:
        logger.info("Received termination signal — running graceful shutdown...")
        window.shutdown_synchronously()
        app.quit()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    app.aboutToQuit.connect(window.shutdown_synchronously)

    if "--minimized" in sys.argv:
        window.hide()
    else:
        window.show()

    exit_code = app.exec()
    window.shutdown_synchronously()
    guard.release()
    logging.shutdown()
    os._exit(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
