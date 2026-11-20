"""Persistent workspace edges, even when every tab on a side is closed.

UI ownership: the rail owns its selectors only.  Page and inspector widgets
retain their existing styling and contents; document bytes are not involved.
"""
from __future__ import annotations

from ._imports import *


def build_panel_rail(window, side: str) -> QWidget:
    rail = QFrame(window)
    rail.setObjectName("workspacePanelRail")
    rail.setProperty("workspaceSide", side)
    rail.setFixedWidth(30)
    layout = QVBoxLayout(rail)
    layout.setContentsMargins(1, 4, 1, 4)
    layout.setSpacing(6)
    layout.addStretch(1)

    toggle = QToolButton(rail)
    toggle.setObjectName("workspacePanelToggle")
    toggle.setAccessibleName(f"{'왼쪽' if side == 'left' else '오른쪽'} 패널 접기/펼치기")
    toggle.setToolTip(f"{'왼쪽' if side == 'left' else '오른쪽'} 패널 접기/펼치기")
    toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    toggle.setFixedSize(26, 34)
    toggle.clicked.connect(lambda _checked=False, side=side: window.toggle_workspace_side(side))
    layout.addWidget(toggle)

    picker = QToolButton(rail)
    picker.setObjectName("workspacePanelPicker")
    picker.setAccessibleName(f"{'왼쪽' if side == 'left' else '오른쪽'} 패널 선택")
    picker.setToolTip("패널 추가·제거 (체크하여 표시/닫기)")
    picker.setText("+")
    picker.setFixedSize(26, 30)
    picker.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    picker.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(picker)
    menu.aboutToShow.connect(lambda side=side, menu=menu: window.populate_panel_menu(side, menu))
    picker.setMenu(menu)
    layout.addWidget(picker)
    layout.addStretch(1)
    if side == "left":
        window.left_panel_toggle = toggle
        window.left_panel_picker = picker
    else:
        window.right_panel_toggle = toggle
        window.right_panel_picker = picker
    return rail


__all__ = ["build_panel_rail"]
