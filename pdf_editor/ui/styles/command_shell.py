from __future__ import annotations

COMMAND_SHELL_QSS = """
/* Top command bar and quick actions */
QFrame#workspaceCommandBar {
    background: #FFFFFF;
    border-bottom: 1px solid #C8D2DC;
}
QLabel#workspaceProductMark, QLabel#productMark {
    color: #173D5A;
    font-size: 9.8pt;
    font-weight: 700;
    padding: 0 8px 0 4px;
    margin: 0;
}
QLabel#workspaceProductSubmark, QLabel#productSubmark {
    color: #E58A18;
    font-size: 7.4pt;
    font-weight: 700;
    padding: 0 8px 0 4px;
    margin: 0;
}
QFrame#commandBarDivider {
    background: #D5DFE7;
    max-width: 1px;
    min-width: 1px;
}
QLabel#workspaceDocumentTitle {
    color: #1E3346;
    font-size: 9.6pt;
    font-weight: 600;
    padding: 0 8px;
}
QLabel#workspaceDocumentMeta {
    color: #627586;
    font-size: 8.8pt;
    padding: 0 6px;
}
QLabel#secureDocumentBadge {
    background: #FFF2DF;
    color: #9A5B0A;
    border: 1px solid #E5B979;
    border-radius: 4px;
    padding: 3px 8px;
    font-weight: 600;
}
QLabel#backendStatusBadge {
    background: #EAF2F8;
    color: #1D557A;
    border: 1px solid #B7D0E2;
    border-radius: 4px;
    padding: 3px 8px;
    font-weight: 600;
}
QLabel#backendStatusBadge[backend="inprocess"] {
    background: #E7F5EE;
    color: #1F6B49;
    border-color: #9DD0B7;
}
QLabel#backendStatusBadge[backend="outprocess"] {
    background: #EAF2F8;
    color: #1D557A;
    border-color: #B7D0E2;
}
QLabel#backendStatusBadge[backend="error"] {
    background: #FDEDEC;
    color: #A63634;
    border-color: #E6A2A0;
}
QLineEdit#workspaceSearchEdit {
    background: #F7FAFC;
    color: #263746;
    border: 1px solid #BCC9D4;
    border-radius: 4px;
    padding: 3px 8px;
    min-height: 24px;
}
QLineEdit#workspaceSearchEdit:focus {
    background: #FFFFFF;
    border-color: #1F6F9F;
}
QToolButton[quickCommand="1"] {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px 6px;
    min-width: 26px;
    min-height: 26px;
    color: #263746;
}
QToolButton[quickCommand="1"]:hover {
    background: #E8F2F8;
    border-color: #A8C5DA;
}
QToolButton[quickCommand="1"]:pressed {
    background: #D8EAF5;
    border-color: #6C9FBE;
}
QToolButton[quickCommand="1"]:focus {
    border: 2px solid #1F6F9F;
    background: #F2F8FC;
}
QToolButton[quickCommand="1"]:disabled {
    color: #9AA6B2;
}
QToolButton#workspaceRibbonToggle, QToolButton#workspaceThemeToggle, QToolButton#workspacePanelManagerButton, QToolButton#workspaceSettingsButton {
    background: #F4F7FA;
    border: 1px solid #C5D0DA;
    border-radius: 4px;
    padding: 4px 10px;
    min-height: 24px;
    color: #263746;
    font-weight: 600;
}
QToolButton#workspaceRibbonToggle:hover, QToolButton#workspaceThemeToggle:hover, QToolButton#workspacePanelManagerButton:hover, QToolButton#workspaceSettingsButton:hover {
    background: #E6F0F7;
    border-color: #8FB4CE;
    color: #174F78;
}
QToolButton#workspaceRibbonToggle:focus, QToolButton#workspaceThemeToggle:focus, QToolButton#workspacePanelManagerButton:focus, QToolButton#workspaceSettingsButton:focus {
    border: 2px solid #1F6F9F;
    background: #F2F8FC;
}
"""

