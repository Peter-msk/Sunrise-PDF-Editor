from __future__ import annotations

from .common import *
from .preview_canvas import PdfImageLabel, PreviewScrollArea


class PdfViewer(QWidget):
    tabChanged = Signal(int)
    tabCloseRequested = Signal(int)
    zoomByWheel = Signal(int)
    pageByWheel = Signal(int)
    editBeforeRequested = Signal()
    editAfterRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.tabs = QTabBar()
        self.tabs.setObjectName("documentTabBar")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setDocumentMode(True)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._show_document_tab_menu)
        self.tabs.currentChanged.connect(self.tabChanged.emit)
        self.tabs.tabCloseRequested.connect(self.tabCloseRequested.emit)

        self.page_label = PdfImageLabel()
        self.page_label.wheelZoomRequested.connect(self.zoomByWheel.emit)
        self.page_label.wheelPageRequested.connect(self.pageByWheel.emit)

        self.scroll = PreviewScrollArea()
        self.scroll.setObjectName("previewScrollArea")
        self.scroll.zoomByWheel.connect(self.zoomByWheel.emit)
        self.scroll.pageByWheel.connect(self.pageByWheel.emit)
        # Empty state fills the available work area; real PDF pixmaps keep
        # their own logical size and therefore still scroll when needed.
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.page_label)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.WheelFocus)

        self.history_nav = QFrame(self.scroll.viewport())
        self.history_nav.setObjectName("historyNavOverlay")
        self.history_nav.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nav_layout = QHBoxLayout(self.history_nav)
        nav_layout.setContentsMargins(7, 5, 7, 5)
        nav_layout.setSpacing(6)
        self.edit_before_btn = QPushButton("← 편집 전")
        self.edit_after_btn = QPushButton("편집 후 →")
        self.edit_before_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_after_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_before_btn.clicked.connect(self.editBeforeRequested.emit)
        self.edit_after_btn.clicked.connect(self.editAfterRequested.emit)
        nav_layout.addWidget(self.edit_before_btn)
        nav_layout.addWidget(self.edit_after_btn)
        self.history_nav.adjustSize()
        self.history_nav.show()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.tabs)
        layout.addWidget(self.scroll, 1)
        self.set_empty()

    def _show_document_tab_menu(self, pos) -> None:
        index = self.tabs.tabAt(pos)
        if index < 0:
            return
        # The tab may overflow horizontally, but no part of its name is lost:
        # users can see the full path in the tooltip and copy it here.
        full_path = str(self.tabs.tabToolTip(index) or self.tabs.tabText(index))
        full_name = str(self.tabs.tabText(index))
        menu = QMenu(self.tabs)
        menu.setToolTipsVisible(True)
        name_action = menu.addAction("전체 파일명 복사")
        path_action = menu.addAction("전체 경로 복사")
        name_action.setToolTip(full_name)
        path_action.setToolTip(full_path)
        selected = menu.exec(self.tabs.mapToGlobal(pos))
        if selected is name_action:
            QApplication.clipboard().setText(full_name)
        elif selected is path_action:
            QApplication.clipboard().setText(full_path)

    def refresh_theme(self, _mode: str | None = None) -> None:
        self.tabs.update()
        self.scroll.viewport().update()
        self.page_label.update()
        self.history_nav.update()

    def resizeEvent(self, event):  # type: ignore[override]
        super().resizeEvent(event)
        self._position_history_nav()

    def _position_history_nav(self) -> None:
        try:
            self.history_nav.adjustSize()
            viewport = self.scroll.viewport()
            margin = 18
            x = max(margin, viewport.width() - self.history_nav.width() - margin)
            y = max(margin, viewport.height() - self.history_nav.height() - margin)
            self.history_nav.move(x, y)
            self.history_nav.raise_()
        except Exception:
            pass

    def set_history_nav_enabled(self, can_undo: bool, can_redo: bool) -> None:
        try:
            self.edit_before_btn.setEnabled(bool(can_undo))
            self.edit_after_btn.setEnabled(bool(can_redo))
            self.history_nav.setVisible(bool(can_undo or can_redo))
            self._position_history_nav()
        except Exception:
            pass

    def set_document_present(self, present: bool = True) -> None:
        """Switch between the stationary empty state and a real PDF viewport."""
        self.page_label._empty_surface = not bool(present)
        if hasattr(self.scroll, "set_empty_mode"):
            self.scroll.set_empty_mode(not bool(present))
        if present:
            # Release the empty work-area surface before a document placeholder
            # or rendered canvas establishes its own logical size.
            self.page_label.setMinimumSize(400, 300)
            self.page_label.setMaximumSize(16777215, 16777215)

    def set_empty(self) -> None:
        if hasattr(self.page_label, "clear_viewport_tile"):
            self.page_label.clear_viewport_tile()
        self.page_label.setPixmap(QPixmap())
        self.page_label.setText("PDF를 열어주세요.")
        # The initial no-document view is a stationary work-area state, not a
        # fake gray PDF page.  The scroll area fills the central workspace and
        # disables all scroll input until a real PDF becomes active.
        self.page_label.setMinimumSize(1, 1)
        self.page_label.setMaximumSize(16777215, 16777215)
        self.page_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.set_document_present(False)
        self.set_history_nav_enabled(False, False)
