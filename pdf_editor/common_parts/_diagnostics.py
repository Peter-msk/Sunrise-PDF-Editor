from __future__ import annotations

from ._imports import *
from ._constants import (
    APP_VERSION,
    ONMAP_EXPORT_PNG_MODE_ALPHA,
    ONMAP_EXPORT_PNG_MODE_EDGE_WHITE,
)
from ._settings import app_data_dir

LOG_PATH = app_data_dir() / "Sunrise_PDF_Editor_error.log"
CRASH_LOG_PATH = app_data_dir() / "Sunrise_PDF_Editor_crash.log"
ONMAP_TRACE_PATH = app_data_dir() / "Sunrise_PDF_Editor_onmap_trace.log"

logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

_FATAL_LOG_FILE = None
_DIAGNOSTICS_INSTALLED = False


def _append_text_log(path: Path, text: str) -> None:
    from ..diagnostics.trace import append_text_log
    append_text_log(path, text)
def diag_event(event: str, **payload: Any) -> None:
    from ..diagnostics.trace import diag_event_to_path
    diag_event_to_path(ONMAP_TRACE_PATH, event, dict(payload or {}))
def force_image_file_dpi_metadata(path: str | Path, dpi: int, *, context: str = "image_export") -> bool:
    from ..export.image_finalize import force_image_file_dpi_metadata as _force_image_file_dpi_metadata
    return _force_image_file_dpi_metadata(path, dpi, context=context, diag_callback=diag_event)
def apply_png_export_transparency_mode(
    path: str | Path,
    dpi: int,
    mode: str = ONMAP_EXPORT_PNG_MODE_ALPHA,
    *,
    threshold: int = 12,
    context: str = "png_export",
) -> bool:
    from ..export.png_transparency import apply_png_export_transparency_mode as _apply_png_export_transparency_mode
    return _apply_png_export_transparency_mode(
        path,
        dpi,
        mode,
        threshold=threshold,
        context=context,
        mode_alpha=ONMAP_EXPORT_PNG_MODE_ALPHA,
        mode_edge_white=ONMAP_EXPORT_PNG_MODE_EDGE_WHITE,
        diag_callback=diag_event,
    )
def install_diagnostics() -> None:
    """Install crash/exception hooks once per process."""
    global _FATAL_LOG_FILE, _DIAGNOSTICS_INSTALLED
    if _DIAGNOSTICS_INSTALLED:
        return
    _DIAGNOSTICS_INSTALLED = True
    try:
        CRASH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        _FATAL_LOG_FILE = open(CRASH_LOG_PATH, "a", encoding="utf-8", errors="replace", buffering=1)
        _FATAL_LOG_FILE.write("\n=== Sunrise PDF Editor diagnostics start " + datetime.now().isoformat() + " ===\n")
        _FATAL_LOG_FILE.write(f"version={APP_VERSION} python={sys.version.replace(chr(10), ' ')} platform={sys.platform}\n")
        try:
            _FATAL_LOG_FILE.write(f"pymupdf={getattr(fitz, 'VersionBind', '?')}\n")
        except Exception:
            pass
        faulthandler.enable(file=_FATAL_LOG_FILE, all_threads=True)
    except Exception as exc:
        logging.exception("faulthandler setup failed: %s", exc)

    old_hook = sys.excepthook

    def _excepthook(exc_type, exc, tb):
        try:
            text = "\n=== Unhandled exception " + datetime.now().isoformat() + " ===\n"
            text += "".join(traceback.format_exception(exc_type, exc, tb))
            _append_text_log(CRASH_LOG_PATH, text)
            logging.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        finally:
            try:
                old_hook(exc_type, exc, tb)
            except Exception:
                pass

    sys.excepthook = _excepthook

    try:
        old_thread_hook = threading.excepthook

        def _thread_hook(args):
            try:
                text = "\n=== Unhandled thread exception " + datetime.now().isoformat() + " ===\n"
                text += "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
                _append_text_log(CRASH_LOG_PATH, text)
                logging.critical("Unhandled thread exception", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
            finally:
                try:
                    old_thread_hook(args)
                except Exception:
                    pass

        threading.excepthook = _thread_hook
    except Exception:
        pass

    diag_event("diagnostics_installed", log=str(LOG_PATH), crash_log=str(CRASH_LOG_PATH), onmap_trace=str(ONMAP_TRACE_PATH))

__all__ = [name for name in globals() if not name.startswith('_')]
