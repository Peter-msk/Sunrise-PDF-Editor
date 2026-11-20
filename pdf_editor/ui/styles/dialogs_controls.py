DIALOGS_CONTROLS_QSS = r"""
/* R03 Sunrise unified confirmation / warning / error popup presentation. */
QDialog#sunriseMessageDialog { background: #F2F5F8; }
QDialog#sunriseMessageDialog QLabel#sunriseMessageSeverity {
    color: #1F6F9F; font-size: 10pt; font-weight: 700;
    background: #EAF2F8; border: 1px solid #C5D7E5;
    border-radius: 5px; padding: 6px 9px;
}
QDialog#sunriseMessageDialog[sunriseSeverity="warning"] QLabel#sunriseMessageSeverity,
QDialog#sunriseMessageDialog[sunriseSeverity="question"] QLabel#sunriseMessageSeverity {
    color: #946017; background: #FFF6E7; border-color: #E7D0A8;
}
QDialog#sunriseMessageDialog[sunriseSeverity="critical"] QLabel#sunriseMessageSeverity {
    color: #B53E3B; background: #FFF0EF; border-color: #E8BDBA;
}
QDialog#sunriseMessageDialog QPlainTextEdit#sunriseMessageText {
    background: #FFFFFF; border: 1px solid #D6E0E9; border-radius: 5px;
    color: #263746; padding: 7px 8px; font-size: 9.5pt;
}
QDialog#sunriseMessageDialog QPlainTextEdit#sunriseMessageDetails {
    background: #F7FAFC; border: 1px solid #CDD8E2;
    color: #354B5D; border-radius: 5px;
}
QDialog#sunriseMessageDialog QPushButton[dialogDanger="1"] {
    color: #FFFFFF; background: #B74742; border-color: #9C3732; font-weight: 600;
}
QDialog#sunriseMessageDialog QPushButton[dialogDanger="1"]:hover {
    background: #C4514C; color: #FFFFFF;
}
QFrame#contextToolPalette { background: #FFFFFF; border: 1px solid #AEBBC6; border-radius: 6px; }
QFrame#contextToolPalette QToolButton { border: 1px solid transparent; border-radius: 4px; min-width: 29px; min-height: 27px; background: transparent; color: #31495B; }
QFrame#contextToolPalette QToolButton:hover { background: #EAF4FA; border-color: #9CBBD0; }
QDialog, QMessageBox, QColorDialog, QInputDialog, QProgressDialog {
    background: #F2F5F8; color: #263746;
    font-family: "Segoe UI", "Malgun Gothic"; font-size: 9.5pt;
}
QDialog QWidget, QMessageBox QWidget, QInputDialog QWidget, QProgressDialog QWidget {
    font-family: "Segoe UI", "Malgun Gothic"; font-size: 9.5pt; color: #263746;
}
QDialog QLabel, QMessageBox QLabel, QColorDialog QLabel, QInputDialog QLabel, QProgressDialog QLabel { color: #263746; background: transparent; }
QDialog QLabel[dialogTitle="1"] { font-size: 11.5pt; font-weight: 700; color: #173D5A; padding: 2px 0; }
QDialog QLabel[dialogSection="1"] { font-size: 9.8pt; font-weight: 700; color: #1F5B83; padding: 2px 0; }
QDialog QLabel[dialogHint="1"], QDialog QLabel#settingsHint { color: #5B6F7F; font-size: 8.9pt; padding: 2px 0; }
QDialog QLabel[dialogInfoBox="1"] {
    color: #2B4255; background: #EAF2F8; border: 1px solid #C5D7E5;
    border-radius: 5px; padding: 8px 10px;
}
QDialog QLabel[dialogPreviewBox="1"] {
    color: #263746; background: #FFFFFF; border: 1px solid #B9C7D8;
    border-radius: 5px; padding: 8px 10px;
}
QDialog QLabel[dialogWhitespaceBox="1"] {
    color: #4A432A; background: #FFFDF4; border: 1px solid #E2D7A9;
    border-radius: 5px; padding: 7px 9px;
}
QDialog QGroupBox { color: #1E3A52; font-weight: 600; border: 1px solid #CBD5DD; border-radius: 6px; margin-top: 10px; padding: 10px 8px 8px 8px; background: #FFFFFF; }
QDialog QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
QDialog QTabWidget::pane { border: 1px solid #CBD5DD; border-radius: 4px; background: #FFFFFF; }
QDialog QTabBar::tab { background: #EAF0F5; color: #526879; border: 1px solid #CBD5DD; padding: 6px 14px; font-weight: 500; }
QDialog QTabBar::tab:selected { background: #FFFFFF; color: #174F78; border-top: 2px solid #1F6F9F; font-weight: 600; }
QDialog QCheckBox, QDialog QRadioButton, QMessageBox QCheckBox { color: #263746; spacing: 7px; padding: 2px 0; }
QDialog QPushButton, QMessageBox QPushButton, QColorDialog QPushButton, QInputDialog QPushButton, QProgressDialog QPushButton {
    min-height: 30px; min-width: 68px; border: 1px solid #BCC8D2; border-radius: 5px;
    padding: 4px 13px; background: #FFFFFF; color: #263746; font-weight: 500;
}
QDialog QPushButton:hover, QMessageBox QPushButton:hover, QColorDialog QPushButton:hover, QInputDialog QPushButton:hover, QProgressDialog QPushButton:hover {
    background: #EAF4FA; border-color: #8EB5CF; color: #174F78;
}
QDialog QPushButton:focus, QMessageBox QPushButton:focus { border: 2px solid #1F6F9F; padding: 3px 12px; }
QDialog QPushButton:default, QMessageBox QPushButton:default, QDialog QPushButton[dialogPrimary="1"] {
    background: #1F6F9F; color: #FFFFFF; border-color: #185D86; font-weight: 600;
}
QDialog QPushButton:default:hover, QMessageBox QPushButton:default:hover, QDialog QPushButton[dialogPrimary="1"]:hover {
    background: #2B7FAF; color: #FFFFFF; border-color: #1F6F9F;
}
QDialog QPushButton:disabled, QMessageBox QPushButton:disabled {
    background: #F0F4F7; color: #9AA6B2; border-color: #D5DEE6;
}
QDialog QLineEdit, QDialog QSpinBox, QDialog QDoubleSpinBox, QDialog QComboBox, QDialog QFontComboBox,
QInputDialog QLineEdit, QInputDialog QSpinBox, QInputDialog QDoubleSpinBox, QInputDialog QComboBox {
    background: #FFFFFF; color: #263746; border: 1px solid #C3CED7; border-radius: 4px;
    min-height: 28px; padding: 2px 7px; selection-background-color: #2D7EAE; selection-color: #FFFFFF;
}
QDialog QLineEdit:focus, QDialog QSpinBox:focus, QDialog QDoubleSpinBox:focus, QDialog QComboBox:focus, QDialog QFontComboBox:focus,
QInputDialog QLineEdit:focus, QInputDialog QSpinBox:focus, QInputDialog QDoubleSpinBox:focus, QInputDialog QComboBox:focus {
    border: 2px solid #1F6F9F; padding: 1px 6px;
}
QDialog QComboBox:hover, QDialog QFontComboBox:hover, QInputDialog QComboBox:hover { border-color: #8BAFC8; background: #FBFDFF; }
QDialog QComboBox::drop-down, QDialog QFontComboBox::drop-down, QInputDialog QComboBox::drop-down { border: 0; width: 22px; }
QDialog QComboBox QAbstractItemView, QDialog QFontComboBox QAbstractItemView, QInputDialog QComboBox QAbstractItemView {
    background: #FFFFFF; color: #263746; border: 1px solid #AEBBC6; outline: 0;
    selection-background-color: #2D7EAE; selection-color: #FFFFFF;
}
QDialog QComboBox QAbstractItemView::item, QInputDialog QComboBox QAbstractItemView::item { min-height: 26px; padding: 3px 8px; }
QDialog QComboBox QAbstractItemView::item:hover, QInputDialog QComboBox QAbstractItemView::item:hover { background: #E6F1F8; color: #183E59; }
QDialog QComboBox QAbstractItemView::item:selected, QInputDialog QComboBox QAbstractItemView::item:selected { background: #2D7EAE; color: #FFFFFF; }
QDialog QComboBox QAbstractItemView::item:disabled { color: #9AA6B2; background: #F5F7F9; }
QDialog QListView, QDialog QTreeView, QDialog QTableView, QDialog QListWidget, QDialog QTreeWidget, QDialog QTableWidget,
QDialog QPlainTextEdit, QDialog QTextEdit {
    background: #FFFFFF; color: #263746; border: 1px solid #CBD5DD; border-radius: 4px;
    selection-background-color: #2D7EAE; selection-color: #FFFFFF; alternate-background-color: #F7FAFC;
}
QDialog QHeaderView::section {
    background: #EAF0F5; color: #31495B; border: 0;
    border-right: 1px solid #CBD5DD; border-bottom: 1px solid #CBD5DD; padding: 5px 8px; font-weight: 600;
}
QProgressDialog QProgressBar, QDialog QProgressBar {
    background: #E6EDF3; color: #263746; border: 1px solid #C3CED7;
    border-radius: 4px; text-align: center; min-height: 20px; font-weight: 600;
}
QProgressDialog QProgressBar::chunk, QDialog QProgressBar::chunk { background: #1F6F9F; border-radius: 3px; }
QDialog QScrollBar:vertical { width: 10px; background: #EDF2F6; margin: 0; }
QDialog QScrollBar::handle:vertical { background: #AAB7C2; min-height: 28px; border-radius: 4px; }
QDialog QScrollBar:horizontal { height: 10px; background: #EDF2F6; margin: 0; }
QDialog QScrollBar::handle:horizontal { background: #AAB7C2; min-width: 28px; border-radius: 4px; }

/* Web Edition modal hierarchy: title / content / footer. Dialog owner only. */
QDialog QFrame#sunriseDialogHeader {
    background: #FFFFFF; border: 1px solid #C7D1DA; border-radius: 6px;
}
QDialog QLabel#sunriseDialogHeaderTitle {
    color: #1F6F9F; background: transparent; font-size: 11pt; font-weight: 700;
}
QDialog QPushButton#sunriseDialogHeaderClose {
    min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
    background: transparent; color: #647687; border: 1px solid transparent;
    border-radius: 4px; font-size: 14pt; padding: 0px; font-weight: 600;
}
QDialog QPushButton#sunriseDialogHeaderClose:hover {
    background: #FDEDEC; color: #C94B48; border-color: #F1CECC;
}
QDialog QPushButton#sunriseDialogHeaderClose:focus {
    border: 2px solid #1F6F9F; padding: 0px;
}
QDialog QFrame#sunriseDialogFooterRule {
    background: #DCE3E9; border: 0px;
}
"""

