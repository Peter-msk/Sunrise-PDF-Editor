WORKSPACE_SHELL_QSS = r"""
QTabWidget#leftNavigationTabs QTabBar::close-button { subcontrol-position: right; }

QSplitter#mainWorkspace::handle { background: #D8E0E7; }
QSplitter#mainWorkspace::handle:horizontal { width: 4px; }
QSplitter#mainWorkspace::handle:hover { background: #79A9C8; }
QTabWidget#leftNavigationTabs { background: #F2F5F8; }
QTabWidget#leftNavigationTabs::pane { border: 1px solid #C7D1DA; background: #FFFFFF; }
QTabWidget#leftNavigationTabs QTabBar::tab { background: #EAF0F5; color: #566B7C; border: 0; border-right: 1px solid #CFD8E0; padding: 6px 11px; min-height: 24px; font-size: 9.1pt; font-weight: 500; }
QTabWidget#leftNavigationTabs QTabBar::tab:selected { color: #174F78; background: #FFFFFF; border-top: 2px solid #1F6F9F; font-weight: 600; }
QTabWidget#leftNavigationTabs QTabBar::tab:hover:!selected { background: #F4F8FB; color: #174F78; }
QTabWidget#leftNavigationTabs QLabel { color: #263746; }
QTabWidget#leftNavigationTabs QPushButton { background: #FFFFFF; color: #31495B; border: 1px solid #BCC8D2; border-radius: 4px; min-height: 26px; padding: 2px 8px; font-size: 9.0pt; }
QTabWidget#leftNavigationTabs QPushButton:hover { background: #EAF4FA; border-color: #8EB5CF; color: #174F78; }
QTabWidget#leftNavigationTabs QPushButton:disabled { background: #F4F6F8; color: #9AA6B2; border-color: #D6DEE5; }
QTabWidget#leftNavigationTabs QTreeWidget, QTabWidget#leftNavigationTabs QTableWidget, QTabWidget#leftNavigationTabs QListWidget {
    background: #FFFFFF; color: #263746; border: 1px solid #D6DEE5; border-radius: 4px;
    selection-background-color: #DCEAF5; selection-color: #183E59;
}
QTabWidget#leftNavigationTabs QHeaderView::section {
    background: #EEF3F7; color: #526879; border: 0;
    border-right: 1px solid #D5DDE4; border-bottom: 1px solid #D5DDE4; padding: 4px 6px; font-weight: 600;
}
QTabBar#documentTabBar { background: #EAF0F5; }
QTabBar#documentTabBar::tab {
    padding: 6px 12px; min-width: 120px;
    border: 0; border-right: 1px solid #CFD8E0;
    background: #EEF3F7; color: #566B7C; font-size: 9.2pt;
}
QTabBar#documentTabBar::tab:selected {
    background: #FFFFFF; color: #174F78; font-weight: 600;
    border-top: 2px solid #1F6F9F;
}
QTabBar#documentTabBar::tab:hover:!selected { background: #F5F9FC; color: #174F78; }
QTabBar#documentTabBar::close-button { subcontrol-position: right; }
QScrollArea#previewScrollArea { background-color: #D9E0E6; border: 0; }
QFrame#historyNavOverlay {
    background: rgba(255, 255, 255, 238);
    border: 1px solid rgba(117, 162, 190, 230);
    border-radius: 8px;
}
QFrame#historyNavOverlay QPushButton {
    background: #FFFFFF; color: #26485F; border: 1px solid #9ABBD0;
    border-radius: 5px; padding: 4px 10px; font-weight: 600; min-height: 24px;
}
QFrame#historyNavOverlay QPushButton:hover { background: #EAF4FA; }
QFrame#historyNavOverlay QPushButton:disabled { color: #9AA8B4; border-color: #BAC8D6; background: #EDF3F8; }

QFrame#workspacePanelRail { background: #E7EEF5; border-left: 1px solid #C4D0DD; border-right: 1px solid #C4D0DD; }
QToolButton#workspacePanelToggle, QToolButton#workspacePanelPicker { background: #FFFFFF; border: 1px solid #B0C5D7; border-radius: 4px; color: #174F78; font-size: 11pt; font-weight: 700; padding: 0; }
QToolButton#workspacePanelToggle:hover, QToolButton#workspacePanelPicker:hover { background: #D8ECFA; border-color: #1F6F9F; }
QToolButton#workspacePanelToggle:focus, QToolButton#workspacePanelPicker:focus { border: 2px solid #1F6F9F; }
"""

