"""Sunrise PDF Editor modular package.

Keep package import lightweight.  Heavy Qt/PyMuPDF objects live in common.py and
are imported by the application entry points when the GUI is actually started.
This lets non-GUI audit/config modules import pdf_editor.config_env without
loading PySide6.
"""

APP_NAME = "Sunrise PDF Editor"
APP_VERSION = "4.6.3"

__all__ = ["APP_NAME", "APP_VERSION"]
