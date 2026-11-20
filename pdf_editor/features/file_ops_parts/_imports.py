from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...secure_io import (
    SECURE_SOURCE_MODE_DIRECT, SECURE_SOURCE_MODE_PATH, SecureOpenError,
    close_document_source, open_secure_pdf, secure_path_key,
)
