BASE_QSS = r"""
/*
 * Shell foundation only.  Do not use an application-wide QWidget selector:
 * dialogs, editor cards and inspector panels own their appearance in their
 * respective modules.  This prevents a shell adjustment from repainting an
 * unrelated surface.
 */
QMainWindow#sunriseMainWindow QWidget {
    font-family: "Segoe UI", "Malgun Gothic";
    font-size: 9.5pt;
    color: #263746;
}
QMainWindow#sunriseMainWindow { background: #F2F5F8; }
QMainWindow#sunriseMainWindow QFrame#ribbonSeparator { background: #CFD8E2; border: none; }
QMainWindow#sunriseMainWindow QWidget#appCentral { background: #F2F5F8; }
QMainWindow#sunriseMainWindow QFrame#bottomOperationalBar {
    background: #F7F9FB;
    border-top: 1px solid #D6DEE5;
}
QToolTip {
    background: #FFFFFF;
    color: #263746;
    border: 1px solid #AEBBC6;
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 9.0pt;
}
QMainWindow#sunriseMainWindow QFrame#renderStatusStrip {
    background: #F7F9FB;
    border-top: 1px solid #D6DEE5;
    border-bottom: 1px solid #D6DEE5;
}
QMainWindow#sunriseMainWindow QLabel[statusMetric="1"] { color: #5B6F7F; padding: 3px 8px; border-right: 1px solid #D6DEE5; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QLabel[statusMetric="1"][emphasis="1"] { color: #2F7D5A; font-weight: 600; }
QMainWindow#sunriseMainWindow QFrame#noticeBar { background: #F7F9FB; border-top: 1px solid #D6DEE5; }
QMainWindow#sunriseMainWindow QLabel#noticeLabel { color: #5B6F7F; padding: 4px 8px; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QPushButton#noticeButton {
    min-height: 24px; padding: 2px 10px; background: #FFFFFF; color: #31495B;
    border: 1px solid #BCC8D2; border-radius: 4px; font-size: 8.8pt; font-weight: 500;
}
QMainWindow#sunriseMainWindow QPushButton#noticeButton:hover { background: #EAF4FA; border-color: #8EB5CF; color: #174F78; }
QMainWindow#sunriseMainWindow QStatusBar { background: #F7F9FB; color: #5B6F7F; border-top: 1px solid #D6DEE5; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QStatusBar QLabel { color: #5B6F7F; }
QMainWindow#sunriseMainWindow QLabel#techAdvisoryLabel { color: #7C8B99; padding-right: 8px; font-size: 8.6pt; }
QMainWindow#sunriseMainWindow QScrollBar:vertical { width: 10px; background: #EDF2F6; margin: 0; }
QMainWindow#sunriseMainWindow QScrollBar::handle:vertical { background: #AAB7C2; min-height: 28px; border-radius: 4px; }
QMainWindow#sunriseMainWindow QScrollBar:horizontal { height: 10px; background: #EDF2F6; margin: 0; }
QMainWindow#sunriseMainWindow QScrollBar::handle:horizontal { background: #AAB7C2; min-width: 28px; border-radius: 4px; }
QMainWindow#sunriseMainWindow QScrollBar::handle:hover { background: #8E9EAA; }
QMainWindow#sunriseMainWindow QScrollBar::add-line, QMainWindow#sunriseMainWindow QScrollBar::sub-line { width: 0; height: 0; }
"""

DARK_BASE_QSS = r"""
QMainWindow#sunriseMainWindow QWidget {
    font-family: "Segoe UI", "Malgun Gothic";
    font-size: 9.5pt;
    color: #E8EEF4;
}
QMainWindow#sunriseMainWindow { background: #131920; }
QMainWindow#sunriseMainWindow QFrame#ribbonSeparator { background: #2D3B4A; border: none; }
QMainWindow#sunriseMainWindow QWidget#appCentral { background: #131920; }
QMainWindow#sunriseMainWindow QFrame#bottomOperationalBar {
    background: #171E26;
    border-top: 1px solid #2A3746;
}
QToolTip {
    background: #24303E;
    color: #E8EEF4;
    border: 1px solid #45586C;
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 9.0pt;
}
QMainWindow#sunriseMainWindow QFrame#renderStatusStrip {
    background: #171E26;
    border-top: 1px solid #2A3746;
    border-bottom: 1px solid #2A3746;
}
QMainWindow#sunriseMainWindow QLabel[statusMetric="1"] { color: #9FB0C2; padding: 3px 8px; border-right: 1px solid #2A3746; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QLabel[statusMetric="1"][emphasis="1"] { color: #52C794; font-weight: 600; }
QMainWindow#sunriseMainWindow QFrame#noticeBar { background: #171E26; border-top: 1px solid #2A3746; }
QMainWindow#sunriseMainWindow QLabel#noticeLabel { color: #9FB0C2; padding: 4px 8px; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QPushButton#noticeButton {
    min-height: 24px; padding: 2px 10px; background: #222C38; color: #DCE6F0;
    border: 1px solid #38495A; border-radius: 4px; font-size: 8.8pt; font-weight: 500;
}
QMainWindow#sunriseMainWindow QPushButton#noticeButton:hover { background: #2A394A; border-color: #4CA6D8; color: #FFFFFF; }
QMainWindow#sunriseMainWindow QStatusBar { background: #151C24; color: #9FB0C2; border-top: 1px solid #2A3746; font-size: 8.8pt; }
QMainWindow#sunriseMainWindow QStatusBar QLabel { color: #9FB0C2; }
QMainWindow#sunriseMainWindow QLabel#techAdvisoryLabel { color: #889BAE; padding-right: 8px; font-size: 8.6pt; }
QMainWindow#sunriseMainWindow QScrollBar:vertical { width: 10px; background: #171E26; margin: 0; }
QMainWindow#sunriseMainWindow QScrollBar::handle:vertical { background: #3D4E60; min-height: 28px; border-radius: 4px; }
QMainWindow#sunriseMainWindow QScrollBar:horizontal { height: 10px; background: #171E26; margin: 0; }
QMainWindow#sunriseMainWindow QScrollBar::handle:horizontal { background: #3D4E60; min-width: 28px; border-radius: 4px; }
QMainWindow#sunriseMainWindow QScrollBar::handle:hover { background: #52687F; }
QMainWindow#sunriseMainWindow QScrollBar::add-line, QMainWindow#sunriseMainWindow QScrollBar::sub-line { width: 0; height: 0; }
"""
