from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...export import task_builder as export_task_builder
from ...document_profile import (
    pdf_profile_page_metrics_from_doc as _pdf_profile_page_metrics_from_doc,
    pdf_profile_reason as _pdf_profile_reason,
    initial_document_profile as _classify_initial_document_profile,
    classify_layer_scan_result as _classify_layer_scan_result,
    likely_onmap_filename as _likely_onmap_filename,
    normalize_profile_layer_name as _normalize_profile_layer_name,
    ONMAP_LAYER_HINTS as _ONMAP_LAYER_HINTS,
)
from ..onmap_workers import _LayerAtlasBuildWorker, _OnMapLayerScanWorker, _OnMapExportGuiBridge

class OnMapLayerPanelSummaryMixin:
    """Split section for OnMapLayerOpsMixin: panel_summary."""

    def refresh_layer_panel(self, force: bool = False) -> None:
        doc = self.active_doc()
        diag_event("layer_panel_refresh_start", doc=getattr(doc, "file_name", None), onmap=bool(getattr(doc, "onmap_mode", False)) if doc else False)
        if hasattr(self, "layer_panel"):
            self.layer_panel.update_for_doc(doc, force=bool(force))
            if hasattr(self, "left_layer_panel"):
                self.left_layer_panel.update_for_doc(doc, force=bool(force))
        diag_event("layer_panel_refresh_done", doc=getattr(doc, "file_name", None))

    def _schedule_layer_panel_refresh(self, delay_ms: int = 80) -> None:
        if bool(getattr(self, "_layer_panel_refresh_scheduled", False)):
            return
        self._layer_panel_refresh_scheduled = True

        def _run_refresh() -> None:
            self._layer_panel_refresh_scheduled = False
            try:
                self.refresh_layer_panel()
            except Exception as exc:
                logging.exception("scheduled layer panel refresh failed: %s", exc)
                diag_event("layer_panel_refresh_failed", error=str(exc))

        QTimer.singleShot(max(0, int(delay_ms)), _run_refresh)

    def _update_onmap_layer_panel_summary_only(self, work_doc: PdfWorkDocument | None = None) -> None:
        """Update only the layer-panel status text without rebuilding the tree."""
        work_doc = work_doc or self.active_doc()
        if work_doc is None or not hasattr(self, "layer_panel"):
            return
        try:
            configs = self._get_layer_configs(work_doc, force=False)
            pending = dict(getattr(work_doc, "onmap_pending_layer_states", {}) or {})
            if not getattr(work_doc, "onmap_mode", False):
                pending.update(getattr(work_doc, "pending_layer_states", {}) or {})
            if not configs:
                return
            on_count = 0
            for cfg in configs:
                number = int(cfg.get("number", -1))
                state = pending.get(number, int(cfg.get("on", 0)) == 1)
                if state:
                    on_count += 1
            dirty = bool(getattr(work_doc, "onmap_preview_dirty", False) or getattr(work_doc, "layer_preview_dirty", False))
            if getattr(work_doc, "onmap_mode", False):
                auto = "자동갱신" if bool(ONMAP_AUTO_LAYER_PREVIEW_ENABLED) else "수동 갱신"
                mode_text = f"온맵 {auto} 모드 / {onmap_fast_mode_status_text(work_doc)}"
            elif getattr(work_doc, "heavy_layer_mode", False):
                mode_text = "대용량 레이어 안전모드"
            else:
                mode_text = "레이어 일괄 반영 모드"
            if dirty and getattr(work_doc, "onmap_mode", False) and bool(ONMAP_AUTO_LAYER_PREVIEW_ENABLED):
                suffix = "자동 반영 대기"
            else:
                suffix = "미리보기 갱신 필요" if dirty else mode_text
            pending_text = f" / 대기 변경 {len(pending)}개" if pending else ""
            for panel in (self.layer_panel, getattr(self, "left_layer_panel", None)):
                if panel is not None:
                    panel.summary.setText(f"레이어 수: {len(configs)}개 / 표시 중: {on_count}개 / {suffix}{pending_text}")
        except Exception as exc:
            logging.exception("update layer summary failed: %s", exc)
            diag_event("layer_summary_update_failed", error=str(exc))
