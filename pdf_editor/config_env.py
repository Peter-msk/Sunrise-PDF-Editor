from __future__ import annotations

"""Environment-backed runtime configuration for Sunrise PDF Editor.

This module centralizes SPE_* parsing so common.py can keep application data
models and UI/shared utilities separate from feature-toggle policy.  Values are
parsed at import time, matching the previous common.py behavior for constants.
Runtime lookup helpers are provided for the few options that should remain
call-time decisions.
"""

import os

FALSE_VALUES_BASIC = {"0", "false", "off", "disabled"}
FALSE_VALUES_EXTENDED = FALSE_VALUES_BASIC | {"none"}
FALSE_VALUES_WITH_FULL = FALSE_VALUES_EXTENDED | {"full"}
FALSE_VALUES_WITH_SYNC = FALSE_VALUES_EXTENDED | {"sync"}
FALSE_VALUES_WITH_THREAD = FALSE_VALUES_EXTENDED | {"thread"}
FALSE_VALUES_WITH_PYTHON = FALSE_VALUES_EXTENDED | {"python"}
FALSE_VALUES_WITH_RASTER = FALSE_VALUES_EXTENDED | {"raster", "software"}
TRUE_VALUES_BASIC = {"1", "true", "on", "yes"}
TRUE_VALUES_WITH_AUTO = TRUE_VALUES_BASIC | {"auto"}
TRUE_VALUES_WITH_SAFE = TRUE_VALUES_WITH_AUTO | {"safe"}
TRUE_VALUES_WITH_FORCE = TRUE_VALUES_BASIC | {"force"}
TRUE_VALUES_WITH_EXPERIMENTAL = TRUE_VALUES_BASIC | {"auto", "experimental"}
TRUE_VALUES_WITH_SHARED = TRUE_VALUES_BASIC | {"shared", "shm"}
TRUE_VALUES_WITH_ALLOW = TRUE_VALUES_BASIC | {"allow"}


def env_str(name: str, default: str = "") -> str:
    return str(os.environ.get(name, default) or default).strip()


def env_lower(name: str, default: str = "") -> str:
    return env_str(name, default).lower()


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, str(default)) or str(default))


def env_float(name: str, default: float) -> float:
    return float(os.environ.get(name, str(default)) or str(default))


def env_enabled_not_false(name: str, default: str = "1", false_values: set[str] | None = None) -> bool:
    raw = env_lower(name, default)
    return raw not in (false_values or FALSE_VALUES_EXTENDED)


def env_enabled_true_set(name: str, default: str = "0", true_values: set[str] | None = None) -> bool:
    raw = env_lower(name, default)
    return raw in (true_values or TRUE_VALUES_BASIC)


# Manual zoom entry boundaries.
PDF_MIN_ZOOM_PERCENT = env_float("SPE_MIN_ZOOM_PERCENT", 10)
PDF_MAX_ZOOM_PERCENT = env_float("SPE_MAX_ZOOM_PERCENT", 800)

# Native host preview UX tuning.
ONMAP_INITIAL_RENDER_DEFER_MS = env_int("SPE_ONMAP_INITIAL_RENDER_DEFER_MS", 1100)
ONMAP_NATIVE_ORIGINAL_FIRST_RENDER = env_enabled_not_false("SPE_ONMAP_NATIVE_ORIGINAL_FIRST_RENDER", "1")
# Layer ON/OFF is reflected automatically by default. Checkbox storms
# are still transactional: a per-document single-shot timer merges rapid user
# changes into one OCG commit and one current-viewport Native render.  The old
# manual boundary remains available as an emergency opt-out with
# SPE_ONMAP_AUTO_LAYER_PREVIEW=off.
ONMAP_AUTO_LAYER_PREVIEW_ENABLED = env_enabled_true_set("SPE_ONMAP_AUTO_LAYER_PREVIEW", "auto", TRUE_VALUES_WITH_SAFE)
ONMAP_AUTO_LAYER_COMMIT_DELAY_MS = env_int("SPE_ONMAP_AUTO_LAYER_COMMIT_DELAY_MS", 320)
ONMAP_AUTO_LAYER_COMMIT_ATLAS_READY_MS = env_int("SPE_ONMAP_AUTO_LAYER_COMMIT_ATLAS_READY_MS", 220)
ONMAP_AUTO_LAYER_COMMIT_ATLAS_BUILDING_MS = env_int("SPE_ONMAP_AUTO_LAYER_COMMIT_ATLAS_BUILDING_MS", 420)
ONMAP_AUTO_LAYER_COMMIT_FALLBACK_MS = env_int("SPE_ONMAP_AUTO_LAYER_COMMIT_FALLBACK_MS", 600)
ONMAP_AUTO_LAYER_COMMIT_RETRY_MS = env_int("SPE_ONMAP_AUTO_LAYER_COMMIT_RETRY_MS", 250)


