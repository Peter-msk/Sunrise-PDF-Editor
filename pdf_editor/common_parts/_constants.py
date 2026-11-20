from __future__ import annotations

from ._imports import *
from ._optional_backends import *
from ..viewport.onmap_compositor_policy import decide_compositor

APP_NAME = "Sunrise PDF Editor"
APP_INTERNAL_NAME = "Sunrise_PDF_Editor"
APP_EXECUTABLE_NAME = "Sunrise_PDF_Editor"
APP_PUBLISHER = "Sunrise Group"
APP_BRAND_GROUP = "Sunrise Group"
APP_PRODUCT_ID = "SUNRISE-PDF-EDITOR-WIN-DESKTOP"
APP_SECURITY_PROFILE = "ENTERPRISE_SAFE_UPDATE_POLICY"
APP_RUNTIME_POLICY = "NO_POWERSHELL_NO_RUNTIME_REGISTRY"
APP_SETTINGS_BACKEND = "settings.json"
APP_VERSION = "4.6.3"
DEFAULT_ZOOM = 1.25
# Manual zoom entry boundaries.  Keep the renderer-internal max aligned with
# the existing 8.0 zoom clamp, but expose it as a percent so users can type
# an exact value such as 75, 125, 175.5, 300, etc.
THUMBNAIL_WIDTH = 145
PAGE_GAP = 18
TECH_ADVISORY = "문의사항 : ceo_k_sunrise@gmail.com"
MAX_UNDO_COUNT = 10
MAX_UNDO_TOTAL_BYTES = 300 * 1024 * 1024
MAX_SINGLE_SNAPSHOT_BYTES = 80 * 1024 * 1024
LARGE_FILE_WARNING_BYTES = 300 * 1024 * 1024
LARGE_PAGE_WARNING_COUNT = 500
MOVABLE_ANNOT_TYPES = {"FreeText", "Text", "Stamp", "Square", "Line", "Circle"}

# GitHub update/notice endpoints.
# Sunrise Capture style: GitHub Pages latest.json / notice.txt are the primary runtime endpoints.
GITHUB_REPOSITORY_URL = "https://github.com/Peter-msk/Sunrise-PDF-Editor"
GITHUB_RELEASES_URL = "https://github.com/Peter-msk/Sunrise-PDF-Editor/releases/latest"
GITHUB_PAGES_BASE_URL = "https://peter-msk.github.io/Sunrise-PDF-Editor"
GITHUB_RAW_BASE_URL = "https://raw.githubusercontent.com/Peter-msk/Sunrise-PDF-Editor/main"
LATEST_INSTALLER_NAME = "Sunrise_PDF_Editor_Setup_v4_6_3.exe"
APP_UPDATER_EXE_NAME = "SunrisePDFEditorUpdater.exe"
UPDATE_REQUEST_FILE_NAME = "update_request.json"
UPDATE_MANIFEST_URL = os.environ.get(
    "PDF_EDITOR_UPDATE_MANIFEST_URL",
    f"{GITHUB_PAGES_BASE_URL}/latest.json",
)
NOTICE_URL = os.environ.get(
    "PDF_EDITOR_NOTICE_URL",
    f"{GITHUB_PAGES_BASE_URL}/notice.txt",
)
UPDATE_MANIFEST_FALLBACK_URLS = [f"{GITHUB_RAW_BASE_URL}/latest.json"]
NOTICE_FALLBACK_URLS = [f"{GITHUB_RAW_BASE_URL}/notice.txt"]
NOTICE_CHECK_INTERVAL_MS = 60 * 60 * 1000
UPDATE_CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000
NETWORK_TIMEOUT_SECONDS = 5
UPDATE_DOWNLOAD_TIMEOUT_SECONDS = 60
UPDATE_DOWNLOAD_CHUNK_BYTES = 256 * 1024
MAX_SECURITY_SCAN_XREFS = 12000
# On-Map / high-volume layer preview quality.
# Earlier builds used a very conservative 1.2 MP preview cap to avoid crashes,
# but that made map linework visibly softer than dedicated PDF viewers.  Keep a
# safe fast cap for passive renders, and use a sharper cap when the user
# explicitly presses [미리보기 갱신].
# Preview is intentionally speed-first. Export has a separate high-quality path.
ONMAP_MAX_PREVIEW_PIXELS_FAST = 900_000
ONMAP_MAX_PREVIEW_PIXELS = 1_800_000
ONMAP_MAX_PREVIEW_PIXELS_SHARP = 4_000_000
ONMAP_RENDER_DELAY_MS = 1400
ONMAP_RERENDER_DELAY_MS = 700
# Native host preview UX tuning.  Initial On-Map rendering should not block a
# drag/drop or file-open event just to materialize a snapshot PDF.  The first
# unchanged layer state may be rendered from the original PDF path; committed
# layer changes still use a synchronized snapshot.
# Layer input must stay lightweight. Do not rebuild the layer tree or
# touch render caches on every checkbox click; coalesce the visible-status update
# and keep rendering behind the explicit preview boundary unless auto-preview is
# enabled by the user.
# General OCG layer PDFs also use delayed batch-commit, because users may
# rapidly toggle several layers in the panel.  Commit once, then render once.
LAYER_BATCH_COMMIT_DELAY_MS = 450
LAYER_BATCH_COMMIT_MAX_DELAY_MS = 900
# Large layered PDFs behave like map/CAD drawings even when they are not named On-Map.
# Use a conservative manual-preview boundary to prevent layer-click storms from
# mutating OCG state and rendering giant pixmaps repeatedly.
HEAVY_LAYER_FILE_BYTES = 25 * 1024 * 1024
HEAVY_LAYER_COUNT_THRESHOLD = 8
HEAVY_LAYER_FORCE_COUNT_THRESHOLD = 20
HEAVY_LAYER_MAX_PREVIEW_PIXELS = 2_400_000
HEAVY_LAYER_MAX_PREVIEW_PIXELS_SHARP = 4_000_000
HEAVY_LAYER_MAX_CACHE_ITEMS = 2
HEAVY_LAYER_THUMBNAIL_SKIP_FILE_BYTES = 20 * 1024 * 1024

