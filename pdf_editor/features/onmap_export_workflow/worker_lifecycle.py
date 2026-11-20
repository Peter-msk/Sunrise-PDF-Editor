from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...export import task_builder as export_task_builder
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

class OnMapExportWorkerLifecycleMixin:
    """Split section for OnMapExportOpsMixin: worker_lifecycle."""

    def _start_onmap_export_worker(
        self,
        tasks: list[dict],
        *,
        title: str,
        progress_title: str,
        success_title: str,
        success_message: str,
        reduced_pages: int = 0,
        refresh_layer_panel: bool = False,
        prepare_errors: list[str] | None = None,
    ) -> None:
        """Start an asynchronous On-Map export worker and keep the UI responsive."""
        tasks = [dict(x) for x in list(tasks or [])]
        if not tasks:
            return
        prepare_errors = [str(x) for x in list(prepare_errors or []) if str(x).strip()]
        if hasattr(self, "_onmap_export_jobs") and isinstance(getattr(self, "_onmap_export_jobs", None), list) and self._onmap_export_jobs:
            QMessageBox.information(self, "온맵 이미지 추출", "이미 실행 중인 이미지 추출 작업이 있습니다. 완료 후 다시 시도하세요.")
            diag_event("onmap_export_async_rejected", title=str(title), reason="job_already_running", running=len(self._onmap_export_jobs))
            return
        diag_event("onmap_export_async_start", title=str(title), total=len(tasks), reduced_pages=int(reduced_pages), prepare_errors=len(prepare_errors))
        thread = QThread(self)
        worker = _OnMapImageExportWorker(tasks, title=str(title))
        worker.moveToThread(thread)
        progress = QProgressDialog("온맵 이미지를 백그라운드에서 추출하는 중...", "취소", 0, len(tasks), self)
        progress.setWindowTitle(progress_title)
        progress.setMinimumDuration(0)
        progress.setValue(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        if not hasattr(self, "_onmap_export_jobs") or not isinstance(getattr(self, "_onmap_export_jobs", None), list):
            self._onmap_export_jobs = []
        expected_paths = [str(t.get("out_path", "") or "") for t in tasks]
        job = {"thread": thread, "worker": worker, "progress": progress, "bridge": None, "watchdog": None}
        self._onmap_export_jobs.append(job)
        finish_state = {"done": False, "ui_closed": False}
        completed_outputs: set[str] = set()
        observed_errors: list[str] = []
        output_size_state: dict[str, tuple[int, int]] = {}

        def _cleanup() -> None:
            """Release export job references without blocking the GUI."""
            try:
                timer = job.get("watchdog")
                if timer is not None:
                    timer.stop()
                    timer.deleteLater()
            except Exception:
                pass
            try:
                if job in self._onmap_export_jobs:
                    self._onmap_export_jobs.remove(job)
            except Exception:
                pass
            try:
                thread.quit()
            except Exception:
                pass
            # Never block the GUI slot while PyMuPDF/Pillow resources are being
            # released.  A synchronous thread.wait() here can keep the progress
            # dialog at 100% and make Windows report "응답 없음".
            try:
                worker.deleteLater()
            except Exception:
                pass
            try:
                bridge = job.get("bridge")
                if bridge is not None:
                    bridge.deleteLater()
            except Exception:
                pass
            try:
                thread.finished.connect(thread.deleteLater)
            except Exception:
                pass

        def _close_progress_dialog() -> None:
            if finish_state.get("ui_closed"):
                return
            finish_state["ui_closed"] = True
            try:
                progress.setCancelButton(None)
            except Exception:
                pass
            try:
                progress.setValue(progress.maximum())
            except Exception:
                pass
            try:
                progress.reset()
            except Exception:
                pass
            try:
                progress.hide()
            except Exception:
                pass
            try:
                progress.close()
            except Exception:
                pass
            try:
                progress.deleteLater()
            except Exception:
                pass

        def _show_export_result(saved: int, elapsed_ms: int, cancelled: bool, worker_errors: list, *, forced_reason: str = "") -> None:
            error_count = len(worker_errors) + len(prepare_errors)
            if refresh_layer_panel:
                try:
                    self.refresh_layer_panel()
                except Exception:
                    pass
            if hasattr(self, "statusBar"):
                msg = f"온맵 이미지 추출 완료: {saved}개 / {elapsed_ms}ms"
                if forced_reason:
                    msg += " (UI 완료 보정)"
                self.statusBar().showMessage(msg)
            note = ""
            if int(reduced_pages) > 0:
                note += f"\n\n{int(reduced_pages)}개 페이지는 메모리 보호를 위해 DPI가 자동 조정되었습니다."
            if forced_reason:
                note += "\n\n파일 생성은 확인되었고, 진행창 종료 신호가 지연되어 UI 완료 처리를 보정했습니다."
            if error_count > 0:
                sample_errors = []
                sample_errors.extend(prepare_errors[:5])
                for err in worker_errors[: max(0, 5 - len(sample_errors))]:
                    try:
                        sample_errors.append(f"{err.get('doc', '')} {int(err.get('page_index', 0)) + 1}쪽: {err.get('error', '')}")
                    except Exception:
                        sample_errors.append(str(err))
                note += f"\n\n오류/건너뜀: {error_count}건"
                if sample_errors:
                    note += "\n- " + "\n- ".join(sample_errors)
            safe_success_message = (
                str(success_message)
                .replace("{saved}", str(int(saved)))
                .replace("{elapsed_ms}", str(int(elapsed_ms)))
            )
            if cancelled:
                QMessageBox.information(self, success_title, f"사용자 취소 전까지 {saved}개 이미지를 저장했습니다.{note}")
            elif saved <= 0 and error_count > 0:
                QMessageBox.warning(self, success_title, f"저장된 이미지가 없습니다.{note}")
            elif error_count > 0:
                QMessageBox.warning(self, success_title, safe_success_message + note)
            else:
                QMessageBox.information(self, success_title, safe_success_message + note)
            diag_event(
                "onmap_export_async_finished",
                title=str(title), saved=int(saved), elapsed_ms=int(elapsed_ms),
                cancelled=bool(cancelled), reduced_pages=int(reduced_pages),
                errors=int(error_count), forced_reason=str(forced_reason or ""),
            )

        def _existing_output_paths(require_stable: bool = False) -> list[str]:
            existing: list[str] = []
            for pth in expected_paths:
                if not pth:
                    continue
                try:
                    path_obj = Path(pth)
                    if not path_obj.exists():
                        continue
                    size = int(path_obj.stat().st_size)
                    last_size, stable_ticks = output_size_state.get(pth, (-1, 0))
                    if size > 0 and size == last_size:
                        stable_ticks += 1
                    else:
                        stable_ticks = 0
                    output_size_state[pth] = (size, stable_ticks)
                    if not require_stable or stable_ticks >= 1:
                        existing.append(pth)
                except Exception:
                    continue
            return existing

        def _force_finish_from_progress(reason: str, *, require_stable: bool = False) -> None:
            """Close UI when output files are present but worker finished is delayed."""
            if finish_state.get("done"):
                return
            existing = _existing_output_paths(require_stable=require_stable)
            if len(existing) < len(expected_paths):
                return
            for p in existing:
                completed_outputs.add(p)
            finish_state["done"] = True
            try:
                diag_event(
                    "onmap_export_async_force_finished_from_progress",
                    title=str(title), reason=str(reason), saved=len(existing), total=len(tasks), stable=bool(require_stable),
                )
            except Exception:
                pass
            _close_progress_dialog()
            try:
                _show_export_result(len(existing), 0, False, [], forced_reason=str(reason))
            finally:
                _cleanup()

        def _on_progress(payload: object) -> None:
            if finish_state.get("ui_closed"):
                return
            try:
                data = dict(payload or {})
                idx = int(data.get("index", 0) or 0)
                total = int(data.get("total", len(tasks)) or len(tasks))
                phase = str(data.get("phase", "render"))
                page_index = int(data.get("page_index", 0) or 0) + 1
                doc = str(data.get("doc", ""))
                max_value = max(1, total * 3)
                base_value = min(max(0, idx), max(0, total - 1)) * 3
                if phase == "render":
                    label = "렌더링"
                    value = base_value
                elif phase == "finalize":
                    label = "저장 마무리"
                    value = base_value + 1
                elif phase == "complete":
                    label = "저장 완료 처리"
                    value = base_value + 3
                elif phase == "error":
                    label = "오류 기록"
                    value = base_value + 3
                else:
                    label = str(phase or "처리")
                    value = base_value + 1
                progress.setMaximum(max_value)
                progress.setValue(min(max(0, value), max_value))
                progress.setLabelText(f"{label} 중... ({idx + 1}/{total})\n{doc} / {page_index}쪽")
                path_value = str(data.get("path", "") or "")
                image_format = str(data.get("image_format", "") or "").lower()
                png_mode = str(data.get("png_mode", "") or "").lower()
                if phase == "complete" and path_value:
                    completed_outputs.add(path_value)
                    QTimer.singleShot(250, lambda: _force_finish_from_progress("complete_signal_file_exists"))
                elif phase == "finalize" and path_value and image_format == "png" and png_mode == ONMAP_EXPORT_PNG_MODE_ALPHA:
                    try:
                        if Path(path_value).exists():
                            completed_outputs.add(path_value)
                            QTimer.singleShot(2000, lambda: _force_finish_from_progress("alpha_finalize_file_exists"))
                    except Exception:
                        pass
                elif phase == "error":
                    observed_errors.append(str(data.get("error", "")))
                if hasattr(self, "statusBar"):
                    self.statusBar().showMessage(f"온맵 이미지 추출 {label} 중... {idx + 1}/{total}")
            except Exception:
                pass

        def _on_finished(payload: object) -> None:
            if finish_state.get("done"):
                return
            finish_state["done"] = True
            try:
                data = dict(payload or {})
                saved = int(data.get("saved", 0) or 0)
                elapsed_ms = int(data.get("elapsed_ms", 0) or 0)
                cancelled = bool(data.get("cancelled", False))
                worker_errors = list(data.get("errors", []) or [])
                _close_progress_dialog()
                _show_export_result(saved, elapsed_ms, cancelled, worker_errors)
            finally:
                _cleanup()

        def _on_failed(payload: object) -> None:
            if finish_state.get("done"):
                return
            finish_state["done"] = True
            try:
                data = dict(payload or {})
                _close_progress_dialog()
                error = str(data.get("error", "알 수 없는 오류"))
                if hasattr(self, "statusBar"):
                    self.statusBar().showMessage("온맵 이미지 추출 실패")
                QMessageBox.critical(self, "온맵 이미지 추출 실패", error)
                diag_event("onmap_export_async_failed", title=str(title), error=error)
            finally:
                _cleanup()

        thread.started.connect(worker.run)
        # HOTFIX8: route worker signals through a QObject that lives in the GUI
        # thread.  Directly connecting worker signals to nested Python callables
        # can leave QProgressDialog updates with unsafe thread affinity on some
        # Windows/PySide6 builds.
        bridge = _OnMapExportGuiBridge(_on_progress, _on_finished, _on_failed, self)
        job["bridge"] = bridge
        try:
            _queued_conn = Qt.ConnectionType.QueuedConnection
        except Exception:
            _queued_conn = Qt.QueuedConnection
        try:
            worker.progress.connect(bridge.handle_progress, _queued_conn)
            worker.finished.connect(bridge.handle_finished, _queued_conn)
            worker.failed.connect(bridge.handle_failed, _queued_conn)
            worker.finished.connect(thread.quit, _queued_conn)
            worker.failed.connect(thread.quit, _queued_conn)
            progress.canceled.connect(worker.request_cancel, _queued_conn)
        except TypeError:
            worker.progress.connect(bridge.handle_progress)
            worker.finished.connect(bridge.handle_finished)
            worker.failed.connect(bridge.handle_failed)
            worker.finished.connect(thread.quit)
            worker.failed.connect(thread.quit)
            progress.canceled.connect(worker.request_cancel)

        def _poll_output_completion() -> None:
            if finish_state.get("done"):
                return
            try:
                existing = _existing_output_paths(require_stable=True)
                if expected_paths and len(existing) >= len(expected_paths):
                    for p in existing:
                        completed_outputs.add(p)
                    _force_finish_from_progress("watchdog_all_output_files_stable", require_stable=True)
                    return
            except Exception as exc:
                try:
                    diag_event("onmap_export_watchdog_poll_failed", title=str(title), error=str(exc))
                except Exception:
                    pass

        watchdog = QTimer(self)
        watchdog.setInterval(500)
        watchdog.timeout.connect(_poll_output_completion)
        job["watchdog"] = watchdog

        thread.start()
        watchdog.start()
        if hasattr(self, "statusBar"):
            self.statusBar().showMessage("온맵 이미지 추출을 백그라운드에서 시작했습니다...")

