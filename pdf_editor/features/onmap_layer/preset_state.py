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

class OnMapLayerPresetStateMixin:
    """Split section for OnMapLayerOpsMixin: preset_state."""

    def _current_hidden_layer_names(self, work_doc: PdfWorkDocument | None = None) -> list[str]:
        names: list[str] = []
        for cfg in self._get_layer_configs(work_doc):
            if int(cfg.get("on", 0) or 0) == 0:
                text = str(cfg.get("text") or "").strip()
                if text:
                    names.append(text)
        return names

    def _load_onmap_off_layers(self) -> list[str]:
        raw = self.settings.value(ONMAP_PRESET_SETTINGS_KEY, "", str) if hasattr(self, "settings") else ""
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, list):
                    return [str(x).strip() for x in data if str(x).strip()]
            except Exception:
                pass
            return [x.strip() for x in str(raw).split(",") if x.strip()]
        return list(ONMAP_DEFAULT_OFF_LAYERS)

    def _collect_onmap_export_layer_states(
        self,
        work_doc: PdfWorkDocument,
        override_states: dict[int, bool] | None = None,
    ) -> dict[int, bool]:
        """Return serializable target OCG states for worker-side On-Map export.

        The export worker opens its own read-only fitz.Document from the source
        PDF path and applies these states there.  This prevents GUI-thread
        snapshot saving / qpdf rewriting from making Windows show
        "응답 없음" while export is only preparing.
        """
        states: dict[int, bool] = {}
        configs = self._get_layer_configs(work_doc, force=False)
        pending: dict[int, bool] = {}
        try:
            pending.update({int(k): bool(v) for k, v in dict(getattr(work_doc, "pending_layer_states", {}) or {}).items()})
        except Exception:
            pass
        try:
            pending.update({int(k): bool(v) for k, v in dict(getattr(work_doc, "onmap_pending_layer_states", {}) or {}).items()})
        except Exception:
            pass
        try:
            if override_states:
                pending.update({int(k): bool(v) for k, v in dict(override_states or {}).items()})
        except Exception:
            pass

        for cfg in list(configs or []):
            try:
                number = int(cfg.get("number", -1))
                if number < 0:
                    continue
                visible_raw = pending.get(number, cfg.get("on", 1))
                states[int(number)] = bool(int(visible_raw)) if isinstance(visible_raw, (int, str)) else bool(visible_raw)
            except Exception:
                continue
        diag_event(
            "onmap_export_layer_states_collected",
            doc=getattr(work_doc, "file_name", None),
            states=len(states),
            pending=len(pending),
            override=len(dict(override_states or {})),
        )
        return states

    def _build_onmap_preset_override_states(self, work_doc: PdfWorkDocument, off_names: list[str]) -> dict[int, bool]:
        """Build desired layer states for batch preset export without mutating GUI PDF."""
        configs = self._get_layer_configs(work_doc, force=False)
        off_set = {self._normalize_layer_name(name) for name in off_names if str(name).strip()}
        override: dict[int, bool] = {}
        for cfg in list(configs or []):
            try:
                number = int(cfg.get("number", -1))
                if number < 0:
                    continue
                name = str(cfg.get("text") or "")
                if int(cfg.get("locked", 0) or 0) == 1:
                    # Match the interactive preset contract: locked OCG rows are
                    # not toggled by automatic OFF rules. Preserve their current
                    # visible state in the worker-side batch export override.
                    override[number] = int(cfg.get("on", 0) or 0) == 1
                else:
                    override[number] = self._normalize_layer_name(name) not in off_set
            except Exception:
                continue
        return override

    def _save_onmap_off_layers(self, names: list[str]) -> None:
        clean = []
        for name in names:
            value = str(name).strip()
            if value and value not in clean:
                clean.append(value)
        if hasattr(self, "settings"):
            self.settings.setValue(ONMAP_PRESET_SETTINGS_KEY, json.dumps(clean, ensure_ascii=False))


    def save_onmap_preset_dialog(self) -> None:
        doc = self.active_doc()
        current_hidden = self._current_hidden_layer_names(doc)
        default_names = current_hidden or self._load_onmap_off_layers()
        text, ok = QInputDialog.getText(
            self,
            "온맵 자동OFF 설정",
            "자동으로 끌 레이어 이름을 쉼표로 입력하세요.\n예: 항공영상, 명칭, 도곽",
            text=", ".join(default_names),
        )
        if not ok:
            return
        names = [x.strip() for x in str(text).split(",") if x.strip()]
        if not names:
            QMessageBox.warning(self, "온맵 자동OFF 설정", "하나 이상의 레이어 이름을 입력해야 합니다.")
            return
        self._save_onmap_off_layers(names)
        QMessageBox.information(self, "온맵 자동OFF 설정", "자동OFF 레이어 설정을 저장했습니다.\n\n" + ", ".join(names))

    def apply_onmap_preset_dialog(self) -> None:
        self.apply_onmap_default_preset()

    def apply_onmap_default_preset(self) -> None:
        work_doc = self.active_doc()
        if work_doc is None:
            return
        off_names = self._load_onmap_off_layers()
        work_doc.onmap_mode = True
        changed = 0
        configs = self._get_layer_configs(work_doc)
        off_set = {self._normalize_layer_name(name) for name in off_names if str(name).strip()}
        for cfg in configs:
            if int(cfg.get("locked", 0) or 0) == 1:
                continue
            number = cfg.get("number")
            if not isinstance(number, int):
                continue
            name = str(cfg.get("text") or "")
            visible = self._normalize_layer_name(name) not in off_set
            self._queue_onmap_layer_visibility(work_doc, number, visible)
            changed += 1
        if changed <= 0:
            QMessageBox.information(self, "온맵 자동OFF", "적용할 레이어가 없거나 이 PDF에는 레이어 정보가 없습니다.")
            return
        work_doc.onmap_mode = True
        self._schedule_layer_panel_refresh(120)
        self._mark_onmap_preview_dirty(work_doc, "온맵 자동OFF를 대기 변경으로 적용했습니다.")
        if self._onmap_auto_preview_enabled(work_doc):
            self._schedule_onmap_auto_layer_preview(work_doc)
            self.statusBar().showMessage("온맵 자동OFF 적용: " + ", ".join(off_names) + " / 자동 반영 대기")
        else:
            self.statusBar().showMessage("온맵 자동OFF 적용: " + ", ".join(off_names) + " / 미리보기 갱신 필요")

