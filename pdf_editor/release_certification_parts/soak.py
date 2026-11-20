from __future__ import annotations

import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

import fitz
from PySide6.QtWidgets import QApplication

from .common import _process_rss_bytes, _wait_until

def _build_soak_pdf(path: Path, pages: int = 12) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    try:
        for index in range(max(2, int(pages))):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), f"Sunrise commercial soak page {index + 1}", fontsize=14)
            for row in range(14):
                y = 120 + row * 38
                page.insert_text((72, y), f"row={row} page={index + 1} packaged GUI endurance", fontsize=8)
                page.draw_rect(fitz.Rect(300, y - 12, 510, y + 10), color=(0.2, 0.3, 0.5), width=0.6)
        doc.save(path, garbage=4, deflate=True)
    finally:
        doc.close()

def run_main_window_release_soak(
    window: Any, app: QApplication, report_path: Path, duration_seconds: int
) -> int:
    """Run a bounded, user-like packaged-GUI endurance loop.

    The commercial release command uses at least 30 minutes.  Tests may request a
    shorter duration to validate the harness itself.  Network/update/session prompts
    remain disabled by CERTIFY_ENV exactly as in the packaged smoke.
    """
    from ..quality import assess_soak

    started = time.monotonic()
    requested = max(1, int(duration_seconds))
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    work_root = Path(tempfile.mkdtemp(prefix="SPE_COMMERCIAL_SOAK_", dir=str(report_path.parent)))
    sample = work_root / "한글_경로_상용_장기안정성.pdf"
    iterations = 0
    failures: list[dict[str, Any]] = []
    max_action_latency_ms = 0
    rss_start = _process_rss_bytes()
    rss_peak = rss_start
    checks: dict[str, Any] = {}
    try:
        _build_soak_pdf(sample)
        window._open_one_pdf(sample)
        if getattr(window, "work_docs", None):
            window.set_active_document(len(window.work_docs) - 1)
        doc = window.active_doc()
        if doc is None or int(getattr(doc, "page_count", 0) or 0) < 2:
            raise RuntimeError("commercial soak PDF did not open")
        window.render_current_page(immediate=True)
        if not _wait_until(app, lambda: not bool(getattr(window, "_rendering", False)), timeout_sec=8.0):
            raise RuntimeError("initial soak render did not settle")

        deadline = started + requested
        while time.monotonic() < deadline:
            cycle_started = time.monotonic()
            try:
                active = window.active_doc()
                if active is None:
                    raise RuntimeError("active document disappeared")
                page_count = int(getattr(active, "page_count", 0) or 0)
                current_page = int(getattr(active, "current_page", 0) or 0)
                if current_page + 1 < page_count:
                    window.next_page_action.trigger()
                else:
                    window.prev_page_action.trigger()
                if iterations % 4 == 0:
                    window.zoom_in_action.trigger()
                elif iterations % 4 == 1:
                    window.zoom_out_action.trigger()
                elif iterations % 4 == 2:
                    window.fit_width_action.trigger()
                else:
                    window.fit_page_action.trigger()
                window.render_current_page(immediate=True)
                settled = _wait_until(
                    app,
                    lambda: not bool(getattr(window, "_rendering", False)),
                    timeout_sec=3.0,
                )
                if not settled:
                    raise RuntimeError("render did not settle within 3 seconds")
                if iterations % 20 == 0:
                    # Save/reopen verification uses the live document bytes but does
                    # not invoke modal Save As UI during automated certification.
                    check_path = work_root / f"roundtrip_{iterations:06d}.pdf"
                    active.doc.save(check_path, garbage=3, deflate=True)
                    reopened = fitz.open(check_path)
                    try:
                        if reopened.page_count != page_count:
                            raise RuntimeError("save/reopen page-count mismatch")
                        probe = reopened[min(current_page, reopened.page_count - 1)].get_pixmap(
                            matrix=fitz.Matrix(0.25, 0.25), alpha=False
                        )
                        if probe.width <= 0 or probe.height <= 0:
                            raise RuntimeError("save/reopen raster empty")
                    finally:
                        reopened.close()
                    try:
                        check_path.unlink()
                    except Exception:
                        pass
            except Exception as exc:
                failures.append({"iteration": iterations, "error": f"{type(exc).__name__}: {exc}"})
            latency = int((time.monotonic() - cycle_started) * 1000)
            max_action_latency_ms = max(max_action_latency_ms, latency)
            iterations += 1
            rss_peak = max(rss_peak, _process_rss_bytes())
            # Keep event processing realistic but avoid a CPU-only synthetic spin.
            app.processEvents()
            time.sleep(0.01)

        duration = time.monotonic() - started
        rss_end = _process_rss_bytes()
        memory_growth = max(0, int(max(rss_peak, rss_end) - rss_start)) if rss_start else 0
        assessment = assess_soak(
            duration_seconds=duration,
            iterations=iterations,
            failures=len(failures),
            max_action_latency_ms=max_action_latency_ms,
            memory_growth_bytes=memory_growth,
            required_seconds=requested,
        )
        checks.update({
            "sample_exists": sample.exists(),
            "iterations": iterations,
            "failure_count": len(failures),
            "max_action_latency_ms": max_action_latency_ms,
            "rss_start_bytes": rss_start,
            "rss_peak_bytes": rss_peak,
            "rss_end_bytes": rss_end,
            "memory_growth_bytes": memory_growth,
            "assessment_reason": assessment.reason,
        })
        status = "PASS" if assessment.passed else "FAIL"
        rc = 0 if assessment.passed else 2
    except Exception as exc:
        duration = time.monotonic() - started
        status = "FAIL"
        rc = 3
        failures.append({"iteration": iterations, "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
    finally:
        payload = {
            "schema_version": "1.0",
            "product": "Sunrise PDF Editor",
            "version": "4.6.3",
            "mode": "commercial_packaged_gui_soak",
            "requested_seconds": requested,
            "status": status,
            "duration_seconds": round(time.monotonic() - started, 3),
            "pid": os.getpid(),
            "checks": checks,
            "failures": failures,
        }
        report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rc