DARK_WORKSPACE_SHELL_QSS = r"""
QTabWidget#leftNavigationTabs QTabBar::close-button { subcontrol-position: right; }

QTabWidget#leftNavigationTabs QTabBar::close-button { subcontrol-position: right; }

QSplitter#mainWorkspace::handle { background: #263240; }
QSplitter#mainWorkspace::handle:horizontal { width: 4px; }
QSplitter#mainWorkspace::handle:hover { background: #4CA6D8; }
QTabWidget#leftNavigationTabs { background: #131920; }
QTabWidget#leftNavigationTabs::pane { border: 1px solid #2D3C4B; background: #1B232D; }
QTabWidget#leftNavigationTabs QTabBar::tab { background: #182029; color: #A6B8CA; border: 0; border-right: 1px solid #263240; padding: 6px 11px; min-height: 24px; font-size: 9.1pt; font-weight: 500; }
QTabWidget#leftNavigationTabs QTabBar::tab:selected { color: #7CC8F5; background: #1B232D; border-top: 2px solid #4CA6D8; font-weight: 600; }
QTabWidget#leftNavigationTabs QTabBar::tab:hover:!selected { background: #1E2834; color: #E8EEF4; }
QTabWidget#leftNavigationTabs QLabel { color: #E8EEF4; }
QTabWidget#leftNavigationTabs QPushButton { background: #222C38; color: #E8EEF4; border: 1px solid #38495A; border-radius: 4px; min-height: 26px; padding: 2px 8px; font-size: 9.0pt; }
QTabWidget#leftNavigationTabs QPushButton:hover { background: #2B3B4C; border-color: #4CA6D8; color: #FFFFFF; }
QTabWidget#leftNavigationTabs QPushButton:disabled { background: #171E26; color: #5A6B7C; border-color: #263240; }
QTabWidget#leftNavigationTabs QTreeWidget, QTabWidget#leftNavigationTabs QTableWidget, QTabWidget#leftNavigationTabs QListWidget {
    background: #1B232D; color: #E8EEF4; border: 1px solid #2D3C4B; border-radius: 4px;
    selection-background-color: #244862; selection-color: #FFFFFF;
    alternate-background-color: #1F2935;
}
QTabWidget#leftNavigationTabs QHeaderView::section {
    background: #222C38; color: #B4C4D4; border: 0;
    border-right: 1px solid #2E3D4D; border-bottom: 1px solid #2E3D4D; padding: 4px 6px; font-weight: 600;
}
QTabBar#documentTabBar { background: #171E26; }
QTabBar#documentTabBar::tab {
    padding: 6px 12px; min-width: 120px;
    border: 0; border-right: 1px solid #263240;
    background: #1B232D; color: #9FB0C2; font-size: 9.2pt;
}
QTabBar#documentTabBar::tab:selected {
    background: #232F3D; color: #7CC8F5; font-weight: 600;
    border-top: 2px solid #4CA6D8;
}
QTabBar#documentTabBar::tab:hover:!selected { background: #1F2A36; color: #E8EEF4; }
QTabBar#documentTabBar::close-button { subcontrol-position: right; }
QScrollArea#previewScrollArea { background-color: #0F141A; border: 0; }
QFrame#historyNavOverlay {
    background: rgba(27, 35, 45, 240);
    border: 1px solid #3C556E;
    border-radius: 8px;
}
QFrame#historyNavOverlay QPushButton {
    background: #24303E; color: #E8EEF4; border: 1px solid #45617C;
    border-radius: 5px; padding: 4px 10px; font-weight: 600; min-height: 24px;
}
QFrame#historyNavOverlay QPushButton:hover { background: #2D3E50; border-color: #4CA6D8; }
QFrame#historyNavOverlay QPushButton:disabled { color: #5A6B7C; border-color: #2A3746; background: #182029; }

QFrame#workspacePanelRail { background: #202B36; border-left: 1px solid #3A5062; border-right: 1px solid #3A5062; }
QToolButton#workspacePanelToggle, QToolButton#workspacePanelPicker { background: #293A4A; border: 1px solid #506E85; border-radius: 4px; color: #E5F4FF; font-size: 11pt; font-weight: 700; padding: 0; }
QToolButton#workspacePanelToggle:hover, QToolButton#workspacePanelPicker:hover { background: #31536C; border-color: #70BDEB; }
QToolButton#workspacePanelToggle:focus, QToolButton#workspacePanelPicker:focus { border: 2px solid #70BDEB; }
"""
