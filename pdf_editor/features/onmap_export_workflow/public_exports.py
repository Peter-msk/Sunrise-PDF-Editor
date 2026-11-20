from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...export import task_builder as export_task_builder
from ...onmap_export import _OnMapImageExportOptionsDialog, _OnMapImageExportWorker
from ...export.path_builder import build_unique_export_path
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

class OnMapExportPublicExportsMixin:
    """Split section for OnMapExportOpsMixin: public_exports."""

    def export_onmap_current_view_image(self) -> None:
        work_doc = self.active_doc()
        if work_doc is None:
            return
        if not is_onmap_document(work_doc):
            QMessageBox.information(
                self,
                "온맵 이미지 추출",
                "현재 문서는 온맵으로 확인되지 않았습니다.\n도구 탭의 '현재 페이지 이미지 저장' 또는 '페이지 이미지 일괄 변환'을 사용하세요.",
            )
            return
        if not self._get_layer_configs(work_doc):
            QMessageBox.information(self, "온맵 이미지 추출", "현재 PDF에는 레이어 정보가 없습니다. 일반 이미지 저장 기능을 사용하세요.")
            return
        try:
            self._assert_onmap_export_source_current(work_doc)
        except RuntimeError as exc:
            QMessageBox.information(self, "온맵 이미지 추출", str(exc))
            return
        default_dpi = int(self.settings.value(ONMAP_EXPORT_DPI_SETTINGS_KEY, ONMAP_EXPORT_DEFAULT_DPI, int)) if hasattr(self, "settings") else ONMAP_EXPORT_DEFAULT_DPI
        option_dialog = _OnMapImageExportOptionsDialog(
            "온맵 이미지 추출 옵션",
            min(default_dpi, ONMAP_MAX_EXPORT_DPI),
            self._default_onmap_export_format(),
            self._default_onmap_export_png_mode(),
            int(self.settings.value(ONMAP_EXPORT_PNG_THRESHOLD_SETTINGS_KEY, ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT, int)) if hasattr(self, "settings") else ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT,
            self,
        )
        if option_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        dpi = int(option_dialog.dpi())
        image_format = option_dialog.image_format()
        png_mode = option_dialog.png_mode()
        png_threshold = option_dialog.png_threshold()
        self._remember_onmap_export_options(dpi, image_format, png_mode, png_threshold)
        suffix_filter = "PNG 이미지 (*.png)" if image_format == "png" else "JPEG 이미지 (*.jpg *.jpeg)"
        default_suffix = "png" if image_format == "png" else "jpg"
        last_dir = str(self.settings.value("onmap/export_last_dir", "", str) or "") if hasattr(self, "settings") else ""
        default_name = f"{work_doc.path.stem}_onmap_layers.{default_suffix}"
        default_path = str(Path(last_dir) / default_name) if last_dir else default_name
        out, _ = QFileDialog.getSaveFileName(self, "현재 레이어 상태 이미지 저장", default_path, suffix_filter)
        out = self._normalize_export_output_path(out, image_format)
        if not out:
            return
        try:
            values = {"onmap/export_last_dir": str(Path(out).parent)}
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(values)
            else:
                self.settings.setValue("onmap/export_last_dir", str(Path(out).parent))
        except Exception:
            pass
        try:
            prepare_started = time.monotonic()
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage("온맵 이미지 추출 준비 중...")
            QApplication.processEvents()
            # HOTFIX4: keep pending layer changes serializable and let the worker
            # apply them to a worker-owned PDF document.  Do not synchronously
            # commit/persist layers here; that path can block the GUI on large
            # On-Map PDFs before the export worker starts.
            task, reduced = self._prepare_onmap_export_task(
                work_doc,
                int(work_doc.current_page),
                out,
                int(dpi),
                image_format,
                png_mode,
                png_threshold,
                context="onmap_export_current_async",
            )
            diag_event(
                "onmap_export_current_async_prepared",
                doc=work_doc.file_name,
                page_index=int(work_doc.current_page),
                path=str(out),
                image_format=str(image_format),
                png_mode=str(png_mode),
                png_threshold=int(png_threshold),
                reduced=bool(reduced),
                elapsed_ms=int((time.monotonic() - prepare_started) * 1000),
            )
            self._start_onmap_export_worker(
                [task],
                title="onmap_export_current_async",
                progress_title="온맵 이미지 추출",
                success_title="온맵 이미지 추출 완료",
                success_message=str(out),
                reduced_pages=1 if reduced else 0,
                refresh_layer_panel=False,
            )
        except Exception as exc:
            logging.exception("onmap async export prepare failed: %s", exc)
            QMessageBox.critical(self, "온맵 이미지 추출 실패", str(exc))

    def batch_apply_onmap_preset_export(self) -> None:
        """Apply the saved On-Map layer preset and export all opened layered PDFs.

        The heavy renderer/encoder is separated into ``onmap_export.py``
        and hardens batch preparation.  The batch path now avoids overwriting
        existing files, continues when a single document/page fails, reports
        skipped items, and keeps cancellation deterministic.
        """
        if not self.work_docs:
            return
        if hasattr(self, "_onmap_export_jobs") and isinstance(getattr(self, "_onmap_export_jobs", None), list) and self._onmap_export_jobs:
            QMessageBox.information(self, "여러 온맵 일괄 추출", "이미 실행 중인 이미지 추출 작업이 있습니다. 완료 후 다시 시도하세요.")
            diag_event("onmap_batch_export_rejected", reason="job_already_running", running=len(self._onmap_export_jobs))
            return

        off_names = self._load_onmap_off_layers()
        last_dir = str(self.settings.value("onmap/export_last_dir", "", str) or "") if hasattr(self, "settings") else ""
        folder = QFileDialog.getExistingDirectory(self, "여러 온맵 이미지 저장 폴더 선택", last_dir)
        if not folder:
            return
        try:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"onmap/export_last_dir": str(folder)})
            else:
                self.settings.setValue("onmap/export_last_dir", str(folder))
        except Exception:
            pass
        default_dpi = int(self.settings.value(ONMAP_EXPORT_DPI_SETTINGS_KEY, ONMAP_EXPORT_DEFAULT_DPI, int)) if hasattr(self, "settings") else ONMAP_EXPORT_DEFAULT_DPI
        option_dialog = _OnMapImageExportOptionsDialog(
            "여러 온맵 일괄 추출 옵션",
            min(default_dpi, ONMAP_MAX_EXPORT_DPI),
            self._default_onmap_export_format(),
            self._default_onmap_export_png_mode(),
            int(self.settings.value(ONMAP_EXPORT_PNG_THRESHOLD_SETTINGS_KEY, ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT, int)) if hasattr(self, "settings") else ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT,
            self,
        )
        if option_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        dpi = int(option_dialog.dpi())
        image_format = option_dialog.image_format()
        png_mode = option_dialog.png_mode()
        png_threshold = option_dialog.png_threshold()
        self._remember_onmap_export_options(dpi, image_format, png_mode, png_threshold)

        out_dir = Path(folder)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            test_file = out_dir / ".sunrise_pdf_editor_write_test.tmp"
            test_file.write_text("ok", encoding="utf-8")
            test_file.unlink(missing_ok=True)
        except Exception as exc:
            QMessageBox.critical(self, "여러 온맵 일괄 추출 실패", f"저장 폴더에 쓸 수 없습니다.\n\n{out_dir}\n\n{exc}")
            diag_event("onmap_batch_export_output_dir_failed", path=str(out_dir), error=str(exc))
            return

        candidates = [doc for doc in self.work_docs if is_onmap_document(doc) and self._get_layer_configs(doc)]
        if not candidates:
            QMessageBox.information(self, "여러 온맵 일괄 추출", "열려 있는 문서 중 온맵으로 확인된 레이어 PDF가 없습니다.")
            return

        total_pages = sum(max(0, int(getattr(doc, "page_count", 0) or 0)) for doc in candidates)
        prepare_max = max(1, len(candidates) + total_pages)
        prepare_progress = QProgressDialog("온맵 레이어 상태와 추출 작업을 준비하는 중...", "취소", 0, prepare_max, self)
        prepare_progress.setWindowTitle(APP_NAME)
        prepare_progress.setMinimumDuration(300)
        prepare_progress.setAutoClose(False)
        prepare_progress.setAutoReset(False)

        tasks: list[dict] = []
        reduced_pages = 0
        prepare_errors: list[str] = []
        reserved_paths: set[str] = set()
        prepared_units = 0
        ext = "png" if image_format == "png" else "jpg"
        off_set = {self._normalize_layer_name(name) for name in off_names if str(name).strip()}

        try:
            prepare_started = time.monotonic()
            diag_event(
                "onmap_batch_export_prepare_begin",
                docs=len(candidates),
                pages=int(total_pages),
                dpi=int(dpi),
                image_format=str(image_format),
                png_mode=str(png_mode),
                png_threshold=int(png_threshold),
                output_dir=str(out_dir),
            )
            for doc_index, work_doc in enumerate(candidates):
                if prepare_progress.wasCanceled():
                    diag_event("onmap_batch_export_prepare_cancelled", tasks=len(tasks), errors=len(prepare_errors))
                    prepare_progress.close()
                    return
                prepared_units += 1
                prepare_progress.setValue(min(prepared_units, prepare_max))
                prepare_progress.setLabelText(f"레이어 상태 준비 중... ({doc_index + 1}/{len(candidates)})\n{getattr(work_doc, 'file_name', '')}")
                QApplication.processEvents()

                try:
                    if work_doc is None or getattr(work_doc, "doc", None) is None:
                        raise RuntimeError("문서 객체가 없습니다.")
                    self._assert_onmap_export_source_current(work_doc)
                    page_count = int(getattr(work_doc, "page_count", 0) or 0)
                    if page_count <= 0:
                        raise RuntimeError("페이지가 없습니다.")
                    work_doc.onmap_mode = True
                    # HOTFIX4: build target preset layer states without mutating
                    # or saving the GUI-owned PDF.  The export worker applies
                    # these states inside its own fitz.Document before rendering.
                    override_states = self._build_onmap_preset_override_states(work_doc, off_names)
                    if not override_states:
                        raise RuntimeError("온맵 레이어 상태를 구성하지 못했습니다.")

                    for page_index in range(page_count):
                        if prepare_progress.wasCanceled():
                            diag_event("onmap_batch_export_prepare_cancelled", tasks=len(tasks), errors=len(prepare_errors))
                            prepare_progress.close()
                            return
                        prepared_units += 1
                        prepare_progress.setValue(min(prepared_units, prepare_max))
                        prepare_progress.setLabelText(f"추출 작업 구성 중...\n{work_doc.file_name} / {page_index + 1}쪽")
                        QApplication.processEvents()

                        suffix = f"_page_{page_index + 1:03d}" if page_count > 1 else ""
                        out_path = build_unique_export_path(out_dir, f"{work_doc.path.stem}_onmap", suffix, ext, reserved_paths)
                        try:
                            task, reduced = self._prepare_onmap_export_task(
                                work_doc,
                                int(page_index),
                                out_path,
                                int(dpi),
                                image_format,
                                png_mode,
                                png_threshold,
                                context="onmap_export_batch_async",
                                override_layer_states=override_states,
                            )
                            tasks.append(task)
                            if reduced:
                                reduced_pages += 1
                        except Exception as page_exc:
                            msg = f"{work_doc.file_name} {page_index + 1}쪽 준비 실패: {page_exc}"
                            prepare_errors.append(msg)
                            diag_event("onmap_batch_export_page_prepare_failed", doc=work_doc.file_name, page_index=int(page_index), error=str(page_exc))
                            continue
                except Exception as doc_exc:
                    msg = f"{getattr(work_doc, 'file_name', 'unknown')}: {doc_exc}"
                    prepare_errors.append(msg)
                    diag_event("onmap_batch_export_doc_prepare_failed", doc=getattr(work_doc, "file_name", None), error=str(doc_exc))
                    continue

            prepare_progress.setValue(prepare_max)
            prepare_progress.close()
            diag_event(
                "onmap_batch_export_async_prepared",
                tasks=len(tasks),
                docs=len(candidates),
                reduced_pages=int(reduced_pages),
                prepare_errors=len(prepare_errors),
                image_format=str(image_format),
                png_mode=str(png_mode),
                elapsed_ms=int((time.monotonic() - prepare_started) * 1000),
            )
            if not tasks:
                detail = ""
                if prepare_errors:
                    detail = "\n\n" + "\n".join(f"- {x}" for x in prepare_errors[:8])
                QMessageBox.warning(self, "여러 온맵 일괄 추출", "저장할 페이지를 준비하지 못했습니다." + detail)
                return

            self._start_onmap_export_worker(
                tasks,
                title="onmap_export_batch_async",
                progress_title="여러 온맵 일괄 추출",
                success_title="여러 온맵 일괄 추출 완료",
                success_message=f"{{saved}}개 이미지를 저장했습니다.\n\n{out_dir}",
                reduced_pages=int(reduced_pages),
                refresh_layer_panel=True,
                prepare_errors=prepare_errors,
            )
        except Exception as exc:
            try:
                prepare_progress.close()
            except Exception:
                pass
            logging.exception("onmap batch async export prepare failed: %s", exc)
            QMessageBox.critical(self, "여러 온맵 일괄 추출 실패", str(exc))

