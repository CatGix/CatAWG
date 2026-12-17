"""Minimalist About / Справка page featuring the large signature ginger cat logo and app version."""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from ui.theme import ThemePalette, paint_paw_emblem
from utils.i18n import tr


class BigCatLogoWidget(QWidget):
    """Large high-resolution signature logo of the main ginger cat with its blue peace-sign cap."""

    def __init__(self, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._time = 0.0
        self._win_filter_installed = False
        self.setFixedSize(270, 270)

        self._timer = QTimer(self)
        self._timer.setInterval(50)  # 20 FPS ONLY while About page is visible AND window is focused
        self._timer.timeout.connect(self._on_tick)

    def _sync_timer(self) -> None:
        win = self.window()
        win_active = bool(win is not None and win.isActiveWindow() and not win.isMinimized())
        if self.isVisible() and win_active:
            if not self._timer.isActive():
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window() and event.type() in (
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.WindowStateChange,
        ):
            self._sync_timer()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._win_filter_installed:
            win = self.window()
            if win is not None and win is not self:
                win.installEventFilter(self)
                self._win_filter_installed = True
        self._sync_timer()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def _on_tick(self) -> None:
        win = self.window()
        if not self.isVisible() or (win is not None and (win.isMinimized() or not win.isActiveWindow())):
            self._timer.stop()
            return
        self._time += 0.05
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = 112.0
        t = self._time
        breath = 0.5 + 0.5 * math.sin(t * 1.9)

        # 1. Soft luminous multi-layer halo behind emblem
        for w_px, a_base in ((26.0, 10), (19.0, 18), (13.0, 28), (8.0, 46), (4.5, 76)):
            alpha = int(a_base * (0.78 + 0.22 * breath))
            painter.setPen(QPen(QColor(255, 168, 76, alpha), w_px))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # 2. Dark obsidian circular medallion
        circle_path = QPainterPath()
        circle_path.addEllipse(QPointF(cx, cy), radius - 1.5, radius - 1.5)
        bg = QRadialGradient(QPointF(cx, cy - radius * 0.28), radius * 1.25)
        bg.setColorAt(0.0, QColor("#202432"))
        bg.setColorAt(0.65, QColor("#12141C"))
        bg.setColorAt(1.0, QColor("#090A0E"))
        painter.fillPath(circle_path, bg)

        painter.save()
        painter.setClipPath(circle_path)

        # Subtle glass sheen at top + warm/emerald edge reflections inside emblem
        top_sheen = QRadialGradient(QPointF(cx, cy - radius * 0.88), radius * 0.8)
        top_sheen.setColorAt(0.0, QColor(255, 255, 255, 36))
        top_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(self.rect(), top_sheen)

        left_glow = QRadialGradient(QPointF(cx - radius * 0.85, cy + 24), radius * 0.7)
        left_glow.setColorAt(0.0, QColor(52, 211, 153, 38))
        left_glow.setColorAt(1.0, QColor(52, 211, 153, 0))
        painter.fillRect(self.rect(), left_glow)

        right_glow = QRadialGradient(QPointF(cx + radius * 0.85, cy + 24), radius * 0.7)
        right_glow.setColorAt(0.0, QColor(255, 159, 67, 46))
        right_glow.setColorAt(1.0, QColor(255, 159, 67, 0))
        painter.fillRect(self.rect(), right_glow)

        # 3. Draw the large signature ginger tabby cat with its blue peace-sign baseball cap (2.05x crisp vector scale!)
        painter.save()
        bob = math.sin(t * 2.2) * 2.2
        painter.translate(cx, cy + 16.0 + bob)
        painter.scale(2.05, 2.05)

        tail_wag = math.sin(t * 2.3) * 7.5
        head_tilt = math.sin(t * 1.15) * 2.4

        # Fluffy striped ginger tail
        tail_path = QPainterPath()
        tail_start = QPointF(-14.0, 20.0)
        tail_c1 = QPointF(-31.0, 20.0)
        tail_c2 = QPointF(-35.0 + tail_wag * 0.4, 3.0)
        tail_tip = QPointF(-25.0 + tail_wag, -6.0)
        tail_path.moveTo(tail_start)
        tail_path.cubicTo(tail_c1, tail_c2, tail_tip)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#94A3B8"), 8.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(tail_path)
        painter.setPen(QPen(QColor("#1E222D"), 6.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(tail_path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawEllipse(tail_tip, 3.5, 3.5)

        # Plump tuxedo body (dark charcoal with silver rim highlight)
        body_grad = QRadialGradient(QPointF(-4.0, 7.0), 25.0)
        body_grad.setColorAt(0.0, QColor("#333A4D"))
        body_grad.setColorAt(0.55, QColor("#1E222D"))
        body_grad.setColorAt(1.0, QColor("#11141B"))
        painter.setBrush(body_grad)
        painter.setPen(QPen(QColor("#94A3B8"), 1.25))
        painter.drawRoundedRect(QRectF(-19.5, -1.0, 39.0, 32.0), 16.5, 15.5)

        # White tuxedo chest bib & seated paws
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawEllipse(QPointF(0.0, 13.5), 11.5, 12.2)
        painter.setPen(QPen(QColor("#94A3B8"), 0.8))
        painter.drawEllipse(QPointF(-11.0, 28.0), 5.2, 3.6)
        painter.drawEllipse(QPointF(11.0, 28.0), 5.2, 3.6)

        # Front tucked paws
        for sx, px_i in ((-10.5, -9.5), (10.5, 9.5)):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#94A3B8"), 6.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(sx, 9.5), QPointF(px_i, 15.5))
            painter.setPen(QPen(QColor("#1E222D"), 4.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(sx, 9.5), QPointF(px_i, 15.5))
            painter.setPen(QPen(QColor("#94A3B8"), 0.8))
            painter.setBrush(QColor("#F8FAFC"))
            painter.drawEllipse(QPointF(px_i, 15.5), 4.3, 3.6)

        # Head + ears + face + straight blue paw-print cap
        painter.save()
        painter.translate(0.0, -17.0)
        painter.rotate(head_tilt)

        for side in (-1.0, 1.0):
            outer_ear = QPolygonF([
                QPointF(side * 8.5, -13.0),
                QPointF(side * 22.0, -27.5),
                QPointF(side * 21.8, -6.5),
            ])
            painter.setBrush(QColor("#1E222D"))
            painter.setPen(
                QPen(QColor("#94A3B8"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
            painter.drawPolygon(outer_ear)

            inner_ear = QPolygonF([
                QPointF(side * 11.2, -13.5),
                QPointF(side * 19.4, -23.0),
                QPointF(side * 19.2, -10.0),
            ])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FDA4AF"))
            painter.drawPolygon(inner_ear)

        head_grad = QRadialGradient(QPointF(-5.0, -5.0), 25.0)
        head_grad.setColorAt(0.0, QColor("#333A4D"))
        head_grad.setColorAt(0.55, QColor("#1E222D"))
        head_grad.setColorAt(1.0, QColor("#11141B"))
        painter.setBrush(head_grad)
        painter.setPen(QPen(QColor("#94A3B8"), 1.25))
        painter.drawEllipse(QPointF(0.0, 0.0), 22.0, 18.5)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawEllipse(QPointF(0.0, 1.0), 3.9, 5.5)
        painter.drawEllipse(QPointF(-4.6, 7.3), 6.2, 4.8)
        painter.drawEllipse(QPointF(4.6, 7.3), 6.2, 4.8)
        painter.drawEllipse(QPointF(0.0, 8.6), 5.6, 4.0)

        is_blinking = (t % 3.8) > 3.64
        for side in (-1.0, 1.0):
            ex = side * 8.0
            ey = -1.2
            if is_blinking:
                painter.setPen(QPen(QColor("#0F172A"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawArc(QRectF(ex - 4.0, ey - 2.0, 8.0, 5.0), 15 * 16, 150 * 16)
            else:
                painter.setPen(QPen(QColor("#0F172A"), 1.1))
                iris_grad = QRadialGradient(QPointF(ex, ey), 5.0)
                iris_grad.setColorAt(0.0, QColor("#FEF08A"))
                iris_grad.setColorAt(0.7, QColor("#FBBF24"))
                iris_grad.setColorAt(1.0, QColor("#D97706"))
                painter.setBrush(iris_grad)
                painter.drawEllipse(QPointF(ex, ey), 4.5, 4.8)

                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#111318"))
                painter.drawEllipse(QPointF(ex, ey), 2.2, 2.7)

                painter.setBrush(QColor("#FFFFFF"))
                painter.drawEllipse(QPointF(ex - 1.4, ey - 1.7), 1.3, 1.3)
                painter.drawEllipse(QPointF(ex + 1.4, ey + 1.3), 0.65, 0.65)

        nose = QPolygonF([QPointF(-2.5, 4.2), QPointF(2.5, 4.2), QPointF(0.0, 6.9)])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FB7185"))
        painter.drawPolygon(nose)

        painter.setPen(QPen(QColor("#334155"), 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        smile_l = QPainterPath()
        smile_l.moveTo(0.0, 6.9)
        smile_l.quadTo(-2.7, 10.2, -5.8, 8.4)
        painter.drawPath(smile_l)
        smile_r = QPainterPath()
        smile_r.moveTo(0.0, 6.9)
        smile_r.quadTo(2.7, 10.2, 5.8, 8.4)
        painter.drawPath(smile_r)

        whisker_pen = QPen(QColor(255, 244, 230, 195), 0.95, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(whisker_pen)
        for side in (-1.0, 1.0):
            painter.drawLine(QPointF(side * 10.8, 5.6), QPointF(side * 24.5, 3.6))
            painter.drawLine(QPointF(side * 11.2, 7.6), QPointF(side * 25.0, 7.9))
            painter.drawLine(QPointF(side * 10.8, 9.5), QPointF(side * 23.0, 11.8))

        # Blue baseball cap with crisp white peace sign (☮)
        painter.setPen(QPen(QColor("#172554"), 0.9))
        painter.setBrush(QColor("#60A5FA"))
        painter.drawEllipse(QPointF(0.0, -28.0), 2.3, 1.6)

        crown = QPainterPath()
        crown.moveTo(-15.8, -11.8)
        crown.cubicTo(-16.2, -23.5, -8.5, -27.8, 0.0, -27.8)
        crown.cubicTo(8.5, -27.8, 16.2, -23.5, 15.8, -11.8)
        crown.quadTo(0.0, -14.2, -15.8, -11.8)
        crown.closeSubpath()
        crown_grad = QLinearGradient(-12.0, -27.0, 12.0, -11.0)
        crown_grad.setColorAt(0.0, QColor("#3B82F6"))
        crown_grad.setColorAt(0.55, QColor("#2563EB"))
        crown_grad.setColorAt(1.0, QColor("#1E3A8A"))
        painter.setBrush(crown_grad)
        painter.setPen(
            QPen(QColor("#172554"), 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        painter.drawPath(crown)

        visor = QPainterPath()
        visor.moveTo(-17.4, -11.6)
        visor.quadTo(0.0, -15.2, 17.4, -11.6)
        visor.quadTo(18.6, -9.8, 15.6, -9.2)
        visor.quadTo(0.0, -11.4, -15.6, -9.2)
        visor.quadTo(-18.6, -9.8, -17.4, -11.6)
        visor.closeSubpath()
        visor_grad = QLinearGradient(0.0, -14.5, 0.0, -8.8)
        visor_grad.setColorAt(0.0, QColor("#1D4ED8"))
        visor_grad.setColorAt(1.0, QColor("#0F172A"))
        painter.setBrush(visor_grad)
        painter.setPen(QPen(QColor("#0F172A"), 1.0))
        painter.drawPath(visor)

        pcx, pcy, pr = 0.0, -19.8, 5.3
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 23, 42, 135))
        painter.drawEllipse(QPointF(pcx, pcy), pr + 1.15, pr + 1.15)
        paint_paw_emblem(painter, QPointF(pcx, pcy), pr * 0.92)

        painter.restore()
        painter.restore()
        painter.restore()

        # 4. Crisp luminous ring stroke
        ring_grad = QLinearGradient(cx - radius, cy, cx + radius, cy)
        ring_grad.setColorAt(0.0, QColor("#34D399"))
        ring_grad.setColorAt(0.5, QColor("#FFF7ED"))
        ring_grad.setColorAt(1.0, QColor("#FF9F43"))
        painter.setPen(QPen(ring_grad, 2.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        painter.end()


class AboutPage(QWidget):
    """About / Справка page: large ginger cat mascot emblem + bold 'CAT AWG' logo lockup + version & description."""

    def __init__(self, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self._palette = palette

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("PageCanvas")
        root = QVBoxLayout(content)
        root.setContentsMargins(32, 32, 32, 32)
        root.setSpacing(12)
        root.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        self._logo = BigCatLogoWidget(palette, content)
        root.addWidget(self._logo, 0, Qt.AlignmentFlag.AlignHCenter)

        # Bold tracked mascot wordmark (inspired by clean emblem + tracked title lockup)
        self._wordmark_lbl = QLabel("CatAWG")
        self._wordmark_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._wordmark_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        self._version_lbl = QLabel(tr("about_version"))
        self._version_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._version_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        root.addSpacing(8)

        self._desc_card = QFrame()
        self._desc_card.setObjectName("Card")
        self._desc_card.setMaximumWidth(640)
        card_layout = QVBoxLayout(self._desc_card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(8)

        self._desc_lbl = QLabel(tr("about_desc"))
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        card_layout.addWidget(self._desc_lbl)

        root.addWidget(self._desc_card, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.apply_theme(palette)

    def retranslate_ui(self) -> None:
        self._version_lbl.setText(tr("about_version"))
        self._desc_lbl.setText(tr("about_desc"))

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._logo.apply_theme(palette)
        self._wordmark_lbl.setStyleSheet(
            f"font-size: 28px; font-weight: 800; letter-spacing: 2px; color: {palette.text_primary};"
        )
        self._version_lbl.setStyleSheet(
            f"font-size: 14px; font-weight: 600; letter-spacing: 1.5px; color: {palette.accent};"
        )
        self._desc_lbl.setStyleSheet(
            f"font-size: 14px; line-height: 1.5; color: {palette.text_secondary};"
        )