DARK_DIALOGS_CONTROLS_QSS = r"""
QFrame#contextToolPalette { background: #222C38; border: 1px solid #3C5064; border-radius: 6px; }
QFrame#contextToolPalette QToolButton { border: 1px solid transparent; border-radius: 4px; min-width: 29px; min-height: 27px; background: transparent; color: #E8EEF4; }
QFrame#contextToolPalette QToolButton:hover { background: #2C3E50; border-color: #4CA6D8; }
QDialog, QMessageBox, QColorDialog, QInputDialog, QProgressDialog {
    background: #161D25; color: #E8EEF4;
    font-family: "Segoe UI", "Malgun Gothic"; font-size: 9.5pt;
}
QDialog QWidget, QMessageBox QWidget, QInputDialog QWidget, QProgressDialog QWidget {
    font-family: "Segoe UI", "Malgun Gothic"; font-size: 9.5pt; color: #E8EEF4;
}
QDialog QLabel, QMessageBox QLabel, QColorDialog QLabel, QInputDialog QLabel, QProgressDialog QLabel { color: #E8EEF4; background: transparent; }
QDialog QLabel[dialogTitle="1"] { font-size: 11.5pt; font-weight: 700; color: #7CC8F5; padding: 2px 0; }
QDialog QLabel[dialogSection="1"] { font-size: 9.8pt; font-weight: 700; color: #66B8E6; padding: 2px 0; }
QDialog QLabel[dialogHint="1"], QDialog QLabel#settingsHint { color: #9FB0C2; font-size: 8.9pt; padding: 2px 0; }
QDialog QLabel[dialogInfoBox="1"] {
    color: #D4E6F5; background: #1C2B3A; border: 1px solid #324C63;
    border-radius: 5px; padding: 8px 10px;
}
QDialog QLabel[dialogPreviewBox="1"] {
    color: #E8EEF4; background: #1F2935; border: 1px solid #38495A;
    border-radius: 5px; padding: 8px 10px;
}
QDialog QLabel[dialogWhitespaceBox="1"] {
    color: #F0E6C8; background: #262318; border: 1px solid #5C5230;
    border-radius: 5px; padding: 7px 9px;
}
QDialog QGroupBox { color: #7CC8F5; font-weight: 600; border: 1px solid #324253; border-radius: 6px; margin-top: 10px; padding: 10px 8px 8px 8px; background: #1B232D; }
QDialog QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
QDialog QTabWidget::pane { border: 1px solid #324253; border-radius: 4px; background: #1B232D; }
QDialog QTabBar::tab { background: #182029; color: #A6B8CA; border: 1px solid #2D3C4B; padding: 6px 14px; font-weight: 500; }
QDialog QTabBar::tab:selected { background: #222C38; color: #7CC8F5; border-top: 2px solid #4CA6D8; font-weight: 600; }
QDialog QCheckBox, QDialog QRadioButton, QMessageBox QCheckBox { color: #E8EEF4; spacing: 7px; padding: 2px 0; }
QDialog QPushButton, QMessageBox QPushButton, QColorDialog QPushButton, QInputDialog QPushButton, QProgressDialog QPushButton {
    min-height: 30px; min-width: 68px; border: 1px solid #3A4C5E; border-radius: 5px;
    padding: 4px 13px; background: #222C38; color: #E8EEF4; font-weight: 500;
}
QDialog QPushButton:hover, QMessageBox QPushButton:hover, QColorDialog QPushButton:hover, QInputDialog QPushButton:hover, QProgressDialog QPushButton:hover {
    background: #2C3C4E; border-color: #4CA6D8; color: #FFFFFF;
}
QDialog QPushButton:focus, QMessageBox QPushButton:focus { border: 2px solid #4CA6D8; padding: 3px 12px; }
QDialog QPushButton:default, QMessageBox QPushButton:default, QDialog QPushButton[dialogPrimary="1"] {
    background: #2374A8; color: #FFFFFF; border-color: #4CA6D8; font-weight: 600;
}
QDialog QPushButton:default:hover, QMessageBox QPushButton:default:hover, QDialog QPushButton[dialogPrimary="1"]:hover {
    background: #2E88C2; color: #FFFFFF; border-color: #66B8E6;
}
QDialog QPushButton:disabled, QMessageBox QPushButton:disabled {
    background: #182029; color: #5A6B7C; border-color: #263240;
}
QDialog QLineEdit, QDialog QSpinBox, QDialog QDoubleSpinBox, QDialog QComboBox, QDialog QFontComboBox,
QInputDialog QLineEdit, QInputDialog QSpinBox, QInputDialog QDoubleSpinBox, QInputDialog QComboBox {
    background: #222C38; color: #E8EEF4; border: 1px solid #3A4C5E; border-radius: 4px;
    min-height: 28px; padding: 2px 7px; selection-background-color: #2D7EAE; selection-color: #FFFFFF;
}
QDialog QLineEdit:focus, QDialog QSpinBox:focus, QDialog QDoubleSpinBox:focus, QDialog QComboBox:focus, QDialog QFontComboBox:focus,
QInputDialog QLineEdit:focus, QInputDialog QSpinBox:focus, QInputDialog QDoubleSpinBox:focus, QInputDialog QComboBox:focus {
    border: 2px solid #4CA6D8; padding: 1px 6px;
}
QDialog QComboBox:hover, QDialog QFontComboBox:hover, QInputDialog QComboBox:hover { border-color: #4CA6D8; background: #263240; }
QDialog QComboBox::drop-down, QDialog QFontComboBox::drop-down, QInputDialog QComboBox::drop-down { border: 0; width: 22px; }
QDialog QComboBox QAbstractItemView, QDialog QFontComboBox QAbstractItemView, QInputDialog QComboBox QAbstractItemView {
    background: #222C38; color: #E8EEF4; border: 1px solid #45586C; outline: 0;
    selection-background-color: #2D7EAE; selection-color: #FFFFFF;
}
QDialog QComboBox QAbstractItemView::item, QInputDialog QComboBox QAbstractItemView::item { min-height: 26px; padding: 3px 8px; }
QDialog QComboBox QAbstractItemView::item:hover, QInputDialog QComboBox QAbstractItemView::item:hover { background: #2B3D50; color: #FFFFFF; }
QDialog QComboBox QAbstractItemView::item:selected, QInputDialog QComboBox QAbstractItemView::item:selected { background: #2D7EAE; color: #FFFFFF; }
QDialog QComboBox QAbstractItemView::item:disabled { color: #5A6B7C; background: #1A222C; }
QDialog QListView, QDialog QTreeView, QDialog QTableView, QDialog QListWidget, QDialog QTreeWidget, QDialog QTableWidget,
QDialog QPlainTextEdit, QDialog QTextEdit {
    background: #1B232D; color: #E8EEF4; border: 1px solid #324253; border-radius: 4px;
    selection-background-color: #2D7EAE; selection-color: #FFFFFF; alternate-background-color: #202A36;
}
QDialog QHeaderView::section {
    background: #222C38; color: #C2D2E2; border: 0;
    border-right: 1px solid #324253; border-bottom: 1px solid #324253; padding: 5px 8px; font-weight: 600;
}
QProgressDialog QProgressBar, QDialog QProgressBar {
    background: #222C38; color: #E8EEF4; border: 1px solid #3A4C5E;
    border-radius: 4px; text-align: center; min-height: 20px; font-weight: 600;
}
QProgressDialog QProgressBar::chunk, QDialog QProgressBar::chunk { background: #2E88C2; border-radius: 3px; }
QDialog QScrollBar:vertical { width: 10px; background: #171E26; margin: 0; }
QDialog QScrollBar::handle:vertical { background: #3D4E60; min-height: 28px; border-radius: 4px; }
QDialog QScrollBar:horizontal { height: 10px; background: #171E26; margin: 0; }
QDialog QScrollBar::handle:horizontal { background: #3D4E60; min-width: 28px; border-radius: 4px; }

/* Web Edition modal hierarchy: title / content / footer. Dialog owner only. */
QDialog QFrame#sunriseDialogHeader {
    background: #1B2631; border: 1px solid #314355; border-radius: 6px;
}
QDialog QLabel#sunriseDialogHeaderTitle {
    color: #4BA8DF; background: transparent; font-size: 11pt; font-weight: 700;
}
QDialog QPushButton#sunriseDialogHeaderClose {
    min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
    background: transparent; color: #9FB0C2; border: 1px solid transparent;
    border-radius: 4px; font-size: 14pt; padding: 0px; font-weight: 600;
}
QDialog QPushButton#sunriseDialogHeaderClose:hover {
    background: #3F1F21; color: #E56B67; border-color: #65373A;
}
QDialog QPushButton#sunriseDialogHeaderClose:focus {
    border: 2px solid #4BA8DF; padding: 0px;
}
QDialog QFrame#sunriseDialogFooterRule {
    background: #314355; border: 0px;
}

/* R03 Sunrise unified confirmation / warning / error popup presentation. */
QDialog#sunriseMessageDialog { background: #161D25; }
QDialog#sunriseMessageDialog QLabel#sunriseMessageSeverity {
    color: #7CC8F5; font-size: 10pt; font-weight: 700;
    background: #223548; border: 1px solid #365570;
    border-radius: 5px; padding: 6px 9px;
}
QDialog#sunriseMessageDialog[sunriseSeverity="warning"] QLabel#sunriseMessageSeverity,
QDialog#sunriseMessageDialog[sunriseSeverity="question"] QLabel#sunriseMessageSeverity {
    color: #F0C782; background: #3B2B16; border-color: #71522B;
}
QDialog#sunriseMessageDialog[sunriseSeverity="critical"] QLabel#sunriseMessageSeverity {
    color: #F29D98; background: #422524; border-color: #78423E;
}
QDialog#sunriseMessageDialog QPlainTextEdit#sunriseMessageText {
    background: #1F2935; border: 1px solid #38495A; border-radius: 5px;
    color: #E8EEF4; padding: 7px 8px; font-size: 9.5pt;
}
QDialog#sunriseMessageDialog QPlainTextEdit#sunriseMessageDetails {
    background: #1F2935; border: 1px solid #38495A;
    color: #D0DFEE; border-radius: 5px;
}
QDialog#sunriseMessageDialog QPushButton[dialogDanger="1"] {
    color: #FFFFFF; background: #9D3D39; border-color: #C4514C; font-weight: 600;
}
QDialog#sunriseMessageDialog QPushButton[dialogDanger="1"]:hover {
    background: #B94B46; color: #FFFFFF;
}
"""
