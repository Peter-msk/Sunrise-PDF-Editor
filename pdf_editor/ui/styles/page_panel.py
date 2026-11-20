PAGE_PANEL_QSS = r"""
QWidget#pageNavigationPanel { background: #FFFFFF; }
QWidget#pageNavigationPanel QFrame#pageNavControlCard {
    background: #F7F9FB; border-top: 1px solid #DCE3E9; border-radius: 4px;
}
QWidget#pageNavigationPanel QLabel, QWidget#pageNavigationPanel QSpinBox,
QWidget#pageNavigationPanel QDoubleSpinBox, QWidget#pageNavigationPanel QPushButton { color: #263746; font-size: 9.0pt; }
QWidget#pageNavigationPanel QLabel#pageStatusBanner {
    color: #31495B; font-weight: 600; font-size: 9.0pt; padding: 2px 4px;
}
QWidget#pageNavigationPanel QSpinBox, QWidget#pageNavigationPanel QDoubleSpinBox {
    background: #FFFFFF; border: 1px solid #C3CED7; border-radius: 4px; min-height: 26px; padding: 1px 5px;
}
QWidget#pageNavigationPanel QSpinBox:focus, QWidget#pageNavigationPanel QDoubleSpinBox:focus {
    border: 2px solid #1F6F9F; padding: 0px 4px;
}
QWidget#pageNavigationPanel QPushButton {
    background: #FFFFFF; border: 1px solid #BCC8D2; border-radius: 4px; min-height: 26px; padding: 2px 8px; font-weight: 500;
}
QWidget#pageNavigationPanel QPushButton:hover { background: #EAF4FA; border-color: #8EB5CF; color: #174F78; }
QWidget#pageNavigationPanel QPushButton:disabled { background: #F4F6F8; color: #9AA6B2; border-color: #D6DEE5; }
QListWidget#pageThumbnailList { background: #FFFFFF; color: #263746; border: 0; outline: 0; selection-background-color: #DCEAF5; selection-color: #183E59; }
QListWidget#pageThumbnailList::item { color: #263746; padding: 3px; margin: 1px; border: 2px solid transparent; border-radius: 4px; }
QListWidget#pageThumbnailList::item:selected { border: 2px solid #2C82B7; background: #E7F2F9; color: #173F5E; font-weight: 700; }
QListWidget#pageThumbnailList::item:selected:!active { color: #31495B; background: #EEF5FA; border-color: #7BA9C6; }
QListWidget#pageThumbnailList::item:hover:!selected { background: #F0F6FA; border-color: #A8C3D5; }
"""

DARK_PAGE_PANEL_QSS = r"""
QWidget#pageNavigationPanel { background: #1B232D; }
QWidget#pageNavigationPanel QFrame#pageNavControlCard {
    background: #171E26; border-top: 1px solid #2B3948; border-radius: 4px;
}
QWidget#pageNavigationPanel QLabel, QWidget#pageNavigationPanel QSpinBox,
QWidget#pageNavigationPanel QDoubleSpinBox, QWidget#pageNavigationPanel QPushButton { color: #E8EEF4; font-size: 9.0pt; }
QWidget#pageNavigationPanel QLabel#pageStatusBanner {
    color: #B8CBE0; font-weight: 600; font-size: 9.0pt; padding: 2px 4px;
}
QWidget#pageNavigationPanel QSpinBox, QWidget#pageNavigationPanel QDoubleSpinBox {
    background: #222C38; color: #E8EEF4; border: 1px solid #38495A; border-radius: 4px; min-height: 26px; padding: 1px 5px;
}
QWidget#pageNavigationPanel QSpinBox:focus, QWidget#pageNavigationPanel QDoubleSpinBox:focus {
    border: 2px solid #4CA6D8; padding: 0px 4px;
}
QWidget#pageNavigationPanel QPushButton {
    background: #222C38; color: #E8EEF4; border: 1px solid #38495A; border-radius: 4px; min-height: 26px; padding: 2px 8px; font-weight: 500;
}
QWidget#pageNavigationPanel QPushButton:hover { background: #2B3B4C; border-color: #4CA6D8; color: #FFFFFF; }
QWidget#pageNavigationPanel QPushButton:disabled { background: #171E26; color: #5A6B7C; border-color: #263240; }
QListWidget#pageThumbnailList { background: #1B232D; color: #E8EEF4; border: 0; outline: 0; selection-background-color: #244862; selection-color: #FFFFFF; }
QListWidget#pageThumbnailList::item { color: #E8EEF4; padding: 3px; margin: 1px; border: 2px solid transparent; border-radius: 4px; }
QListWidget#pageThumbnailList::item:selected { border: 2px solid #4CA6D8; background: #1E3A4F; color: #FFFFFF; font-weight: 700; }
QListWidget#pageThumbnailList::item:selected:!active { color: #DCE6F0; background: #1B3144; border-color: #3C7AA3; }
QListWidget#pageThumbnailList::item:hover:!selected { background: #222E3C; border-color: #3C556E; }
"""
