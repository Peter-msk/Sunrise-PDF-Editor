from __future__ import annotations

from ._imports import *
from ._constants import *

@dataclass
class PdfPageClipboard:
    """Program-local page clipboard for cross-document PDF page copy/paste.

    The copied pages are stored as an independent in-memory PDF byte stream so
    pasting remains deterministic even if the source document is later edited,
    switched, or closed.  This intentionally does not use the OS clipboard.
    """
    pdf_bytes: bytes = b""
    source_name: str = ""
    source_path: str = ""
    page_indices: list[int] = field(default_factory=list)
    page_count: int = 0
    copied_at: float = 0.0
    source_onmap_or_heavy: bool = False

    @property
    def size_bytes(self) -> int:
        return len(self.pdf_bytes or b"")

    def page_numbers_text(self) -> str:
        numbers = [str(i + 1) for i in self.page_indices]
        if len(numbers) > 10:
            return f"{len(numbers)}개 페이지"
        return ", ".join(numbers) + ("쪽" if numbers else "")


@dataclass
class PdfWorkDocument:
    path: Path
    doc: fitz.Document
    current_page: int = 0
    zoom: float = DEFAULT_ZOOM
    fit_width: bool = True
    fit_page: bool = False
    pages_per_view: int = 1
    # Derived adaptive N-up layout.  Documents still open in one-page fit-width
    # mode; manual zoom-out recalculates these values from the viewport.
    auto_grid_columns: int = 1
    auto_grid_rows: int = 1
    dirty: bool = False
    # PDF 바이트 + 표 모델 상태를 함께 저장하는 Undo/Redo 스택
    undo_stack: list[dict] = field(default_factory=list)
    redo_stack: list[dict] = field(default_factory=list)
    # Photoshop-style in-session history states.  Items after history_cursor are
    # hidden from the history panel until Redo or a new branch edit occurs.
    history_states: list[dict] = field(default_factory=list)
    history_cursor: int = -1
    # Source ownership / secure-storage compatibility.  Normal files keep the
    # unchanged path fast path.  Only fallback-opened protected files own a
    # read-only named mapping in the signed main process.
    source_mode: str = "path"
    raw_source_path: str = ""
    source_size_bytes: int = 0
    source_identity: str = ""
    secure_source: Any = field(default=None, repr=False, compare=False)
    secure_snapshot_source: Any = field(default=None, repr=False, compare=False)
    secure_open_diagnostic: dict[str, Any] = field(default_factory=dict, repr=False)
    secure_read_only: bool = False
    secure_autosave_suppressed: bool = False
    secure_document_generation: int = 0
    secure_last_snapshot_generation: int = 0
    secure_last_snapshot_elapsed_ms: int = 0
    secure_last_snapshot_bytes: int = 0
    # On-Map / OCG layer rendering support
    onmap_mode: bool = False
    # Any non-OnMap layered PDF that is large enough to behave like map/CAD data.
    # In this mode layer clicks are queued and [미리보기 갱신] is the render boundary.
    heavy_layer_mode: bool = False
    # Standard-PDF guard. Ordinary reports/manuals/scanned PDFs must
    # keep the classic immediate-render path even when they are large files.
    document_profile: str = PDF_PROFILE_STANDARD
    document_profile_reason: str = ""
    standard_pdf_guard: bool = True
    profile_metrics: dict[str, Any] = field(default_factory=dict)
    layer_count: int = 0
    # On-Map render-plan metadata. These fields are decisions only; the
    # exact final native render still uses ``zoom`` and the committed OCG state.
    onmap_render_plan: str = "standard"
    onmap_render_plan_reason: str = ""
    onmap_vector_ocg_heavy: bool = False
    onmap_zoom_cache_bucket: float = 0.0
    onmap_atlas_policy: str = "off"
    onmap_prefetch_policy: str = "off"
    onmap_interaction_last_scroll_x: int = 0
    onmap_interaction_last_scroll_y: int = 0
    onmap_interaction_last_scroll_at: float = 0.0
    layer_configs_cache: list[dict] = field(default_factory=list)
    layer_configs_cache_generation: int = -1
    layer_state_hash: str = ""
    render_generation: int = 0
    render_cache: dict[str, QImage] = field(default_factory=dict)
    render_cache_order: list[str] = field(default_factory=list)
    # Layer / OCG stability state.
    # Heavy OCG PDFs can crash or freeze when every checkbox change immediately
    # mutates the PDF layer tree and triggers a full page render.  All PDF layer
    # changes are therefore queued first and committed in one batch.
    pending_layer_states: dict[int, bool] = field(default_factory=dict)
    layer_apply_pending: bool = False
    layer_apply_in_progress: bool = False
    layer_last_apply_event: str = ""
    # PDF-XChange Viewer를 코드 복제 없이 UX 기준으로 참고한 온맵 안정화 상태.
    # 대용량 레이어 PDF는 레이어 체크 변경과 화면 렌더링을 분리해야 안정적이다.
    onmap_preview_dirty: bool = False
    # Reused for any manual-preview heavy layered PDF, not only NGII On-Map.
    layer_preview_dirty: bool = False
    layer_preview_reason: str = ""
    onmap_last_preview_error: str = ""
    onmap_layer_change_in_progress: bool = False
    onmap_last_layer_event: str = ""
    onmap_pending_layer_states: dict[int, bool] = field(default_factory=dict)
    # Optional alternate renderer state.  For large OCG PDFs, preview/export can
    # use QtPdf as a native renderer instead of PyMuPDF get_pixmap().
    qtpdf_preview_doc: Any = None
    qtpdf_preview_path: str = ""
    qtpdf_preview_key: str = ""
    qtpdf_render_fail_count: int = 0
    qtpdf_renderer_disabled: bool = False
    # Explicit [미리보기 갱신] renders should be sharper than passive safe renders.
    layer_preview_sharp_next_render: bool = False
    layer_preview_last_cap_pixels: int = 0
    layer_preview_last_effective_dpi: int = 0
    # Viewport/tile preview state.  The label represents the full logical page
    # size, but only the visible rectangle is rasterized at the current zoom.
    viewport_tile_key: str = ""
    viewport_tile_rect: tuple[int, int, int, int] | None = None
    viewport_tile_page_index: int = -1
    viewport_tile_zoom: float = 0.0
    viewport_render_enabled: bool = True
    smooth_zoom_placeholder_active: bool = False
    smooth_zoom_last_target: float = 0.0
    continuous_zoom_active: bool = False
    continuous_zoom_visual: float = 0.0
    continuous_zoom_render_after_idle: bool = False
    # Worker-queue viewport renderer state.  The worker owns a separate fitz.Document
    # opened from a layer-synchronized snapshot PDF, so the GUI thread never shares
    # a live fitz.Document/Page/DisplayList with the render path.
    worker_preview_path: str = ""
    worker_preview_key: str = ""
    worker_preview_source_path: str = ""
    # Native preview snapshot policy.  The original PDF path is safe for the first
    # unchanged layer state and avoids a GUI-thread save/rewrite on drag/drop open.
    # Once OCG state is committed, the renderer uses a synchronized snapshot again.
    native_snapshot_required: bool = False
    native_original_preview_key: str = ""
    # Auto layer preview state.  Layer clicks are still debounced, but with native
    # rendering available we can commit and refresh automatically after the user
    # stops toggling instead of requiring [미리보기 갱신].
    auto_layer_preview_pending: bool = False
    auto_layer_preview_in_progress: bool = False
    auto_layer_preview_generation: int = 0
    worker_render_request_id: str = ""
    worker_render_inflight: bool = False
    worker_render_generation: int = 0
    # Authoritative render-task lifecycle owner. Kept as Any here
    # so the document model stays free of orchestration-module import cycles.
    render_task_supervisor: Any = field(default=None, repr=False, compare=False)
    # Layer-preview pipeline state.
    # These caches keep [미리보기 갱신] responsive by reusing layer-state
    # snapshots and already-painted viewport tiles when the committed layer
    # hash is unchanged.  Keys include document identity and layer hash so stale
    # layer states are not reused across documents or transactions.
    layer_state_hash_cache: dict[str, str] = field(default_factory=dict)
    worker_snapshot_cache: dict[str, dict[str, Any]] = field(default_factory=dict)
    # P1/P2: incremental-save snapshot state written on a background thread.
    # Generation counters implement latest-wins: a layer commit bumps
    # snapshot_write_generation, and a finished background write whose
    # generation != current is discarded and re-run.  The live fitz.Document is
    # never shared with the writer thread; only serializable values are passed.
    snapshot_write_generation: int = 0
    snapshot_write_applied_generation: int = 0
    snapshot_write_in_progress: bool = False
    snapshot_write_incr_count: int = 0
    snapshot_base_path: str = ""
    snapshot_base_sig: str = ""
    snapshot_write_token: str = ""
    snapshot_supervisor_request_id: str = ""
    snapshot_write_pending_payload: dict[str, Any] = field(default_factory=dict, repr=False)
    pending_tile_render_args: dict[str, Any] = field(default_factory=dict, repr=False)
    snapshot_write_thread: Any = field(default=None, repr=False, compare=False)
    snapshot_write_worker: Any = field(default=None, repr=False, compare=False)
    # Opt-in On-Map layer-atlas state.
    # The atlas path is built once per source signature in the background and
    # used only by the MuPDF fallback renderer when SPE_ONMAP_LAYER_ATLAS=1.
    # If parsing or self-validation fails, status becomes unsupported and the
    # existing snapshot/tile pipeline remains the authoritative fallback.
    layer_atlas_path: str = ""
    layer_atlas_sig: str = ""
    layer_atlas_page_map: Any = field(default_factory=list, repr=False)
    layer_atlas_build_in_progress: bool = False
    layer_atlas_idle_attempts: int = 0
    layer_atlas_status: str = "unknown"  # unknown | building | ready | unsupported
    layer_atlas_reason: str = ""
    layer_atlas_token: str = ""
    layer_atlas_supervisor_request_id: str = ""
    layer_atlas_thread: Any = field(default=None, repr=False, compare=False)
    layer_atlas_worker: Any = field(default=None, repr=False, compare=False)
    layer_preview_pipeline_id: str = ""
    manual_preview_fast_pending: bool = False
    layer_preview_last_commit_elapsed_ms: int = 0
    # v4.6.3+ runtime health counters used by diagnostic logs/UI-safe status messages.
    native_host_restart_count: int = 0
    shared_memory_release_pending_count: int = 0
    shared_memory_release_warning_count: int = 0
    onmap_last_transport_mode: str = ""
    onmap_last_cache_result: str = ""
    onmap_prefetch_request_id: str = ""
    onmap_prefetch_inflight: bool = False
    onmap_prefetch_generation: int = 0
    onmap_last_interactive_tile_ts: float = 0.0
    onmap_last_view_center: tuple[int, int] = (0, 0)
    onmap_prefetch_delta: tuple[int, int] = (0, 0)
    onmap_last_prefetch_rect: tuple[int, int, int, int] | None = None
    page_size_cache: dict[int, tuple[float, float]] = field(default_factory=dict)

    @property
    def is_secure_direct(self) -> bool:
        return str(self.source_mode or "") == "secure_direct_read" and self.secure_source is not None

    @property
    def effective_size_bytes(self) -> int:
        if int(self.source_size_bytes or 0) > 0:
            return int(self.source_size_bytes)
        try:
            return int(self.path.stat().st_size)
        except Exception:
            return 0

    @property
    def file_name(self) -> str:
        return self.path.name

    @property
    def page_count(self) -> int:
        return int(self.doc.page_count)

    def display_title(self) -> str:
        return f"{self.file_name}{' *' if self.dirty else ''}"

__all__ = [name for name in globals() if not name.startswith('_')]