# On-Map preview pipeline diagnostics and cache policy.
ONMAP_LAYER_PREVIEW_TRACE_ENABLED = env_enabled_not_false("SPE_ONMAP_LAYER_PREVIEW_TRACE", "1")
ONMAP_LAYER_STATE_HASH_CACHE_ENABLED = env_enabled_not_false("SPE_ONMAP_LAYER_STATE_HASH_CACHE", "1")
ONMAP_LAYER_STATE_HASH_CACHE_MAX_ITEMS = env_int("SPE_ONMAP_LAYER_STATE_HASH_CACHE_ITEMS", 96)
ONMAP_WORKER_SNAPSHOT_CACHE_ENABLED = env_enabled_not_false("SPE_ONMAP_WORKER_SNAPSHOT_CACHE", "1")
ONMAP_WORKER_SNAPSHOT_CACHE_MAX_ITEMS = env_int("SPE_ONMAP_WORKER_SNAPSHOT_CACHE_ITEMS", 8)
# P0/P1/P2: incremental-save snapshot pipeline.
# - Interactive preview snapshots skip the full qpdf/pikepdf structural rewrite
#   by default; export paths are unaffected (they do not use this snapshot).
# - Snapshot writes reuse a one-time copy of the source and apply only the OCG
#   default-config delta via saveIncr(), then run off the GUI thread.
ONMAP_INTERACTIVE_SNAPSHOT_QPDF_REWRITE = env_enabled_true_set("SPE_ONMAP_INTERACTIVE_QPDF_REWRITE", "0", TRUE_VALUES_WITH_SAFE)
ONMAP_SNAPSHOT_INCREMENTAL_ENABLED = env_enabled_not_false("SPE_ONMAP_SNAPSHOT_INCREMENTAL", "1")
ONMAP_SNAPSHOT_ASYNC_WRITE_ENABLED = env_enabled_not_false("SPE_ONMAP_SNAPSHOT_ASYNC_WRITE", "1")
# After this many incremental writes on one base copy, discard it and re-copy
# from the source so the snapshot file does not grow without bound.
ONMAP_SNAPSHOT_INCR_RESET_THRESHOLD = env_int("SPE_ONMAP_SNAPSHOT_INCR_RESET", 40)
ONMAP_LAYER_ATLAS_MODE = env_lower("SPE_ONMAP_LAYER_ATLAS", "auto")
ONMAP_LAYER_ATLAS_ENABLED = ONMAP_LAYER_ATLAS_MODE not in FALSE_VALUES_EXTENDED
ONMAP_LAYER_ATLAS_VALIDATE_MAX_DIFF = env_float("SPE_ONMAP_LAYER_ATLAS_VALIDATE_MAX_DIFF", 3.0)
ONMAP_MANUAL_PREVIEW_CANCEL_OBSOLETE_WORKER = env_enabled_not_false("SPE_ONMAP_MANUAL_PREVIEW_CANCEL_OBSOLETE_WORKER", "1")
ONMAP_CURRENT_VIEWPORT_REQUEST_PRIORITY = env_int("SPE_ONMAP_CURRENT_VIEWPORT_PRIORITY", 180)
ONMAP_MANUAL_PREVIEW_REQUEST_PRIORITY = env_int("SPE_ONMAP_MANUAL_PREVIEW_PRIORITY", 260)

