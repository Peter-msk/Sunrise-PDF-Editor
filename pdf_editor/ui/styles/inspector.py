INSPECTOR_QSS = r"""
QTabWidget#rightInspectorTabs QTabBar::close-button { subcontrol-position: right; }

QTabWidget#rightInspectorTabs { background: #F2F5F8; }
QTabWidget#rightInspectorTabs::pane { border: 1px solid #C7D1DA; background: #FFFFFF; }
QTabWidget#rightInspectorTabs QTabBar::tab { background: #EAF0F5; color: #566B7C; border: 0; border-right: 1px solid #CFD8E0; padding: 5px 9px; min-height: 24px; font-size: 9.1pt; font-weight: 500; }
QTabWidget#rightInspectorTabs QTabBar::tab:selected { color: #174F78; background: #FFFFFF; border-top: 2px solid #1F6F9F; font-weight: 600; }
QTabWidget#rightInspectorTabs QTabBar::tab:focus { background: #E4F1F9; color: #174F78; border-bottom: 2px solid #1F6F9F; }
QTabWidget#rightInspectorTabs QTabBar::tab:hover:!selected { background: #F4F8FB; color: #174F78; }
QWidget#inspectorPanelSurface { background: #FFFFFF; }
QLabel#inspectorSectionSummary, QLabel#historyPanelTitle { color: #263746; font-weight: 600; padding: 3px; font-size: 9.2pt; }
QTreeWidget#layerTree, QPlainTextEdit#documentProperties { background: #FFFFFF; color: #263746; border: 0; selection-background-color: #DCEAF5; selection-color: #183E59; alternate-background-color: #F7FAFC; }
QPlainTextEdit#documentProperties { padding: 7px; font-size: 9.2pt; }
QTabWidget#rightInspectorTabs QLabel, QTabWidget#rightInspectorTabs QGroupBox { color: #263746; }
QTabWidget#rightInspectorTabs QLineEdit, QTabWidget#rightInspectorTabs QSpinBox,
QTabWidget#rightInspectorTabs QDoubleSpinBox, QTabWidget#rightInspectorTabs QComboBox { background: #FFFFFF; color: #263746; border: 1px solid #C3CED7; border-radius: 4px; min-height: 26px; padding: 1px 5px; }
QTabWidget#rightInspectorTabs QCheckBox, QTabWidget#rightInspectorTabs QRadioButton { color: #263746; spacing: 6px; }
QTabWidget#rightInspectorTabs QPushButton { background: #FFFFFF; color: #31495B; border: 1px solid #BCC8D2; border-radius: 4px; min-height: 27px; padding: 2px 8px; font-weight: 500; }
QTabWidget#rightInspectorTabs QPushButton:hover { background: #EAF4FA; border-color: #8EB5CF; color: #174F78; }
QTabWidget#rightInspectorTabs QPushButton:focus { border: 2px solid #1F6F9F; padding: 1px 6px; }
QTabWidget#rightInspectorTabs QLineEdit:focus, QTabWidget#rightInspectorTabs QSpinBox:focus, QTabWidget#rightInspectorTabs QDoubleSpinBox:focus, QTabWidget#rightInspectorTabs QComboBox:focus { border: 2px solid #1F6F9F; padding: 0px 4px; }
QTabWidget#rightInspectorTabs QPushButton:disabled { background: #F4F6F8; color: #9AA6B2; border-color: #D6DEE5; }
QTabWidget#rightInspectorTabs QListWidget, QTabWidget#rightInspectorTabs QTreeWidget { background: #FFFFFF; color: #263746; border: 0; selection-background-color: #DCEAF5; selection-color: #183E59; }
QTabWidget#rightInspectorTabs QHeaderView::section { background: #EEF3F7; color: #526879; border: 0; border-right: 1px solid #D5DDE4; border-bottom: 1px solid #D5DDE4; padding: 4px 6px; font-weight: 600; }
QWidget#quickToolsPanel, QWidget#quickToolsContent { background: #FFFFFF; color: #263746; }
QScrollArea#quickToolsScroll { background: #FFFFFF; border: 0; }
QLabel#quickToolsHeading { color: #173D5A; font-size: 10.8pt; font-weight: 700; padding: 1px 2px 0 2px; }
QLabel#quickToolsGuide { color: #687887; font-size: 8.8pt; padding: 0 2px 3px 2px; }
QFrame#quickToolsSection { background: #F7F9FB; border: 1px solid #D4DDE4; border-radius: 6px; }
QLabel#quickToolsSectionTitle { color: #1F6F9F; font-size: 9.1pt; font-weight: 700; padding: 1px 3px 3px 3px; }
QToolButton[quickAction="true"] {
    background: #FFFFFF; color: #31495B; border: 1px solid #E1E8EE;
    border-radius: 5px; padding: 5px 9px; font-size: 9.1pt; font-weight: 500;
}
QToolButton[quickAction="true"]:hover { background: #EAF4FA; border-color: #9ABBD0; color: #174F78; }
QToolButton[quickAction="true"]:pressed, QToolButton[quickAction="true"]:checked { background: #D8EAF5; border-color: #6C9FBE; color: #123F60; }
QToolButton[quickAction="true"]:disabled { color: #9AA6B2; background: #F5F7F9; border-color: transparent; }
"""

