"""Responsive wrapping FlowLayout for Qt widgets (automatically wraps controls onto new lines when narrowed)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy


class FlowLayout(QLayout):
    """Horizontal wrapping layout with vertical per-row centering."""

    def __init__(self, parent=None, margin: int = 0, h_spacing: int = 8, v_spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def horizontalSpacing(self) -> int:
        return self._h_spacing

    def verticalSpacing(self) -> int:
        return self._v_spacing

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize(0, 0)
        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        row_items: list[tuple[QLayoutItem, QSize]] = []
        row_height = 0

        def flush_row(cur_y: int, height: int) -> None:
            if test_only or not row_items:
                return
            cx = effective.x()
            for it, sz in row_items:
                # Center item vertically within its row
                iy = cur_y + max(0, (height - sz.height()) // 2)
                w = min(sz.width(), max(1, effective.width()))
                it.setGeometry(QRect(QPoint(cx, iy), QSize(w, sz.height())))
                cx += w + self._h_spacing

        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            sz = item.sizeHint()
            if sz.width() > effective.width() and effective.width() > 0:
                sz = QSize(effective.width(), sz.height())

            next_x = x + sz.width() + self._h_spacing
            if row_items and (next_x - self._h_spacing) > effective.right() + 1:
                flush_row(y, row_height)
                row_items.clear()
                x = effective.x()
                y += row_height + self._v_spacing
                row_height = 0

            row_items.append((item, sz))
            x += sz.width() + self._h_spacing
            row_height = max(row_height, sz.height())

        flush_row(y, row_height)
        return y + row_height - rect.y() + margins.bottom()
