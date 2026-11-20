from __future__ import annotations

"""Shared shell widgets and stable presentation exports.

PDF mutation and long-running work remain in the feature and worker layers.
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .layer_panel import LayerPanel
from .page_list import ResponsivePageList
from .pdf_viewer import PdfViewer
from .sidebar_panels import (
    AttachmentsPanel,
    BookmarksPanel,
    CommentsPanel,
    HistoryPanel,
    LinkPanel,
    RecentFilesPanel,
    SearchResultsPanel,
)


class QuickToolsPanel(QWidget):
    """Persistent right-side launcher for frequent PDF editing workflows.

    The panel reuses the existing QAction objects. This keeps shortcuts,
    enabled/check states and callbacks synchronized with the ribbon without
    creating duplicate command implementations.
    """

    def __init__(
        self,
        sections: list[tuple[str, list[QAction]]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("quickToolsPanel")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setObjectName("quickToolsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("quickToolsContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(9)

        heading = QLabel("빠른 작업")
        heading.setObjectName("quickToolsHeading")
        layout.addWidget(heading)

        guide = QLabel(
            "자주 사용하는 삽입·수정·검토 기능을 바로 실행합니다. "
            "버튼 상태는 상단 리본과 동일하게 동기화됩니다."
        )
        guide.setObjectName("quickToolsGuide")
        guide.setWordWrap(True)
        layout.addWidget(guide)

        for title, actions in sections:
            section = QFrame()
            section.setObjectName("quickToolsSection")
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(8, 8, 8, 8)
            section_layout.setSpacing(5)

            label = QLabel(title)
            label.setObjectName("quickToolsSectionTitle")
            section_layout.addWidget(label)

            for action in actions:
                button = QToolButton()
                button.setProperty("quickAction", True)
                button.setDefaultAction(action)
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                button.setIconSize(QSize(18, 18))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                button.setMinimumHeight(34)
                section_layout.addWidget(button)

            layout.addWidget(section)

        layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll)

    def refresh_theme(self, _mode: str | None = None) -> None:
        self.update()


__all__ = [
    "ResponsivePageList",
    "PdfViewer",
    "LayerPanel",
    "BookmarksPanel",
    "CommentsPanel",
    "AttachmentsPanel",
    "SearchResultsPanel",
    "LinkPanel",
    "RecentFilesPanel",
    "HistoryPanel",
    "QuickToolsPanel",
]