# Standard PDF regression guard.
# On-Map tuning must not silently change the viewer behavior of ordinary
# reports, scanned documents, manuals, or other general PDFs.  Large file size
# alone is no longer enough to enter the On-Map/heavy-layer fast path; a PDF
# must also look like a map/CAD canvas or expose enough OCG layers after scan.
# Viewport/tile preview renderer.  This is the PDF-XChange-like direction: do not
# rasterize the entire map page for every pan/zoom.  Render only the visible
# viewport plus a small guard margin, then keep that tile until the user scrolls
# outside it.  Export remains a separate full-resolution DPI path.
# Separate interactive preview rendering from final/export rendering.
# The native host can use cheaper PDFium flags for on-screen pan/zoom previews
# while preserving high-quality export paths.  This is the first low-risk
# fundamental speed lever after event-loop stabilization.
# Tile pyramid/cache workflow.  Native rendering is still the engine, but
# the viewer should not ask it to redraw the same map area repeatedly.  Align
# viewport tiles to a stable grid and persist completed tiles to disk so panning,
# zoom revisits, and repeated layer presets can reuse rasterized map tiles.

# Stability recovery mode for very large On-Map PDFs.  Opening and layer-tree
# probing are split so the drop/open event can return to Qt before expensive
# layer metadata is queried.  This is intentionally conservative; the tile
# pyramid/disk-cache experiment can still be enabled with env switches above.
# Keep Qt's event loop responsive while opening/moving/fit-page panning
# very large On-Map PDFs. Layer metadata is scanned from a separate read-only
# document in a QThread; fit-page panning does not enqueue a new tile on every
# scrollbar tick.
# Continuous zoom is not a second raster export path.  It is the viewer transform
# layer: every wheel tick updates a continuous logical scale at ~60 FPS, while
# the exact PDF tile is rasterized once the motion settles.  This removes the
# old page-layout jump between discrete zoom levels.
# Heavy layered preview can be rendered by QtPdf instead of PyMuPDF get_pixmap().
# QtPdf is included in the main build and selected through a guarded backend bridge.
# It is lazy-loaded and auto-falls back to PyMuPDF if unavailable or failing.
HEAVY_LAYER_NATIVE_RENDERER_ENABLED = qtpdf_backend_enabled()
HEAVY_LAYER_NATIVE_RENDERER_NAME = "QtPdf-Bridge"
QTPDF_MAX_FAILURES_PER_DOCUMENT = 2

# Native structural layer bridge. This does not replace the in-app renderer.
# Preferred distribution path: bundled pikepdf/libqpdf rewrites the temporary
# layered preview PDF in-process, so users do not install qpdf.exe. A standalone
# qpdf.exe bridge is kept only as an advanced fallback. QPDF is a native C++
# PDF structure transformer; it does not render pages. If unavailable, the app
# silently falls back to the normal path.
NATIVE_LAYER_QPDF_TIMEOUT_SECONDS = 45
NATIVE_LAYER_QPDF_EXE_NAME = "qpdf.exe"
ONMAP_MAX_CACHE_ITEMS = 1
# Export is quality-first and is independent from preview caps.
ONMAP_MAX_EXPORT_DPI = 400
ONMAP_MAX_EXPORT_PIXELS = 120_000_000
ONMAP_EXPORT_DEFAULT_DPI = 300
ONMAP_LAYER_RENDER_POLICY_SETTINGS_KEY = "onmap/layer_render_policy"
ONMAP_LAYER_RENDER_POLICY_MANUAL = "manual"
ONMAP_LAYER_RENDER_POLICY_DELAYED = "delayed"
ONMAP_DEFAULT_OFF_LAYERS = ["항공영상", "명칭", "도곽"]
ONMAP_PRESET_SETTINGS_KEY = "onmap/default_off_layers"
ONMAP_EXPORT_DPI_SETTINGS_KEY = "onmap/export_dpi"
ONMAP_EXPORT_FORMAT_SETTINGS_KEY = "onmap/export_format"
ONMAP_EXPORT_PNG_MODE_SETTINGS_KEY = "onmap/export_png_mode"
ONMAP_EXPORT_PNG_MODE_ALPHA = "alpha"
ONMAP_EXPORT_PNG_MODE_EDGE_WHITE = "edge_white"
ONMAP_EXPORT_PNG_THRESHOLD_SETTINGS_KEY = "onmap/export_png_threshold"
ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT = 12
ONMAP_EXPORT_PNG_THRESHOLD_MIN = 4
ONMAP_EXPORT_PNG_THRESHOLD_MAX = 36
ONMAP_PREVIEW_QUALITY_SETTINGS_KEY = "onmap/preview_quality"