DARK_INSPECTOR_QSS = r"""
QTabWidget#rightInspectorTabs QTabBar::close-button { subcontrol-position: right; }

QTabWidget#rightInspectorTabs QTabBar::close-button { subcontrol-position: right; }

QTabWidget#rightInspectorTabs { background: #131920; }
QTabWidget#rightInspectorTabs::pane { border: 1px solid #2D3C4B; background: #1B232D; }
QTabWidget#rightInspectorTabs QTabBar::tab { background: #182029; color: #A6B8CA; border: 0; border-right: 1px solid #263240; padding: 5px 9px; min-height: 24px; font-size: 9.1pt; font-weight: 500; }
QTabWidget#rightInspectorTabs QTabBar::tab:selected { color: #7CC8F5; background: #1B232D; border-top: 2px solid #4CA6D8; font-weight: 600; }
QTabWidget#rightInspectorTabs QTabBar::tab:focus { background: #223242; color: #8BD0F8; border-bottom: 2px solid #4CA6D8; }
QTabWidget#rightInspectorTabs QTabBar::tab:hover:!selected { background: #1E2834; color: #E8EEF4; }
QWidget#inspectorPanelSurface { background: #1B232D; }
QLabel#inspectorSectionSummary, QLabel#historyPanelTitle { color: #E8EEF4; font-weight: 600; padding: 3px; font-size: 9.2pt; }
QTreeWidget#layerTree, QPlainTextEdit#documentProperties { background: #1B232D; color: #E8EEF4; border: 0; selection-background-color: #244862; selection-color: #FFFFFF; alternate-background-color: #1F2935; }
QPlainTextEdit#documentProperties { padding: 7px; font-size: 9.2pt; }
QTabWidget#rightInspectorTabs QLabel, QTabWidget#rightInspectorTabs QGroupBox { color: #E8EEF4; }
QTabWidget#rightInspectorTabs QLineEdit, QTabWidget#rightInspectorTabs QSpinBox,
QTabWidget#rightInspectorTabs QDoubleSpinBox, QTabWidget#rightInspectorTabs QComboBox { background: #222C38; color: #E8EEF4; border: 1px solid #38495A; border-radius: 4px; min-height: 26px; padding: 1px 5px; }
QTabWidget#rightInspectorTabs QCheckBox, QTabWidget#rightInspectorTabs QRadioButton { color: #E8EEF4; spacing: 6px; }
QTabWidget#rightInspectorTabs QPushButton { background: #222C38; color: #E8EEF4; border: 1px solid #38495A; border-radius: 4px; min-height: 27px; padding: 2px 8px; font-weight: 500; }
QTabWidget#rightInspectorTabs QPushButton:hover { background: #2B3B4C; border-color: #4CA6D8; color: #FFFFFF; }
QTabWidget#rightInspectorTabs QPushButton:focus { border: 2px solid #4CA6D8; padding: 1px 6px; }
QTabWidget#rightInspectorTabs QLineEdit:focus, QTabWidget#rightInspectorTabs QSpinBox:focus, QTabWidget#rightInspectorTabs QDoubleSpinBox:focus, QTabWidget#rightInspectorTabs QComboBox:focus { border: 2px solid #4CA6D8; padding: 0px 4px; }
QTabWidget#rightInspectorTabs QPushButton:disabled { background: #171E26; color: #5A6B7C; border-color: #263240; }
QTabWidget#rightInspectorTabs QListWidget, QTabWidget#rightInspectorTabs QTreeWidget { background: #1B232D; color: #E8EEF4; border: 0; selection-background-color: #244862; selection-color: #FFFFFF; }
QTabWidget#rightInspectorTabs QHeaderView::section { background: #222C38; color: #B4C4D4; border: 0; border-right: 1px solid #2E3D4D; border-bottom: 1px solid #2E3D4D; padding: 4px 6px; font-weight: 600; }
QWidget#quickToolsPanel, QWidget#quickToolsContent { background: #1B232D; color: #E8EEF4; }
QScrollArea#quickToolsScroll { background: #1B232D; border: 0; }
QLabel#quickToolsHeading { color: #7CC8F5; font-size: 10.8pt; font-weight: 700; padding: 1px 2px 0 2px; }
QLabel#quickToolsGuide { color: #9FB0C2; font-size: 8.8pt; padding: 0 2px 3px 2px; }
QFrame#quickToolsSection { background: #171E26; border: 1px solid #2B3948; border-radius: 6px; }
QLabel#quickToolsSectionTitle { color: #5EB8E8; font-size: 9.1pt; font-weight: 700; padding: 1px 3px 3px 3px; }
QToolButton[quickAction="true"] {
    background: #222C38; color: #E8EEF4; border: 1px solid #2E3D4D;
    border-radius: 5px; padding: 5px 9px; font-size: 9.1pt; font-weight: 500;
}
QToolButton[quickAction="true"]:hover { background: #2B3B4C; border-color: #4CA6D8; color: #FFFFFF; }
QToolButton[quickAction="true"]:pressed, QToolButton[quickAction="true"]:checked { background: #1E3E57; border-color: #4CA6D8; color: #FFFFFF; }
QToolButton[quickAction="true"]:disabled { color: #5A6B7C; background: #171E26; border-color: transparent; }
"""