# Layer input coalescing.
ONMAP_LIGHTWEIGHT_LAYER_INPUT_ENABLED = env_enabled_not_false("SPE_ONMAP_LIGHTWEIGHT_LAYER_INPUT", "1")
ONMAP_LAYER_DIRTY_MARK_DELAY_MS = env_int("SPE_ONMAP_LAYER_DIRTY_MARK_DELAY_MS", 220)

# Standard PDF regression guard.
STANDARD_PDF_REGRESSION_GUARD_ENABLED = env_enabled_not_false("SPE_STANDARD_PDF_GUARD", "1")
STANDARD_PDF_FORCE_LAYER_SCAN = env_enabled_true_set("SPE_STANDARD_PDF_FORCE_LAYER_SCAN", "0", TRUE_VALUES_WITH_FORCE)
PDF_PROFILE_PAGE_SAMPLE_LIMIT = env_int("SPE_PDF_PROFILE_PAGE_SAMPLE_LIMIT", 3)
PDF_PROFILE_LARGE_CANVAS_MAX_PAGES = env_int("SPE_PDF_PROFILE_LARGE_CANVAS_MAX_PAGES", 8)
PDF_PROFILE_LARGE_CANVAS_MIN_EDGE_PT = env_float("SPE_PDF_PROFILE_LARGE_CANVAS_MIN_EDGE_PT", 1800)
PDF_PROFILE_LARGE_CANVAS_MIN_AREA_PT2 = env_float("SPE_PDF_PROFILE_LARGE_CANVAS_MIN_AREA_PT2", 2200000)

# Viewport/tile preview renderer.
ONMAP_VIEWPORT_RENDER_ENABLED = env_enabled_not_false("SPE_ONMAP_VIEWPORT_RENDER", "auto", FALSE_VALUES_WITH_FULL)
ONMAP_VIEWPORT_RENDER_MIN_ZOOM = env_float("SPE_ONMAP_VIEWPORT_MIN_ZOOM", 0.45)
ONMAP_VIEWPORT_TILE_MARGIN_PX = env_int("SPE_ONMAP_VIEWPORT_TILE_MARGIN_PX", 520)
ONMAP_VIEWPORT_RENDER_DELAY_MS = env_int("SPE_ONMAP_VIEWPORT_DELAY_MS", 150)
ONMAP_VIEWPORT_TILE_MAX_PIXELS = env_int("SPE_ONMAP_VIEWPORT_TILE_MAX_PIXELS", 5800000)

# On-Map high-resolution replacement.
# Synchronous PyMuPDF low-res preview is opt-in because field traces showed it can block UI.
ONMAP_LOW_RES_PREVIEW_ENABLED = env_enabled_not_false("SPE_ONMAP_LOW_RES_PREVIEW", "0")
ONMAP_LOW_RES_PREVIEW_SCALE = max(0.10, min(0.85, env_float("SPE_ONMAP_LOW_RES_PREVIEW_SCALE", 0.34)))
ONMAP_LOW_RES_PREVIEW_MAX_PIXELS = max(120_000, env_int("SPE_ONMAP_LOW_RES_PREVIEW_MAX_PIXELS", 650000))
ONMAP_LOW_RES_PREVIEW_MIN_TILE_PIXELS = max(100_000, env_int("SPE_ONMAP_LOW_RES_PREVIEW_MIN_TILE_PIXELS", 900000))
ONMAP_LOW_RES_PREVIEW_COOLDOWN_MS = max(0, env_int("SPE_ONMAP_LOW_RES_PREVIEW_COOLDOWN_MS", 220))
ONMAP_LOW_RES_PREVIEW_REUSE_ENABLED = env_enabled_not_false("SPE_ONMAP_LOW_RES_PREVIEW_REUSE", "1")

# High-resolution replacement stability. Low-res preview is useful only if
# the high-res replacement is submitted after the viewport settles and stale
# high-res results are not applied to a newer viewport.
ONMAP_HIGH_RES_REPLACEMENT_IDLE_MS = max(70, env_int("SPE_ONMAP_HIGH_RES_REPLACEMENT_IDLE_MS", 120))
ONMAP_HIGH_RES_SUBMIT_COOLDOWN_MS = max(0, env_int("SPE_ONMAP_HIGH_RES_SUBMIT_COOLDOWN_MS", 70))
ONMAP_HIGH_RES_DISCARD_STALE_VIEWPORT = env_enabled_not_false("SPE_ONMAP_HIGH_RES_DISCARD_STALE_VIEWPORT", "1")

