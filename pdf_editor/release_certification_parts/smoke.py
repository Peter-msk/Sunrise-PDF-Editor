from __future__ import annotations

import json
import os
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

import fitz
from PySide6.QtWidgets import QApplication

from .common import _action_snapshot, _wait_until

def _build_smoke_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    try:
        for index in range(2):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), f"Sunrise PDF Editor release certification {index + 1}", fontsize=14)
            page.insert_text((72, 110), "Packaged EXE -> Qt -> PDF open -> render -> navigation -> zoom", fontsize=9)
            page.draw_rect(fitz.Rect(72, 150, 520, 360), color=(0.15, 0.25, 0.45), width=1.2)
        doc.set_metadata({"title": "Sunrise release certification sample", "author": "Sunrise Group"})
        doc.save(path, garbage=4, deflate=True)
    finally:
        doc.close()

def run_main_window_release_smoke(window: Any, app: QApplication, report_path: Path) -> int:
    """Document-independent packaged MainWindow startup/action certification.

    Company PCs may enforce DLP policies that deny PDF/XLS/HWP file access.
    The core /release build therefore validates the exact packaged GUI shell,
    QAction wiring and Qt event processing without creating or opening a document.
    Document I/O/rendering remains an explicit external/full/commercial gate.
    """
    started = time.monotonic()
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    checks: dict[str, Any] = {}
    errors: list[str] = []
    try:
        checks["window_title"] = "Sunrise PDF Editor" in str(window.windowTitle())
        checks["window_visible"] = bool(window.isVisible())
        action_info = _action_snapshot(window)
        checks["actions"] = action_info
        checks["action_wiring"] = (
            action_info["count"] >= 100
            and action_info["nonempty_names"] >= 100
            and all(action_info["required"].values())
        )
        app.processEvents()
        checks["event_loop"] = True
        checks["document_io_attempted"] = False
        required = ("window_title", "window_visible", "action_wiring", "event_loop")
        passed = all(bool(checks.get(name)) for name in required) and checks.get("document_io_attempted") is False
        status = "PASS" if passed else "FAIL"
        return_code = 0 if passed else 2
    except Exception as exc:
        status = "FAIL"
        return_code = 3
        errors.append(f"{type(exc).__name__}: {exc}")
        errors.append(traceback.format_exc())
    finally:
        payload = {
            "schema_version": "1.1",
            "product": "Sunrise PDF Editor",
            "version": "4.6.3",
            "profile": "corporate_safe_startup",
            "status": status,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "pid": os.getpid(),
            "checks": checks,
            "errors": errors,
        }
        report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return return_code

def run_main_window_document_smoke(window: Any, app: QApplication, report_path: Path) -> int:
    """Optional document-I/O packaged smoke for a document-permitted Windows PC."""
    started = time.monotonic()
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    work_root = Path(tempfile.mkdtemp(prefix="SPE_RELEASE_DOC_CERTIFY_", dir=str(report_path.parent)))
    sample = work_root / "한글_경로_릴리즈_인증.pdf"
    checks: dict[str, Any] = {}
    errors: list[str] = []
    try:
        _build_smoke_pdf(sample)
        checks["sample_exists"] = sample.is_file() and sample.stat().st_size > 0
        checks["window_title"] = "Sunrise PDF Editor" in str(window.windowTitle())
        action_info = _action_snapshot(window)
        checks["actions"] = action_info
        checks["action_wiring"] = (
            action_info["count"] >= 100
            and action_info["nonempty_names"] >= 100
            and all(action_info["required"].values())
        )
        window._open_one_pdf(sample)
        if getattr(window, "work_docs", None):
            window.set_active_document(len(window.work_docs) - 1)
        app.processEvents()
        doc = window.active_doc()
        checks["pdf_open"] = bool(doc is not None)
        checks["page_count"] = int(getattr(doc, "page_count", 0) or 0) if doc is not None else 0
        checks["unicode_source_name"] = str(getattr(doc, "path", "")).endswith(sample.name) if doc is not None else False
        if doc is not None:
            window.render_current_page(immediate=True)
            checks["first_page_render"] = bool(_wait_until(
                app,
                lambda: (
                    getattr(window, "_rendered_pixmap", None) is not None
                    or (
                        getattr(getattr(window, "viewer", None), "page_label", None) is not None
                        and getattr(window.viewer.page_label, "pixmap", lambda: None)() is not None
                    )
                ),
                timeout_sec=8.0,
            ))
            before_page = int(getattr(doc, "current_page", 0) or 0)
            window.next_page_action.trigger()
            _wait_until(app, lambda: int(getattr(doc, "current_page", 0) or 0) != before_page, timeout_sec=2.0)
            checks["next_page"] = int(getattr(doc, "current_page", 0) or 0) == 1
            zoom_before = float(getattr(doc, "zoom", 1.0) or 1.0)
            window.zoom_in_action.trigger()
            _wait_until(app, lambda: float(getattr(doc, "zoom", 1.0) or 1.0) > zoom_before, timeout_sec=2.0)
            checks["zoom_in"] = float(getattr(doc, "zoom", 1.0) or 1.0) > zoom_before
            window.fit_page_action.trigger()
            app.processEvents()
            checks["fit_page_action"] = bool(getattr(doc, "fit_page", False))
        required = (
            "sample_exists", "window_title", "action_wiring", "pdf_open",
            "unicode_source_name", "first_page_render", "next_page", "zoom_in", "fit_page_action",
        )
        passed = all(bool(checks.get(name)) for name in required) and checks.get("page_count") == 2
        status = "PASS" if passed else "FAIL"
        return_code = 0 if passed else 2
    except Exception as exc:
        status = "FAIL"
        return_code = 3
        errors.append(f"{type(exc).__name__}: {exc}")
        errors.append(traceback.format_exc())
    finally:
        try:
            for item in list(getattr(window, "work_docs", []) or []):
                try:
                    item.doc.close()
                except Exception:
                    pass
        except Exception:
            pass
        payload = {
            "schema_version": "1.1",
            "product": "Sunrise PDF Editor",
            "version": "4.6.3",
            "profile": "document_runtime",
            "status": status,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "pid": os.getpid(),
            "checks": checks,
            "errors": errors,
        }
        report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            import shutil
            shutil.rmtree(work_root, ignore_errors=True)
        except Exception:
            pass
    return return_code
