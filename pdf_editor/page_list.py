from __future__ import annotations

from .common import *


class ResponsivePageList(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setSpacing(5)
        self.setUniformItemSizes(True)
        self.setSelectionRectVisible(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setWordWrap(False)
        self._apply_thumbnail_grid()

    def mousePressEvent(self, event):  # type: ignore[override]
        if event.button() == Qt.MouseButton.RightButton:
            item = self.itemAt(event.position().toPoint())
            if item is not None and not self.selectedItems():
                item.setSelected(True)
                self.setCurrentItem(item)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):  # type: ignore[override]
        """Own page-list keyboard commands without leaking them to other widgets."""
        try:
            if event.key() == Qt.Key.Key_Delete and event.modifiers() == Qt.KeyboardModifier.NoModifier:
                window = self.window()
                if hasattr(window, "delete_selected_pages"):
                    window.delete_selected_pages()
                    event.accept()
                    return
            if event.matches(QKeySequence.StandardKey.Copy):
                window = self.window()
                if hasattr(window, "copy_selected_pages_to_clipboard"):
                    window.copy_selected_pages_to_clipboard()
                    event.accept()
                    return
            if event.matches(QKeySequence.StandardKey.Cut):
                window = self.window()
                if hasattr(window, "cut_selected_pages_to_clipboard"):
                    window.cut_selected_pages_to_clipboard()
                    event.accept()
                    return
            if event.matches(QKeySequence.StandardKey.Paste):
                window = self.window()
                if hasattr(window, "paste_copied_pages_with_dialog"):
                    window.paste_copied_pages_with_dialog()
                    event.accept()
                    return
        except Exception:
            pass
        super().keyPressEvent(event)

    def resizeEvent(self, event):  # type: ignore[override]
        super().resizeEvent(event)
        self._apply_thumbnail_grid()

    def _apply_thumbnail_grid(self) -> None:
        # Fit the available width rather than leaving half of the sidebar
        # blank. Two thumbnail columns are preferable when they fit; narrow
        # windows revert to a single centered column without horizontal scroll.
        available = max(1, self.viewport().width())
        columns = max(1, min(3, (available - 8) // 152))
        cell_width = max(80, (available - 8 - (columns - 1) * self.spacing()) // columns)
        icon_width = min(THUMBNAIL_WIDTH, max(60, cell_width - 14))
        icon_height = int(icon_width * 1.35)
        cell_height = icon_height + 28
        icon_size = QSize(icon_width, icon_height)
        grid_size = QSize(cell_width, cell_height)
        if self.iconSize() != icon_size:
            self.setIconSize(icon_size)
        if self.gridSize() != grid_size:
            self.setGridSize(grid_size)