# Native interactive preview profile.
ONMAP_NATIVE_RENDER_PROFILE = env_lower("SPE_ONMAP_NATIVE_RENDER_PROFILE", "interactive")
ONMAP_NATIVE_INTERACTIVE_TILE_MAX_PIXELS = max(600_000, env_int("SPE_ONMAP_INTERACTIVE_TILE_MAX_PIXELS", 3800000))
ONMAP_RENDER_ARCH_REVIEW_ENABLED = env_enabled_not_false("SPE_ONMAP_RENDER_ARCH_REVIEW", "1")

# On-Map cache scheduler. Auto mode activates fixed-grid tiles only for
# documents classified as vector/OCG-heavy; standard PDFs keep the baseline path.
ONMAP_TILE_PYRAMID_MODE = env_lower("SPE_ONMAP_TILE_PYRAMID", "auto")
ONMAP_TILE_PYRAMID_ENABLED = ONMAP_TILE_PYRAMID_MODE not in FALSE_VALUES_EXTENDED
ONMAP_TILE_PYRAMID_TILE_PX = env_int("SPE_ONMAP_TILE_PYRAMID_TILE_PX", 896)
ONMAP_DISK_TILE_CACHE_ENABLED = env_enabled_true_set("SPE_ONMAP_DISK_TILE_CACHE", "safe", TRUE_VALUES_WITH_EXPERIMENTAL)
ONMAP_DISK_TILE_CACHE_MB = env_int("SPE_ONMAP_DISK_TILE_CACHE_MB", 768)
ONMAP_DISK_TILE_CACHE_MAX_ITEMS = env_int("SPE_ONMAP_DISK_TILE_CACHE_ITEMS", 4096)
ONMAP_LAYER_TRANSACTION_STABLE_HASH = env_enabled_not_false("SPE_ONMAP_LAYER_TRANSACTION_STABLE_HASH", "1")

# Layer scan and event-loop recovery.
ONMAP_LAZY_LAYER_SCAN_ENABLED = env_enabled_not_false("SPE_ONMAP_LAZY_LAYER_SCAN", "1")
ONMAP_LAZY_LAYER_SCAN_MIN_BYTES = env_int("SPE_ONMAP_LAZY_LAYER_SCAN_MIN_BYTES", 20 * 1024 * 1024)
ONMAP_LAZY_LAYER_SCAN_DELAY_MS = env_int("SPE_ONMAP_LAZY_LAYER_SCAN_DELAY_MS", 1600)
ONMAP_ASYNC_LAYER_SCAN_ENABLED = env_enabled_not_false("SPE_ONMAP_ASYNC_LAYER_SCAN", "1")
ONMAP_FITPAGE_PAN_RERENDER_ENABLED = env_enabled_true_set("SPE_ONMAP_FITPAGE_PAN_RERENDER", "0", TRUE_VALUES_WITH_AUTO)
ONMAP_FITPAGE_PAN_RENDER_DELAY_MS = env_int("SPE_ONMAP_FITPAGE_PAN_DELAY_MS", 900)
ONMAP_RESIZE_RENDER_DELAY_MS = env_int("SPE_ONMAP_RESIZE_RENDER_DELAY_MS", 650)

