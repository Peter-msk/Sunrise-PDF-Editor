"""Shared command-menu surface.

Menus are intentionally the only global command surface: page-context and
ribbon menus must remain visually consistent, while page, inspector and dialog
controls keep their own style ownership.
"""

MENU_QSS = r"""
QMenu { background: #FFFFFF; color: #263746; border: 1px solid #AEBBC6; border-radius: 5px; padding: 4px; font-size: 9.2pt; }
QMenu::item { padding: 6px 24px 6px 10px; border-radius: 4px; }
QMenu::item:selected { background: #2D7EAE; color: #FFFFFF; }
QMenu::item:disabled { color: #9AA6B2; }
QMenu::separator { height: 1px; background: #D7E0E7; margin: 4px 6px; }
"""

DARK_MENU_QSS = r"""
QMenu { background: #1F2935; color: #E8EEF4; border: 1px solid #3C5064; border-radius: 5px; padding: 4px; font-size: 9.2pt; }
QMenu::item { padding: 6px 24px 6px 10px; border-radius: 4px; }
QMenu::item:selected { background: #2D7EAE; color: #FFFFFF; }
QMenu::item:disabled { color: #5A6B7C; }
QMenu::separator { height: 1px; background: #2F3E4E; margin: 4px 6px; }
"""