DARK_COMMAND_SHELL_QSS = """
/* Top command bar and quick actions (Dark Mode) */
QFrame#workspaceCommandBar {
    background: #1B2631;
    border-bottom: 1px solid #2E3E4E;
}
QLabel#workspaceProductMark, QLabel#productMark {
    color: #7CC8F5;
    font-size: 9.8pt;
    font-weight: 700;
    padding: 0 8px 0 4px;
    margin: 0;
}
QLabel#workspaceProductSubmark, QLabel#productSubmark {
    color: #F09B2D;
    font-size: 7.4pt;
    font-weight: 700;
    padding: 0 8px 0 4px;
    margin: 0;
}
QFrame#commandBarDivider {
    background: #314355;
    max-width: 1px;
    min-width: 1px;
}
QLabel#workspaceDocumentTitle {
    color: #E6EEF6;
    font-size: 9.6pt;
    font-weight: 600;
    padding: 0 8px;
}
QLabel#workspaceDocumentMeta {
    color: #9FB0C2;
    font-size: 8.8pt;
    padding: 0 6px;
}
QLabel#secureDocumentBadge {
    background: #3B2B16;
    color: #F5B864;
    border: 1px solid #7A5422;
    border-radius: 4px;
    padding: 3px 8px;
    font-weight: 600;
}
QLabel#backendStatusBadge {
    background: #1E3346;
    color: #84C7F2;
    border: 1px solid #355876;
    border-radius: 4px;
    padding: 3px 8px;
    font-weight: 600;
}
QLabel#backendStatusBadge[backend="inprocess"] {
    background: #19382B;
    color: #6CD9A4;
    border-color: #2E6B51;
}
QLabel#backendStatusBadge[backend="outprocess"] {
    background: #1E3346;
    color: #84C7F2;
    border-color: #355876;
}
QLabel#backendStatusBadge[backend="error"] {
    background: #3F1F21;
    color: #F28B88;
    border-color: #7D3B3E;\n}
QLineEdit#workspaceSearchEdit {
    background: #141C24;
    color: #E6EEF6;
    border: 1px solid #384C60;
    border-radius: 4px;
    padding: 3px 8px;
    min-height: 24px;
}
QLineEdit#workspaceSearchEdit:focus {
    background: #19232E;
    border-color: #4BA8DF;
}
QToolButton[quickCommand="1"] {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px 6px;
    min-width: 26px;
    min-height: 26px;
    color: #DCE6F0;
}
QToolButton[quickCommand="1"]:hover {
    background: #253646;
    border-color: #456888;
}
QToolButton[quickCommand="1"]:pressed {
    background: #1E3A52;
    border-color: #58B4E6;
}
QToolButton[quickCommand="1"]:focus {
    border: 2px solid #4BA8DF;
    background: #223242;
}
QToolButton[quickCommand="1"]:disabled {
    color: #5A6B7C;
}
QToolButton#workspaceRibbonToggle, QToolButton#workspaceThemeToggle, QToolButton#workspacePanelManagerButton, QToolButton#workspaceSettingsButton {
    background: #233140;
    border: 1px solid #384D63;
    border-radius: 4px;
    padding: 4px 10px;
    min-height: 24px;
    color: #E6EEF6;
    font-weight: 600;
}
QToolButton#workspaceRibbonToggle:hover, QToolButton#workspaceThemeToggle:hover, QToolButton#workspacePanelManagerButton:hover, QToolButton#workspaceSettingsButton:hover {
    background: #2B3E52;
    border-color: #58B4E6;
    color: #FFFFFF;
}
QToolButton#workspaceRibbonToggle:focus, QToolButton#workspaceThemeToggle:focus, QToolButton#workspacePanelManagerButton:focus, QToolButton#workspaceSettingsButton:focus {
    border: 2px solid #4BA8DF;
    background: #223242;
}
"""