# Viewer transform features.  Enabled by default but used only for confirmed On-Map/heavy previews.
PDF_SMOOTH_ZOOM_ENABLED = env_enabled_not_false("SPE_SMOOTH_ZOOM", "on", FALSE_VALUES_BASIC)
PDF_CONTINUOUS_ZOOM_ENABLED = env_enabled_not_false("SPE_CONTINUOUS_ZOOM", "on", FALSE_VALUES_BASIC)
PDF_SMOOTH_ZOOM_FACTOR = env_float("SPE_SMOOTH_ZOOM_FACTOR", 1.075)
PDF_CONTINUOUS_ZOOM_FRAME_MS = env_int("SPE_CONTINUOUS_ZOOM_FRAME_MS", 16)
PDF_CONTINUOUS_ZOOM_DURATION_MS = env_int("SPE_CONTINUOUS_ZOOM_DURATION_MS", 72)
PDF_SMOOTH_ZOOM_RENDER_DELAY_MS = env_int("SPE_SMOOTH_ZOOM_RENDER_DELAY_MS", 120)
# HOTFIX10+ / On-Map PERF REVIEWED: make wheel zoom feel immediate by
# showing the target transform on the first frame, then rasterizing the precise
# tile after the input is idle.  Final/export rendering quality is unaffected.
PDF_CONTINUOUS_ZOOM_IMMEDIATE_TARGET = env_enabled_not_false("SPE_CONTINUOUS_ZOOM_IMMEDIATE_TARGET", "1", FALSE_VALUES_BASIC)
# During transient wheel zoom, prefer fast pixmap composition over high-quality
# resampling.  The precise high-quality tile replaces this temporary view.
PDF_TRANSIENT_ZOOM_FAST_PAINT = env_enabled_not_false("SPE_TRANSIENT_ZOOM_FAST_PAINT", "1", FALSE_VALUES_BASIC)

# Structural PDF rewrite backend.
NATIVE_LAYER_STRUCTURAL_ENGINE_MODE = env_lower("SPE_LAYER_STRUCTURAL_ENGINE", "auto")

# Worker / Native Host render path.
# On-Map render backend selection.
# pdfium_native: bundled C++ PDFium Native Host.
# mupdf/pymupdf: isolated PyMuPDF/MuPDF process renderer.
# auto/hybrid: try PDFium Native Host first, then allow MuPDF fallback when native is unavailable.
ONMAP_RENDER_BACKEND = env_lower("SPE_ONMAP_RENDER_BACKEND", "pdfium_native")

ONMAP_WORKER_RENDER_MODE = env_lower("SPE_ONMAP_WORKER_RENDER", "auto")
ONMAP_WORKER_RENDER_ENABLED = ONMAP_WORKER_RENDER_MODE not in FALSE_VALUES_WITH_SYNC
ONMAP_WORKER_RENDER_MIN_FILE_BYTES = env_int("SPE_ONMAP_WORKER_MIN_BYTES", 12 * 1024 * 1024)
ONMAP_NATIVE_HOST_RUNTIME_REQUIRED = env_enabled_not_false("SPE_ONMAP_NATIVE_RUNTIME_REQUIRED", "1", FALSE_VALUES_WITH_PYTHON)
ONMAP_ALLOW_SLOW_PYTHON_ONMAP_FALLBACK = env_enabled_true_set("SPE_ALLOW_SLOW_PYTHON_ONMAP_FALLBACK", "0", TRUE_VALUES_WITH_ALLOW)
ONMAP_WORKER_SNAPSHOT_KEEP_MAX = env_int("SPE_ONMAP_WORKER_SNAPSHOT_KEEP_MAX", 4)
ONMAP_WORKER_PROCESS_MODE = env_lower("SPE_ONMAP_WORKER_PROCESS", "auto")
ONMAP_WORKER_PROCESS_ENABLED = ONMAP_WORKER_PROCESS_MODE not in FALSE_VALUES_WITH_THREAD

# Viewport cache / Python fallback transport.
ONMAP_TILE_CACHE_ENABLED = env_enabled_not_false("SPE_ONMAP_TILE_CACHE", "auto")
ONMAP_TILE_CACHE_MAX_BYTES = env_int("SPE_ONMAP_TILE_CACHE_MB", 512) * 1024 * 1024
ONMAP_TILE_CACHE_MAX_ITEMS = env_int("SPE_ONMAP_TILE_CACHE_ITEMS", 256)
ONMAP_WORKER_SHARED_MEMORY_ENABLED = env_enabled_not_false("SPE_ONMAP_SHARED_MEMORY", "on")
ONMAP_WORKER_SHARED_MEMORY_MIN_BYTES = env_int("SPE_ONMAP_SHARED_MEMORY_MIN_BYTES", 1048576)

