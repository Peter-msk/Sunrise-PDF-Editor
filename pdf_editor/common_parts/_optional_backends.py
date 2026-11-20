from __future__ import annotations

from ._imports import *

QPdfDocument = None
QT_PDF_AVAILABLE = False
_QTPDF_IMPORT_ATTEMPTED = False
_QTPDF_IMPORT_ERROR = ""

# Embedded QPDF path: pikepdf wheels bundle libqpdf on Windows/common platforms.
# This lets us use QPDF's native structural rewrite without asking end users
# to install qpdf.exe or place it in a fixed path. The standalone qpdf.exe
# bridge remains only as a fallback for developer/advanced deployments.
pikepdf = None
PIKEPDF_AVAILABLE = False
_PIKEPDF_IMPORT_ATTEMPTED = False
_PIKEPDF_IMPORT_ERROR = ""

def ensure_pikepdf_available() -> bool:
    """Lazy-load pikepdf only when a structural layer rewrite is requested."""
    global pikepdf, PIKEPDF_AVAILABLE, _PIKEPDF_IMPORT_ATTEMPTED, _PIKEPDF_IMPORT_ERROR
    if not embedded_qpdf_backend_enabled():
        PIKEPDF_AVAILABLE = False
        return False
    if _PIKEPDF_IMPORT_ATTEMPTED:
        return bool(PIKEPDF_AVAILABLE and pikepdf is not None)
    _PIKEPDF_IMPORT_ATTEMPTED = True
    try:
        import pikepdf as _pikepdf
        pikepdf = _pikepdf
        PIKEPDF_AVAILABLE = True
        _PIKEPDF_IMPORT_ERROR = ""
        return True
    except Exception as exc:  # pragma: no cover - optional native bridge path
        pikepdf = None
        PIKEPDF_AVAILABLE = False
        _PIKEPDF_IMPORT_ERROR = str(exc)
        try:
            logging.warning("Embedded QPDF backend unavailable; qpdf.exe/fallback path may be used: %s", exc)
        except Exception:
            pass
        return False


def pikepdf_structural_rewrite_pdf(input_pdf: str | Path, output_pdf: str | Path) -> tuple[bool, str]:
    """Rewrite a PDF through bundled pikepdf/libqpdf.

    This is the preferred structural backend for distribution builds because
    pikepdf wheels include libqpdf on common Windows/Python platforms, so end
    users do not need a separate qpdf.exe installation or a fixed helper path.
    """
    if not embedded_qpdf_backend_enabled():
        return False, "embedded qpdf backend disabled"
    if not ensure_pikepdf_available():
        return False, f"pikepdf unavailable: {_PIKEPDF_IMPORT_ERROR}"
    src = Path(input_pdf)
    dst = Path(output_pdf)
    try:
        if not src.exists() or src.stat().st_size <= 0:
            return False, "source pdf missing or empty"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.unlink(missing_ok=True)
        # pikepdf is a Python binding over libqpdf. Opening and saving rewrites
        # the PDF structure through libqpdf without launching an external exe.
        with pikepdf.open(str(src)) as pdf:
            pdf.save(str(dst))
        if dst.exists() and dst.stat().st_size > 0:
            return True, str(dst)
        return False, "pikepdf output missing or empty"
    except Exception as exc:
        try:
            if dst.exists() and dst.stat().st_size <= 0:
                dst.unlink(missing_ok=True)
        except Exception:
            pass
        return False, f"pikepdf rewrite failed: {exc}"



def ensure_qtpdf_available() -> bool:
    """Lazy-load QtPdf only when the heavy-layer renderer actually needs it."""
    global QPdfDocument, QT_PDF_AVAILABLE, _QTPDF_IMPORT_ATTEMPTED, _QTPDF_IMPORT_ERROR
    if not qtpdf_backend_enabled():
        QT_PDF_AVAILABLE = False
        return False
    if _QTPDF_IMPORT_ATTEMPTED:
        return bool(QT_PDF_AVAILABLE and QPdfDocument is not None)
    _QTPDF_IMPORT_ATTEMPTED = True
    try:
        from PySide6.QtPdf import QPdfDocument as _QPdfDocument
        QPdfDocument = _QPdfDocument
        QT_PDF_AVAILABLE = True
        _QTPDF_IMPORT_ERROR = ""
        return True
    except Exception as exc:  # pragma: no cover - optional native path
        QPdfDocument = None
        QT_PDF_AVAILABLE = False
        _QTPDF_IMPORT_ERROR = str(exc)
        try:
            logging.warning("QtPdf renderer unavailable; PyMuPDF fallback will be used: %s", exc)
        except Exception:
            pass
        return False


def get_qtpdf_document_class() -> Any:
    return QPdfDocument if ensure_qtpdf_available() else None

__all__ = [name for name in globals() if not name.startswith('_')]
