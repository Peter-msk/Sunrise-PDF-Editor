"""Split common runtime package for Sunrise PDF Editor v4.6.3.

Public callers should continue to import from ``pdf_editor.common``.  The
facade re-exports this package, while the implementation is grouped here by
runtime concern.
"""
from __future__ import annotations

from ._imports import *
from ._optional_backends import *
from ._constants import *
from ._native_qpdf import *
from ._settings import *
from ._diagnostics import *
from ._versioning import *
from ._documents import *
from ._pdf_profile import *
from ..common_resources import *

# Presentation-only compatible QMessageBox replacement for shared workbench callers.
from ..ui.message_box import SunriseMessageBox as QMessageBox

__all__ = [name for name in globals() if not name.startswith('_')]