# Native Host tile transport abstraction.
ONMAP_NATIVE_TILE_TRANSPORT = env_lower("SPE_NATIVE_TILE_TRANSPORT", "shared_memory")
ONMAP_NATIVE_MMAP_FILE_MIN_BYTES = env_int("SPE_NATIVE_MMAP_FILE_MIN_BYTES", 2 * 1024 * 1024)
ONMAP_NATIVE_SHARED_MEMORY_ENABLED = env_enabled_true_set("SPE_NATIVE_SHARED_MEMORY", "1", TRUE_VALUES_WITH_SHARED)
ONMAP_NATIVE_SHARED_MEMORY_MIN_BYTES = env_int("SPE_NATIVE_SHARED_MEMORY_MIN_BYTES", 4 * 1024 * 1024)
ONMAP_NATIVE_SUBMIT_COALESCE_MS = env_int("SPE_ONMAP_NATIVE_SUBMIT_COALESCE_MS", 70)

# Shared-memory reliability and Native Host recovery policy.
ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED = env_enabled_not_false("SPE_ONMAP_SHARED_MEMORY_RELEASE_AUDIT", "1")
ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS = max(500, env_int("SPE_ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS", 3500))
ONMAP_SHARED_MEMORY_MAX_TILE_BYTES = max(4 * 1024 * 1024, env_int("SPE_ONMAP_SHARED_MEMORY_MAX_TILE_MB", 512) * 1024 * 1024)
ONMAP_SHARED_MEMORY_FALLBACK_TO_FILE_ENABLED = env_enabled_not_false("SPE_ONMAP_SHARED_MEMORY_FALLBACK_TO_FILE", "1")
ONMAP_NATIVE_HOST_HEARTBEAT_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_HEARTBEAT", "1")
ONMAP_NATIVE_HOST_HEARTBEAT_INTERVAL_MS = max(1000, env_int("SPE_ONMAP_NATIVE_HEARTBEAT_INTERVAL_MS", 5000))
ONMAP_NATIVE_HOST_RECOVERY_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_RECOVERY", "1")
ONMAP_NATIVE_HOST_RESTART_MAX = max(0, env_int("SPE_ONMAP_NATIVE_RESTART_MAX", 2))
ONMAP_NATIVE_HOST_RESTART_COOLDOWN_MS = max(500, env_int("SPE_ONMAP_NATIVE_RESTART_COOLDOWN_MS", 2500))
ONMAP_NATIVE_HOST_STATUS_TRACE_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_STATUS_TRACE", "1")

# Performance cache and viewport scheduler policy.
ONMAP_TILE_COVERING_CACHE_LOOKUP_ENABLED = env_enabled_not_false("SPE_ONMAP_TILE_COVERING_CACHE_LOOKUP", "1")
ONMAP_VIEWPORT_PREFETCH_ENABLED = env_enabled_not_false("SPE_ONMAP_VIEWPORT_PREFETCH", "1")
ONMAP_VIEWPORT_PREFETCH_DELAY_MS = max(120, env_int("SPE_ONMAP_VIEWPORT_PREFETCH_DELAY_MS", 260))
ONMAP_VIEWPORT_PREFETCH_MARGIN_PX = max(64, env_int("SPE_ONMAP_VIEWPORT_PREFETCH_MARGIN_PX", 260))
ONMAP_DIAGNOSTIC_STATUS_ENABLED = env_enabled_not_false("SPE_ONMAP_DIAGNOSTIC_STATUS", "1")
ONMAP_TILE_CACHE_NEAR_ZOOM_TOLERANCE = max(0.0001, env_float("SPE_ONMAP_TILE_CACHE_NEAR_ZOOM_TOLERANCE", 0.0015))
ONMAP_NEAR_ZOOM_PLACEHOLDER_ENABLED = env_enabled_not_false("SPE_ONMAP_NEAR_ZOOM_PLACEHOLDER", "1")
ONMAP_NEAR_ZOOM_MIN_SCALE = max(0.25, min(1.0, env_float("SPE_ONMAP_NEAR_ZOOM_MIN_SCALE", 0.70)))
ONMAP_NEAR_ZOOM_MAX_SCALE = max(1.0, min(3.0, env_float("SPE_ONMAP_NEAR_ZOOM_MAX_SCALE", 1.40)))
ONMAP_PREFETCH_REQUEST_PRIORITY = env_int("SPE_ONMAP_PREFETCH_PRIORITY", 40)
ONMAP_NATIVE_PRIORITY_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_PRIORITY", "1")

