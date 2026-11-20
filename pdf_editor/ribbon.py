from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QStyle, QStyleOptionToolButton

from .common import *
from .ui.theme import THEME_TOKENS


@dataclass(frozen=True)
class RibbonGroup:
    title: str
    actions: list[QAction]
    columns: int = 0


@dataclass(frozen=True)
class RibbonTabSpec:
    title: str
    groups: list[RibbonGroup]


class RibbonCommandButton(QToolButton):
    """QAction-backed ribbon command with deterministic multiline painting.

    Native QToolButton styles may elide TextUnderIcon labels into a single line,
    especially on Korean Windows and at 125-150% display scaling.  This button
    still uses the original QAction through setDefaultAction(), but paints its
    complete pre-wrapped label itself so no command name is replaced by "...".
    """

    ICON_TOP = 6
    ICON_BOX = 20
    TEXT_TOP = 30
    TEXT_SIDE_MARGIN = 4
    TEXT_BOTTOM_MARGIN = 2

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        try:
            self._paint_ribbon_command(painter)
        finally:
            # This widget can be rendered into an off-screen QImage by the
            # Windows release gate.  Leaving the widget painter active until
            # Python's eventual destruction can crash Qt with
            # "Cannot destroy paint device that is being painted".
            if painter.isActive():
                painter.end()

    def _paint_ribbon_command(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # TextAntialiasing is explicit because the Windows packaged Fusion
        # style can otherwise inherit a low-contrast raster mode from the
        # surrounding ribbon surface.  The release gate renders this widget
        # into a QImage at several DPI/font combinations.
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        action_icon = QIcon(option.icon)
        # QToolButton may transiently restore QAction.text() while QAction state
        # changes. Always paint the pre-wrapped full label cached by RibbonBar.
        display_text = str(getattr(self, "_sunrise_display_text", self.text()) or "")

        # Let the active Qt style/QSS draw only the button state.  Isolate the
        # style painter because Windows styles are free to alter clipping/pen
        # state internally; leaking that state can clip the label region.
        option.text = ""
        option.icon = QIcon()
        option.toolButtonStyle = Qt.ToolButtonStyle.ToolButtonIconOnly
        painter.save()
        try:
            self.style().drawComplexControl(
                QStyle.ComplexControl.CC_ToolButton,
                option,
                painter,
                self,
            )
        finally:
            painter.restore()

        icon_size = self.iconSize()
        icon_rect = QRect(
            max(0, (self.width() - icon_size.width()) // 2),
            self.ICON_TOP,
            icon_size.width(),
            icon_size.height(),
        )
        if not action_icon.isNull():
            if not self.isEnabled():
                icon_mode = QIcon.Mode.Disabled
            elif self.underMouse():
                icon_mode = QIcon.Mode.Active
            else:
                icon_mode = QIcon.Mode.Normal
            icon_state = QIcon.State.On if self.isChecked() else QIcon.State.Off
            action_icon.paint(
                painter,
                icon_rect,
                Qt.AlignmentFlag.AlignCenter,
                icon_mode,
                icon_state,
            )

        text_rect = QRect(
            self.TEXT_SIDE_MARGIN,
            self.TEXT_TOP,
            max(1, self.width() - self.TEXT_SIDE_MARGIN * 2),
            max(1, self.height() - self.TEXT_TOP - self.TEXT_BOTTOM_MARGIN),
        )
        # Custom-painted text uses the active Sunrise theme tokens directly so
        # labels remain crisp in both Light and Dark modes at 100/125/150% DPI.
        if not self.isEnabled():
            text_color = QColor(THEME_TOKENS["disabled"])
        elif self.isChecked() or self.isDown() or self.underMouse():
            text_color = QColor(THEME_TOKENS["primary"])
        else:
            text_color = QColor(THEME_TOKENS["text"])
        painter.setPen(text_color)
        text_font = QFont(self.font())
        if text_font.pointSizeF() <= 0 or text_font.pointSizeF() > 8.8:
            text_font.setPointSizeF(8.3)
        text_font.setWeight(QFont.Weight.Medium)
        text_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        painter.setFont(text_font)
        painter.drawText(
            text_rect,
            int(
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop
                | Qt.TextFlag.TextWordWrap
                | Qt.TextFlag.TextDontClip
            ),
            display_text,
        )

        if self.isCheckable() and self.isChecked():
            painter.fillRect(QRect(9, self.height() - 4, max(1, self.width() - 18), 2), QColor(THEME_TOKENS["primary"]))


class RibbonBar(QTabWidget):
    """Readable Professional Blue Light/Dark ribbon that keeps each QAction as the single source.

    Every command remains the original QAction; only its visual presentation is
    specialized for a readable Korean Windows ribbon.

    Complete command labels are rendered on up to three explicit lines.  The
    ribbon fits inside the default 1440px window without horizontal scrolling.
    """

    TAB_BAR_HEIGHT = 34
    RIBBON_TOTAL_HEIGHT = 150
    COMMAND_AREA_HEIGHT = 116
    GROUP_HEIGHT = 102
    GROUP_TITLE_HEIGHT = 20
    GROUP_BODY_HEIGHT = 82
    BUTTON_WIDTH = 72
    BUTTON_MAX_WIDTH = 108
    BUTTON_HEIGHT = 76
    BUTTON_TEXT_MAX_WIDTH = 68
    BUTTON_TEXT_MAX_LINES = 3
    ICON_SIZE = QSize(20, 20)

    def __init__(self, tabs: list[RibbonTabSpec], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tabs = tabs
        self._command_buttons: list[RibbonCommandButton] = []
        self.setObjectName("mainRibbon")
        self.setTabPosition(QTabWidget.TabPosition.North)
        self.setDocumentMode(True)
        self.setMovable(False)
        self.setUsesScrollButtons(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.RIBBON_TOTAL_HEIGHT)
        self.tabBar().setFixedHeight(self.TAB_BAR_HEIGHT)
        self.tabBar().setExpanding(False)
        for tab in self.tabs:
            self.addTab(self._make_tab_page(tab), tab.title)

    def refresh_theme(self, _mode: str | None = None) -> None:
        for btn in self._command_buttons:
            btn.update()
        self.update()

    def _make_tab_page(self, tab: RibbonTabSpec) -> QWidget:
        container = QWidget()
        container.setObjectName("ribbonTabPage")
        container.setFixedHeight(self.COMMAND_AREA_HEIGHT)
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setObjectName("ribbonCommandScroll")
        scroll.setWidgetResizable(False)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setFixedHeight(self.COMMAND_AREA_HEIGHT)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        page = QWidget()
        page.setObjectName("ribbonCommandSurface")
        page.setFixedHeight(self.COMMAND_AREA_HEIGHT)
        layout = QHBoxLayout(page)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        group_widgets: list[QWidget] = []
        for index, group in enumerate(tab.groups):
            widget = self._make_group(group, index)
            group_widgets.append(widget)
            layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop)

        total_width = 12 + sum(
            max(w.sizeHint().width(), w.minimumSizeHint().width(), w.width())
            for w in group_widgets
        ) + max(0, len(group_widgets) - 1) * layout.spacing()
        page.setFixedSize(QSize(max(total_width, 1), self.COMMAND_AREA_HEIGHT))
        scroll.setWidget(page)
        outer.addWidget(scroll)
        return container

    def _make_group(self, group: RibbonGroup, index: int) -> QFrame:
        frame = QFrame()
        frame.setObjectName("ribbonGroup")
        frame.setProperty("groupTone", str(index % 2))
        frame.setFixedHeight(self.GROUP_HEIGHT)
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(3, 0, 3, 0)
        outer.setSpacing(0)

        body = QFrame()
        body.setObjectName("ribbonGroupBody")
        body.setFixedHeight(self.GROUP_BODY_HEIGHT)
        row = QHBoxLayout(body)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        button_widths: list[int] = []
        for action in group.actions:
            button = RibbonCommandButton()
            button.setProperty("cmdButton", "1")
            button.setDefaultAction(action)
            # Keep this semantic style contract for accessibility and tests;
            # RibbonCommandButton paints the complete multiline label itself.
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(self.ICON_SIZE)
            display_text, button_width = self._command_layout(button, action.text())
            button.setFixedSize(button_width, self.BUTTON_HEIGHT)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setText(display_text)
            button.setProperty("actionText", action.text())
            button.setProperty("fullActionText", action.text())
            button.setAccessibleName(action.text())
            shortcut = action.shortcut().toString()
            button.setToolTip(f"{action.text()} ({shortcut})" if shortcut else action.text())
            button_widths.append(button_width)
            self._command_buttons.append(button)

            button._sunrise_action_text = str(action.text())
            button._sunrise_display_text = str(display_text)
            button._sunrise_display_width = int(button_width)
            button._sunrise_shortcut_text = str(shortcut)
            try:
                button._sunrise_icon_cache_key = int(action.icon().cacheKey())
            except Exception:
                button._sunrise_icon_cache_key = -1

            def _sync_button_from_action(b=button, a=action):
                enabled = bool(a.isEnabled())
                if b.isEnabled() != enabled:
                    b.setEnabled(enabled)

                checked = bool(a.isChecked()) if a.isCheckable() else False
                if b.isCheckable() != bool(a.isCheckable()):
                    b.setCheckable(bool(a.isCheckable()))
                if b.isCheckable() and b.isChecked() != checked:
                    b.setChecked(checked)

                try:
                    icon_key = int(a.icon().cacheKey())
                except Exception:
                    icon_key = -1
                if int(getattr(b, "_sunrise_icon_cache_key", -2)) != icon_key:
                    b.setIcon(a.icon())
                    b._sunrise_icon_cache_key = icon_key

                current_text = str(a.text())
                seq = str(a.shortcut().toString())
                text_changed = str(getattr(b, "_sunrise_action_text", "")) != current_text
                shortcut_changed = str(getattr(b, "_sunrise_shortcut_text", "")) != seq
                if text_changed:
                    display, width = self._command_layout(b, current_text)
                    b._sunrise_display_text = str(display)
                    b._sunrise_display_width = int(width)
                    b.setProperty("actionText", current_text)
                    b.setProperty("fullActionText", current_text)
                    b.setAccessibleName(current_text)
                    b._sunrise_action_text = current_text

                expected_display = str(getattr(b, "_sunrise_display_text", current_text))
                expected_width = int(getattr(b, "_sunrise_display_width", b.width()))
                if b.text() != expected_display:
                    b.setText(expected_display)
                if b.width() != expected_width:
                    b.setFixedWidth(expected_width)

                if text_changed or shortcut_changed:
                    tooltip = f"{current_text} ({seq})" if seq else current_text
                    if b.toolTip() != tooltip:
                        b.setToolTip(tooltip)
                    b._sunrise_shortcut_text = seq
                b.update()

            action.changed.connect(_sync_button_from_action)
            row.addWidget(button)

        title = QLabel(group.title)
        title.setObjectName("ribbonGroupTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        title.setFixedHeight(self.GROUP_TITLE_HEIGHT)

        width = max(78, sum(button_widths) + max(0, len(button_widths) - 1) * 2 + 10)
        frame.setFixedWidth(width)
        body.setFixedWidth(width - 6)
        title.setFixedWidth(width - 6)
        outer.addWidget(body)
        outer.addWidget(title)
        return frame

    def _command_layout(self, button: QToolButton, text: str) -> tuple[str, int]:
        """Return complete wrapped text and a width that prevents Qt elision."""
        value = " ".join(str(text or "").split())
        if not value:
            return "", self.BUTTON_WIDTH

        metrics = QFontMetrics(button.font())
        target = self.BUTTON_TEXT_MAX_WIDTH
        lines = self._wrap_by_pixels(value, metrics, target)
        while len(lines) > self.BUTTON_TEXT_MAX_LINES and target < self.BUTTON_MAX_WIDTH - 14:
            target += 6
            lines = self._wrap_by_pixels(value, metrics, target)

        if len(lines) > self.BUTTON_TEXT_MAX_LINES:
            lines = self._balanced_chunks(value, self.BUTTON_TEXT_MAX_LINES)

        content_width = max((metrics.horizontalAdvance(line) for line in lines), default=0)
        width = max(self.BUTTON_WIDTH, min(self.BUTTON_MAX_WIDTH, content_width + 14))
        return "\n".join(lines), width

    @staticmethod
    def _wrap_by_pixels(text: str, metrics: QFontMetrics, max_width: int) -> list[str]:
        lines: list[str] = []
        remaining = text.strip()
        while remaining:
            if metrics.horizontalAdvance(remaining) <= max_width:
                lines.append(remaining)
                break

            best = 0
            last_space = -1
            for index, char in enumerate(remaining, start=1):
                candidate = remaining[:index]
                if metrics.horizontalAdvance(candidate) > max_width:
                    break
                best = index
                if char.isspace():
                    last_space = index

            if best <= 0:
                best = 1
            cut = last_space if last_space > 0 else best
            line = remaining[:cut].strip()
            if not line:
                line = remaining[:best]
                cut = best
            lines.append(line)
            remaining = remaining[cut:].strip()
        return lines

    @staticmethod
    def _balanced_chunks(text: str, line_count: int) -> list[str]:
        compact = text.strip()
        if not compact or line_count <= 1:
            return [compact]
        size = max(1, (len(compact) + line_count - 1) // line_count)
        return [
            compact[index:index + size].strip()
            for index in range(0, len(compact), size)
            if compact[index:index + size].strip()
        ]
