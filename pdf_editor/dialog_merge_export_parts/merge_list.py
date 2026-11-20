from __future__ import annotations

from .shared import *


class PdfMergeListWidget(QListWidget):
    """PDF merge list supporting external PDF file/folder drops and mouse reordering."""

    pdfFilesDropped = Signal(list, int)
    orderChanged = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDropIndicatorShown(True)
        self.setDragDropOverwriteMode(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setAlternatingRowColors(True)
        self._drag_snapshot: list[tuple[str, str, Any, str]] = []

    @staticmethod
    def _has_droppable_urls(event) -> bool:
        try:
            mime = event.mimeData()
            if mime is None or not mime.hasUrls():
                return False
            for url in mime.urls():
                local = str(url.toLocalFile() or url.path() or "").strip()
                if local:
                    return True
            return False
        except Exception:
            return False

    @staticmethod
    def _pdf_paths_from_event(event) -> list[str]:
        try:
            mime = event.mimeData()
            if mime is None or not mime.hasUrls():
                return []
            paths: list[str] = []
            for url in mime.urls():
                local = str(url.toLocalFile() or "").strip()
                if not local:
                    continue
                path = Path(local)
                if path.suffix.lower() == ".pdf":
                    paths.append(str(path))
                    continue
                try:
                    is_dir = path.is_dir()
                except Exception:
                    is_dir = False
                if is_dir:
                    try:
                        for sub in sorted(path.rglob("*.pdf")):
                            paths.append(str(sub))
                    except Exception:
                        pass
            return paths
        except Exception:
            return []

    def _drop_row(self, event) -> int:
        try:
            point = event.position().toPoint()
        except Exception:
            try:
                point = event.pos()
            except Exception:
                return self.count()
        item = self.itemAt(point)
        return self.row(item) if item is not None else self.count()

    def _capture_snapshot(self) -> list[tuple[str, str, Any, str]]:
        rows: list[tuple[str, str, Any, str]] = []
        for idx in range(self.count()):
            item = self.item(idx)
            if item is None:
                continue
            rows.append(
                (
                    str(item.text() or ""),
                    str(item.data(Qt.ItemDataRole.UserRole) or item.toolTip() or ""),
                    item.data(Qt.ItemDataRole.UserRole + 1),
                    str(item.toolTip() or ""),
                )
            )
        return rows

    def _restore_missing_roles_and_notify(self) -> None:
        by_text = {text: (raw, pages, tip) for text, raw, pages, tip in self._drag_snapshot if raw}
        for idx in range(self.count()):
            item = self.item(idx)
            if item is None:
                continue
            raw = str(item.data(Qt.ItemDataRole.UserRole) or item.toolTip() or "").strip()
            if not raw:
                matched = by_text.get(str(item.text() or ""))
                if matched is not None:
                    raw, pages, tip = matched
                    item.setData(Qt.ItemDataRole.UserRole, raw)
                    item.setData(Qt.ItemDataRole.UserRole + 1, pages)
                    item.setToolTip(tip or raw)
        self.orderChanged.emit()

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if event.source() is not self and self._has_droppable_urls(event):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if event.source() is not self and self._has_droppable_urls(event):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        if event.source() is not self:
            paths = self._pdf_paths_from_event(event)
            if paths:
                self.pdfFilesDropped.emit(paths, self._drop_row(event))
                event.acceptProposedAction()
                return
        self._drag_snapshot = self._capture_snapshot()
        # Internal mouse drag: Qt performs the row move and preserves item data.
        super().dropEvent(event)
        QTimer.singleShot(0, self._restore_missing_roles_and_notify)