# Preview compositor.  Review baseline keeps OpenGL opt-in.
ONMAP_PREVIEW_COMPOSITOR_MODE = env_lower("SPE_ONMAP_COMPOSITOR", "off")
ONMAP_OPENGL_COMPOSITOR_ENABLED = ONMAP_PREVIEW_COMPOSITOR_MODE not in FALSE_VALUES_WITH_RASTER
ONMAP_OPENGL_COMPOSITOR_VSYNC = env_enabled_not_false("SPE_ONMAP_OPENGL_VSYNC", "1")
ONMAP_OPENGL_COMPOSITOR_SAMPLES = env_int("SPE_ONMAP_OPENGL_SAMPLES", 0)


def embedded_qpdf_backend_enabled() -> bool:
    """Return whether bundled pikepdf/libqpdf may be used."""
    return env_lower("SPE_LAYER_STRUCTURAL_ENGINE", "auto") not in FALSE_VALUES_EXTENDED


def qtpdf_backend_mode() -> str:
    """Return QtPdf backend mode from SPE_RENDER_BACKEND/SPE_LAYER_RENDER_BACKEND."""
    raw = (env_str("SPE_RENDER_BACKEND", "") or env_str("SPE_LAYER_RENDER_BACKEND", "")).lower()
    if not raw:
        return "auto"
    aliases = {
        "native": "auto",
        "qtpdf-auto": "auto",
        "qt": "qtpdf",
        "qtpdf": "qtpdf",
        "pdfium": "qtpdf",
        "fitz": "pymupdf",
        "mupdf": "pymupdf",
        "pymupdf": "pymupdf",
        "off": "off",
        "false": "off",
        "0": "off",
        "disabled": "off",
    }
    return aliases.get(raw, "auto")


def qtpdf_backend_enabled() -> bool:
    return qtpdf_backend_mode() not in {"off", "disabled", "pymupdf"}


def onmap_preview_quality_mode() -> str:
    """Return preview quality mode for large layer PDFs."""
    raw = env_lower("SPE_ONMAP_PREVIEW_QUALITY", "balanced")
    if raw in {"fast", "low", "safe", "1"}:
        return "fast"
    if raw in {"balanced", "normal", "medium", "2"}:
        return "balanced"
    return "sharp"


def explicit_qpdf_executable() -> str:
    return env_str("SPE_QPDF_EXE", "").strip().strip('"')

# Native render host process switches used by render_worker.py.
ONMAP_NATIVE_RENDER_HOST_MODE = env_lower("SPE_ONMAP_NATIVE_RENDER_HOST", "auto")
ONMAP_NATIVE_RENDER_TIMEOUT_MS = env_int("SPE_ONMAP_NATIVE_RENDER_TIMEOUT_MS", 45000)
ONMAP_NATIVE_RENDER_HOST_PATH = env_str("SPE_ONMAP_NATIVE_RENDER_HOST_PATH", "").strip().strip('"')

# v4.6.3: dual native PDFium backend policy.
# - outprocess preserves the proven SunriseRenderHost.exe crash-isolation path.
# - inprocess loads SunriseRenderCore.dll inside the signed main executable.
# - auto prefers outprocess for ordinary documents and inprocess for secure
#   direct-read documents, with one controlled failover to the other backend.
ONMAP_NATIVE_BACKEND_MODE = env_lower("SPE_ONMAP_NATIVE_BACKEND", "auto")
ONMAP_NATIVE_INPROCESS_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_INPROCESS", "1")
ONMAP_NATIVE_OUTPROCESS_ENABLED = env_enabled_not_false("SPE_ONMAP_NATIVE_OUTPROCESS", "1")
SECURE_PREFER_INPROCESS_BACKEND = env_enabled_not_false("SPE_SECURE_PREFER_INPROCESS", "1")
ONMAP_NATIVE_INPROCESS_CORE_PATH = env_str("SPE_ONMAP_NATIVE_INPROCESS_CORE_PATH", "").strip().strip('"')
ONMAP_NATIVE_INPROCESS_RESULT_JSON_BYTES = max(8192, env_int("SPE_ONMAP_NATIVE_INPROCESS_RESULT_JSON_BYTES", 65536))


