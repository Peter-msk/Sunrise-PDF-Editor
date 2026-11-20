RIBBON_QSS = r"""
QTabWidget#mainRibbon { background: #EAF0F5; border: 0; }
QTabWidget#mainRibbon::pane { border-top: 1px solid #C7D1DA; border-bottom: 1px solid #C7D1DA; background: #F7F9FB; margin: 0; padding: 0; }
QTabWidget#mainRibbon QTabBar::tab { background: #EAF0F5; color: #44596A; border: 0; border-right: 1px solid #D6DEE5; padding: 5px 12px; min-width: 48px; min-height: 24px; font-size: 9.2pt; font-weight: 500; }
QTabWidget#mainRibbon QTabBar::tab:selected { background: #FFFFFF; color: #174F78; border-top: 2px solid #1F6F9F; font-weight: 600; }
QTabWidget#mainRibbon QTabBar::tab:focus { background: #E4F1F9; color: #174F78; border-bottom: 2px solid #1F6F9F; }
QTabWidget#mainRibbon QTabBar::tab:hover:!selected { background: #F4F8FB; color: #174F78; }
QScrollArea#ribbonCommandScroll, QWidget#ribbonCommandSurface { background: #F7F9FB; border: 0; }
QFrame#ribbonGroup { background: #FFFFFF; border: 1px solid #D3DCE4; border-radius: 6px; }
QFrame#ribbonGroup[groupTone="1"] { background: #FBFCFD; border-color: #C8D4DD; }
QFrame#ribbonGroupBody { background: transparent; border: 0; }
QLabel#ribbonGroupTitle { color: #546878; background: #EDF3F7; border-top: 1px solid #DCE3E9; border-bottom-left-radius: 5px; border-bottom-right-radius: 5px; font-size: 8.4pt; font-weight: 600; padding: 2px 6px; }
QToolButton[cmdButton="1"] { border: 1px solid transparent; border-radius: 6px; padding: 3px 4px; background: #FFFFFF; color: #31495B; font-size: 8.6pt; font-weight: 500; }
QToolButton[cmdButton="1"]:hover { border-color: #8EB5CF; background: #EAF4FA; color: #174F78; }
QToolButton[cmdButton="1"]:pressed, QToolButton[cmdButton="1"]:checked { border-color: #6C9FBE; background: #D8EAF5; color: #123F60; }
QToolButton[cmdButton="1"]:focus { border: 2px solid #1F6F9F; padding: 2px 3px; background: #F2F8FC; }
QToolButton[cmdButton="1"]:disabled { background: #F7F9FB; border-color: transparent; color: #9AA6B2; }
QScrollArea#ribbonCommandScroll QScrollBar:horizontal { height: 8px; background: #EDF2F6; }
QScrollArea#ribbonCommandScroll QScrollBar::handle:horizontal { background: #AAB7C2; min-width: 36px; border-radius: 3px; }
"""

DARK_RIBBON_QSS = r"""
QTabWidget#mainRibbon { background: #182029; border: 0; }
QTabWidget#mainRibbon::pane { border-top: 1px solid #2E3D4D; border-bottom: 1px solid #2E3D4D; background: #151C24; margin: 0; padding: 0; }
QTabWidget#mainRibbon QTabBar::tab { background: #182029; color: #A6B8CA; border: 0; border-right: 1px solid #263240; padding: 5px 12px; min-width: 48px; min-height: 24px; font-size: 9.2pt; font-weight: 500; }
QTabWidget#mainRibbon QTabBar::tab:selected { background: #1E2834; color: #7CC8F5; border-top: 2px solid #4CA6D8; font-weight: 600; }
QTabWidget#mainRibbon QTabBar::tab:focus { background: #223242; color: #8BD0F8; border-bottom: 2px solid #4CA6D8; }
QTabWidget#mainRibbon QTabBar::tab:hover:!selected { background: #1D2631; color: #E8EEF4; }
QScrollArea#ribbonCommandScroll, QWidget#ribbonCommandSurface { background: #151C24; border: 0; }
QFrame#ribbonGroup { background: #1B232D; border: 1px solid #2D3C4B; border-radius: 6px; }
QFrame#ribbonGroup[groupTone="1"] { background: #1E2732; border-color: #324253; }
QFrame#ribbonGroupBody { background: transparent; border: 0; }
QLabel#ribbonGroupTitle { color: #A5B7C9; background: #212B37; border-top: 1px solid #2B3948; border-bottom-left-radius: 5px; border-bottom-right-radius: 5px; font-size: 8.4pt; font-weight: 600; padding: 2px 6px; }
QToolButton[cmdButton="1"] { border: 1px solid transparent; border-radius: 6px; padding: 3px 4px; background: #1B232D; color: #E8EEF4; font-size: 8.6pt; font-weight: 500; }
QToolButton[cmdButton="1"]:hover { border-color: #467899; background: #253646; color: #FFFFFF; }
QToolButton[cmdButton="1"]:pressed, QToolButton[cmdButton="1"]:checked { border-color: #4CA6D8; background: #1E3E57; color: #FFFFFF; }
QToolButton[cmdButton="1"]:focus { border: 2px solid #4CA6D8; padding: 2px 3px; background: #223242; }
QToolButton[cmdButton="1"]:disabled { background: #171E26; border-color: transparent; color: #5A6B7C; }
QScrollArea#ribbonCommandScroll QScrollBar:horizontal { height: 8px; background: #171E26; }
QScrollArea#ribbonCommandScroll QScrollBar::handle:horizontal { background: #3D4E60; min-width: 36px; border-radius: 3px; }
"""