# On-Map worker render queue.  This is the next-stage architecture for high-volume
# spatial PDFs: the UI thread does not render tiles synchronously.  A single
# QThread-owned worker opens its own snapshot PDF, caches DisplayList for the
# current OCG state, renders only the latest viewport request, and returns RGB
# bytes to the GUI thread.  Export remains independent and high-DPI.
ONMAP_WORKER_RENDER_MAX_INFLIGHT = 1
ONMAP_WORKER_DISPLAYLIST_CACHE = True
# For real On-Map 업무 모드, Python fallback rendering is intentionally disabled by default.
# If SunriseRenderHost.exe is missing, the UI shows a clear native-host-required message
# instead of silently falling back to slow Python rendering and appearing to hang.
# Process isolation is safer than QThread for MuPDF/PDFium-style native renderers.
# The GUI process owns UI and layer-state snapshot creation; the child process owns
# fitz.open(), DisplayList, and get_pixmap().

# Next-stage viewport cache / transport optimizations.  Preview rendering now
# keeps several recently-used viewport tiles in a byte-budget LRU cache, and the
# isolated render process can return large tile payloads through shared memory
# instead of pickling megabytes of RGB data through multiprocessing.Queue.
# Native Host tile transport abstraction. The default remains
# file_rgb for maximum compatibility.  mmap_file_rgb is opt-in/auto-safe.
# Native shared_memory is now available only when explicitly enabled; the Native
# Host keeps the mapping handle alive until Python sends release_transport.
# Coalesce native render submissions in the GUI controller before they
# enter SunriseRenderHost.exe.  The native host still has progressive cancel and
# latest-wins internally; this outer gate prevents pan/zoom/layer storms from
# flooding stdin and makes cancellation cheaper.

# Preview compositor / display layer.  This does not change the PDF renderer.
# Review baseline: keep OpenGL compositor opt-in because office-PC GPU/driver
# combinations are harder to validate than the software QWidget path.

def _windows_remote_session() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))  # SM_REMOTESESSION
    except Exception:
        return str(os.environ.get("SESSIONNAME", "")).upper().startswith("RDP-")


def onmap_opengl_compositor_enabled() -> bool:
    software = str(os.environ.get("QT_OPENGL", "") or "").strip().lower() in {"software", "angle_software"}
    software = software or str(os.environ.get("LIBGL_ALWAYS_SOFTWARE", "") or "").strip().lower() in {"1", "true", "yes"}
    decision = decide_compositor(
        mode=str(ONMAP_PREVIEW_COMPOSITOR_MODE),
        qopengl_available=bool(QOpenGLWidget is not None),
        windows_runtime=bool(sys.platform == "win32"),
        remote_session=bool(_windows_remote_session()),
        software_opengl=bool(software),
    )
    return bool(decision.enabled)

def configure_onmap_opengl_surface_format() -> None:
    """Configure a conservative OpenGL surface for preview composition.

    The renderer still runs in the isolated process.  OpenGL is only used to
    compose existing QPixmap/QImage tiles on the preview canvas.  The format is
    intentionally conservative to minimize driver-specific failures on office
    PCs; users can turn it on explicitly with SPE_ONMAP_COMPOSITOR=auto/on.
    """
    if not onmap_opengl_compositor_enabled():
        return
    try:
        fmt = QSurfaceFormat()
        fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
        fmt.setSwapInterval(1 if ONMAP_OPENGL_COMPOSITOR_VSYNC else 0)
        if ONMAP_OPENGL_COMPOSITOR_SAMPLES > 0:
            fmt.setSamples(int(ONMAP_OPENGL_COMPOSITOR_SAMPLES))
        QSurfaceFormat.setDefaultFormat(fmt)
    except Exception as exc:
        try:
            logging.warning("OpenGL preview surface format setup failed: %s", exc)
        except Exception:
            pass


def onmap_worker_render_enabled() -> bool:
    return bool(ONMAP_WORKER_RENDER_ENABLED)

__all__ = [name for name in globals() if not name.startswith('_')]
