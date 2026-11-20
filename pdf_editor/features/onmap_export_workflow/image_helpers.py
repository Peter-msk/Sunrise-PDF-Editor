from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...export import task_builder as export_task_builder
from ...secure_io import document_descriptor
from ...onmap_export import _OnMapImageExportOptionsDialog, _OnMapImageExportWorker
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

class OnMapExportImageHelpersMixin:
    """Split section for OnMapExportOpsMixin: image_helpers."""


    def _safe_onmap_export_zoom(self, page: fitz.Page, dpi: int) -> tuple[float, int, bool]:
        """Return a memory-safe zoom for rendered exports.

        Preview quality and export quality are intentionally separated.
        The preview may use a low pixel cap for speed, but export should render
        from the PDF page again at the requested DPI whenever memory permits.
        """
        requested_dpi = max(72, int(dpi))
        zoom = float(requested_dpi) / 72.0
        pixels = float(page.rect.width) * float(page.rect.height) * zoom * zoom
        if pixels <= ONMAP_MAX_EXPORT_PIXELS:
            return zoom, requested_dpi, False
        safe_zoom = max(0.1, math.sqrt(ONMAP_MAX_EXPORT_PIXELS / max(1.0, float(page.rect.width) * float(page.rect.height))))
        safe_dpi = max(72, int(round(safe_zoom * 72.0)))
        return safe_zoom, safe_dpi, True


    def _default_onmap_export_format(self) -> str:
        try:
            value = self.settings.value(ONMAP_EXPORT_FORMAT_SETTINGS_KEY, "png", str) if hasattr(self, "settings") else "png"
        except Exception:
            value = "png"
        value = str(value or "png").lower()
        return "jpg" if value in {"jpg", "jpeg"} else "png"

    def _default_onmap_export_png_mode(self) -> str:
        try:
            value = self.settings.value(ONMAP_EXPORT_PNG_MODE_SETTINGS_KEY, ONMAP_EXPORT_PNG_MODE_ALPHA, str) if hasattr(self, "settings") else ONMAP_EXPORT_PNG_MODE_ALPHA
        except Exception:
            value = ONMAP_EXPORT_PNG_MODE_ALPHA
        value = str(value or ONMAP_EXPORT_PNG_MODE_ALPHA).lower()
        if value not in {ONMAP_EXPORT_PNG_MODE_ALPHA, ONMAP_EXPORT_PNG_MODE_EDGE_WHITE}:
            value = ONMAP_EXPORT_PNG_MODE_ALPHA
        return value

    def _remember_onmap_export_options(self, dpi: int, image_format: str, png_mode: str, png_threshold: int = ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT) -> None:
        if not hasattr(self, "settings"):
            return
        try:
            values = {
                ONMAP_EXPORT_DPI_SETTINGS_KEY: int(dpi),
                ONMAP_EXPORT_FORMAT_SETTINGS_KEY: str(image_format or "png"),
                ONMAP_EXPORT_PNG_MODE_SETTINGS_KEY: str(png_mode or ONMAP_EXPORT_PNG_MODE_ALPHA),
                ONMAP_EXPORT_PNG_THRESHOLD_SETTINGS_KEY: int(max(ONMAP_EXPORT_PNG_THRESHOLD_MIN, min(int(png_threshold or ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT), ONMAP_EXPORT_PNG_THRESHOLD_MAX))),
            }
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(values)
            else:
                for key, value in values.items():
                    self.settings.setValue(key, value)
        except Exception:
            pass

    def _assert_onmap_export_source_current(self, work_doc: PdfWorkDocument) -> None:
        """Reject normal-path export when unsaved edits would be omitted.

        Normal On-Map export deliberately reopens ``work_doc.path`` inside the
        worker so large OCG documents are not serialized on the GUI thread.
        That fast path is correct only while the in-memory document matches the
        saved source. Secure Direct-Read uses a shared-memory snapshot and can
        preserve unsaved structural edits, so it is exempt from this guard.
        """
        if work_doc is None or getattr(work_doc, "doc", None) is None:
            raise RuntimeError("문서 객체가 없습니다.")
        if bool(getattr(work_doc, "dirty", False)) and not bool(getattr(work_doc, "is_secure_direct", False)):
            raise RuntimeError(
                "저장되지 않은 편집 내용이 있어 온맵 이미지 추출을 시작할 수 없습니다. "
                "변경 내용을 먼저 PDF로 저장한 뒤 다시 추출하세요."
            )


    def _normalize_export_output_path(self, out: str, image_format: str) -> str:
        path = str(out or "").strip()
        if not path:
            return path
        fmt = str(image_format or "png").lower()
        desired = ".jpg" if fmt in {"jpg", "jpeg"} else ".png"
        current = Path(path).suffix.lower()
        if current not in {".png", ".jpg", ".jpeg"}:
            path += desired
        elif fmt == "png" and current != ".png":
            path = str(Path(path).with_suffix(".png"))
        elif fmt in {"jpg", "jpeg"} and current not in {".jpg", ".jpeg"}:
            path = str(Path(path).with_suffix(".jpg"))
        return path


    def _prepare_onmap_export_task(
        self,
        work_doc: PdfWorkDocument,
        page_index: int,
        out_path: str | Path,
        dpi: int,
        image_format: str,
        png_mode: str,
        png_threshold: int = ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT,
        *,
        context: str,
        override_layer_states: dict[int, bool] | None = None,
    ) -> tuple[dict, bool]:
        """Prepare one off-GUI-thread On-Map export task.

        The live fitz.Document remains in the GUI thread.  The worker receives a
        snapshot/original PDF path and opens that path in its own thread.
        """
        self._assert_onmap_export_source_current(work_doc)
        page = work_doc.doc.load_page(int(page_index))
        zoom, effective_dpi, reduced = self._safe_onmap_export_zoom(page, int(dpi))
        # HOTFIX4: do not materialize a snapshot PDF on the GUI thread for export.
        # Large On-Map files can spend several seconds in doc.save()/qpdf rewrite,
        # which makes Windows mark the app as "응답 없음" before the background
        # export worker even starts.  Instead, pass the target layer states to the
        # worker and let it apply them to its own fitz.Document opened from the
        # original PDF path.
        source_path = str(work_doc.path)
        snapshot_key = "original_worker_layer_state"
        source_descriptor = {}
        if bool(getattr(work_doc, "is_secure_direct", False)):
            # Reuse the same secure memory snapshot contract as interactive
            # rendering.  This preserves structural edits and prevents the
            # export QThread from reopening the protected original path.
            source_path, snapshot_key = self._ensure_worker_preview_snapshot_pdf(work_doc)
            source_descriptor = document_descriptor(
                getattr(work_doc, "secure_snapshot_source", None)
                or getattr(work_doc, "secure_source", None)
            )
        layer_states = self._collect_onmap_export_layer_states(work_doc, override_layer_states)
        task_spec = export_task_builder.build_onmap_export_task_spec(
            source_path=source_path,
            snapshot_key=snapshot_key,
            doc_name=str(work_doc.file_name),
            page_index=int(page_index),
            out_path=out_path,
            zoom=float(zoom),
            effective_dpi=int(effective_dpi),
            image_format=image_format,
            png_mode=png_mode,
            context=context,
            png_threshold=int(png_threshold),
            layer_states=layer_states,
            apply_layer_states=True,
            document_transport=str(source_descriptor.get("document_transport", "path") or "path"),
            document_shm_name=str(source_descriptor.get("document_shm_name", "") or ""),
            document_shm_size=int(source_descriptor.get("document_shm_size", 0) or 0),
            document_identity=str(source_descriptor.get("document_identity", "") or ""),
            document_generation=int(source_descriptor.get("document_generation", 0) or 0),
        )
        return task_spec.to_worker_task(), bool(reduced)

