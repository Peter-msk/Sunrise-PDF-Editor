from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QFontMetrics
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from ..common_resources import make_qtawesome_icon
from .theme import get_current_theme_mode


class _ElidingDocumentTitle(QLabel):
    """Fit long document names to the remaining command-bar width."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_title = text
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)

    def set_full_title(self, title: str) -> None:
        self._full_title = str(title)
        self.setToolTip(self._full_title)
        self._refresh_elision()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._refresh_elision()

    def _refresh_elision(self) -> None:
        usable = max(0, self.contentsRect().width() - 8)
        visible = QFontMetrics(self.font()).elidedText(
            self._full_title, Qt.TextElideMode.ElideMiddle, usable
        )
        if visible != self.text():
            self.setText(visible)


class BackendStatusBadge(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("backendStatusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_backend("", "렌더 대기")
        self.setToolTip("온맵 렌더 백엔드 상태")

    def set_backend(self, backend: str, text: str | None = None) -> None:
        backend = str(backend or "").strip().lower()
        self.setProperty("backend", backend)
        labels = {
            "inprocess": "내부 렌더 (Core)",
            "outprocess": "격리 렌더 (Host)",
            "error": "렌더 오류",
        }
        self.setText(text or labels.get(backend, "렌더 대기"))
        self.style().unpolish(self)
        self.style().polish(self)


class WorkspaceCommandBar(QFrame):
    """Always-visible title, grouped quick-command strip, and theme/ribbon controls above the ribbon."""

    def __init__(self, actions: list[QAction], ribbon_action: QAction, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("workspaceCommandBar")
        self.setFixedHeight(46)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(4)

        brand_box = QWidget(self)
        brand_layout = QVBoxLayout(brand_box)
        brand_layout.setContentsMargins(2, 1, 8, 1)
        brand_layout.setSpacing(0)
        brand_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        brand = QLabel("SUNRISE")
        brand.setObjectName("workspaceProductMark")
        brand.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        submark = QLabel("PDF EDITOR")
        submark.setObjectName("workspaceProductSubmark")
        submark.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        brand_layout.addWidget(brand)
        brand_layout.addWidget(submark)
        layout.addWidget(brand_box, 0, Qt.AlignmentFlag.AlignVCenter)

        group_breaks = {1, 3, 5, 9}
        for idx, action in enumerate(actions):
            if action is None:
                continue
            button = QToolButton(self)
            button.setProperty("quickCommand", "1")
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(18, 18))
            button.setFixedSize(30, 30)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            shortcut = action.shortcut().toString()
            button.setToolTip(f"{action.text()} ({shortcut})" if shortcut else action.text())
            layout.addWidget(button, 0)
            if idx in group_breaks and idx + 1 < len(actions):
                div = QFrame(self)
                div.setObjectName("commandBarDivider")
                div.setFrameShape(QFrame.Shape.VLine)
                div.setFixedWidth(1)
                div.setFixedHeight(22)
                layout.addWidget(div, 0)

        separator = QFrame(self)
        separator.setObjectName("commandBarDivider")
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setFixedWidth(1)
        separator.setFixedHeight(24)
        layout.addWidget(separator, 0)

        title_box = QWidget(self)
        title_layout = QHBoxLayout(title_box)
        title_layout.setContentsMargins(6, 0, 4, 0)
        title_layout.setSpacing(0)
        self.document_title = _ElidingDocumentTitle("문서를 열어 시작하세요")
        self.document_title.setObjectName("workspaceDocumentTitle")
        self.document_meta = QLabel("")
        self.document_meta.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.document_meta.setObjectName("workspaceDocumentMeta")
        title_layout.addWidget(self.document_title, 1)
        title_layout.addWidget(self.document_meta, 0)
        title_box.setMinimumWidth(0)
        title_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(title_box, 1)

        self.secure_badge = QLabel("보안 문서", self)
        self.secure_badge.setObjectName("secureDocumentBadge")
        self.secure_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.secure_badge.setVisible(False)
        self.secure_badge.setToolTip("시큐어디스크 직접 읽기 문서")
        layout.addWidget(self.secure_badge, 0)

        self.backend_badge = BackendStatusBadge(self)
        layout.addWidget(self.backend_badge, 0)

        self.theme_button = QToolButton(self)
        self.theme_button.setObjectName("workspaceThemeToggle")
        self.theme_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.theme_button.setIconSize(QSize(16, 16))
        self.theme_button.setMinimumHeight(30)
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        theme_action = getattr(parent, "theme_toggle_action", None)
        if isinstance(theme_action, QAction):
            self.theme_button.setDefaultAction(theme_action)
        layout.addWidget(self.theme_button, 0)

        self.ribbon_button = QToolButton(self)
        self.ribbon_button.setObjectName("workspaceRibbonToggle")
        self.ribbon_button.setDefaultAction(ribbon_action)
        self.ribbon_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.ribbon_button.setIconSize(QSize(16, 16))
        self.ribbon_button.setMinimumHeight(30)
        self.ribbon_button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.ribbon_button, 0)

        self.refresh_theme(get_current_theme_mode())

    def refresh_theme(self, mode: str | None = None) -> None:
        active_mode = str(mode or get_current_theme_mode()).strip().lower()
        is_dark = active_mode == "dark"
        label = "다크 모드" if is_dark else "라이트 모드"
        tooltip = "라이트/다크 모드 전환 (Ctrl+Shift+L)"
        icon_name = "fa5s.moon" if is_dark else "fa5s.sun"
        icon = make_qtawesome_icon(icon_name, theme_mode=active_mode)
        action = self.theme_button.defaultAction()
        if action is not None:
            action._sunrise_icon_name = icon_name
            action.setIcon(icon)
            action.setText(label)
            action.setToolTip(tooltip)
        self.theme_button.setIcon(icon)
        self.theme_button.setText(label)
        self.theme_button.setToolTip(tooltip)
        self.backend_badge.style().unpolish(self.backend_badge)
        self.backend_badge.style().polish(self.backend_badge)

    def set_document(self, file_name: str = "", *, page_count: int = 0, dirty: bool = False, secure: bool = False) -> None:
        self.secure_badge.setVisible(bool(secure))
        if not file_name:
            self.document_title.set_full_title("문서를 열어 시작하세요")
            self.document_meta.setText("")
            return
        self.document_title.set_full_title(("● " if dirty else "") + str(file_name))
        flags = [f"{int(page_count)}쪽"] if page_count else []
        if secure:
            flags.append("보안 저장소")
        self.document_meta.setText("  ·  " + " · ".join(flags) if flags else "")

    def set_backend_status(self, backend: str, payload: dict | None = None) -> None:
        payload = dict(payload or {})
        reason = str(payload.get("reason", "") or "")
        self.backend_badge.set_backend(backend)
        if reason:
            self.backend_badge.setToolTip(f"온맵 렌더 백엔드: {backend}\n선택 사유: {reason}")