def explicit_inprocess_render_core_path() -> str:
    return env_str("SPE_ONMAP_NATIVE_INPROCESS_CORE_PATH", ONMAP_NATIVE_INPROCESS_CORE_PATH or "").strip().strip('"')


def native_render_host_requested() -> bool:
    raw = env_lower("SPE_ONMAP_NATIVE_RENDER_HOST", ONMAP_NATIVE_RENDER_HOST_MODE or "auto")
    return raw not in FALSE_VALUES_WITH_PYTHON


def native_render_host_force() -> bool:
    raw = env_lower("SPE_ONMAP_NATIVE_RENDER_HOST", ONMAP_NATIVE_RENDER_HOST_MODE or "auto")
    return raw in {"1", "true", "on", "force", "native", "required"}


def explicit_native_render_host_path() -> str:
    return env_str("SPE_ONMAP_NATIVE_RENDER_HOST_PATH", ONMAP_NATIVE_RENDER_HOST_PATH or "").strip().strip('"')


def onmap_render_backend_mode() -> str:
    """Return the active On-Map viewport render backend mode."""
    mode = str(ONMAP_RENDER_BACKEND or "pdfium_native").strip().lower().replace("-", "_")
    aliases = {
        "pdfium": "pdfium_native",
        "native": "pdfium_native",
        "pdfium_shared_memory": "pdfium_native",
        "mupdf_process": "mupdf",
        "python_mupdf": "mupdf",
        "pymupdf": "mupdf",
        "python": "mupdf",
        "hybrid": "auto",
    }
    mode = aliases.get(mode, mode)
    if mode not in {"pdfium_native", "mupdf", "auto"}:
        return "pdfium_native"
    return mode


def onmap_mupdf_backend_requested() -> bool:
    return onmap_render_backend_mode() == "mupdf"


def onmap_hybrid_backend_requested() -> bool:
    return onmap_render_backend_mode() == "auto"

# v4.6.3: SecureDisk / DLP-compatible direct-read path.
# The normal path-based renderer remains the default and is not modified.  These
# switches govern only the fallback path used after a normal open fails.
SECURE_DIRECT_READ_ENABLED = env_enabled_not_false("SPE_SECURE_DIRECT_READ", "1")
SECURE_DIRECT_READ_FORCE = env_enabled_true_set("SPE_SECURE_DIRECT_READ_FORCE", "0", TRUE_VALUES_WITH_FORCE)
SECURE_NATIVE_SHARED_INPUT_ENABLED = env_enabled_not_false("SPE_SECURE_NATIVE_SHARED_INPUT", "1")
SECURE_MEMORY_SNAPSHOT_ENABLED = env_enabled_not_false("SPE_SECURE_MEMORY_SNAPSHOT", "1")
# Reserved for a future immutable-buffer worker.  The current secure snapshot
# serializes the GUI-owned live fitz.Document synchronously for correctness.
SECURE_MEMORY_SNAPSHOT_ASYNC_ENABLED = env_enabled_true_set("SPE_SECURE_MEMORY_SNAPSHOT_ASYNC", "0", TRUE_VALUES_WITH_FORCE)
SECURE_AUTOSAVE_PDF_ENABLED = env_enabled_true_set("SPE_SECURE_AUTOSAVE_PDF", "0", TRUE_VALUES_WITH_ALLOW)
SECURE_RECENT_FILE_PATH_ENABLED = env_enabled_true_set("SPE_SECURE_RECENT_PATH", "0", TRUE_VALUES_WITH_ALLOW)
SECURE_DIAGNOSTIC_LOG_ENABLED = env_enabled_not_false("SPE_SECURE_DIAGNOSTIC_LOG", "1")
SECURE_SHARED_DOCUMENT_MAX_BYTES = max(8 * 1024 * 1024, env_int("SPE_SECURE_SHARED_DOCUMENT_MAX_BYTES", 4 * 1024 * 1024 * 1024))
