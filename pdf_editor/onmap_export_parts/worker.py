from __future__ import annotations

from ._imports import *


class _OnMapImageExportWorker(QObject):
    """Render and save On-Map export images off the GUI thread.

    PyMuPDF page rendering, PNG edge-white transparency processing, JPEG
    flattening, and DPI metadata rewrite can take noticeable time for large
    On-Map pages.  Keeping those steps in this worker prevents the main Qt
    event loop from appearing frozen while an export is running.
    """

    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, tasks: list[dict], title: str = "onmap_export") -> None:
        super().__init__()
        self.tasks = [dict(x) for x in list(tasks or [])]
        self.title = str(title or "onmap_export")
        self._cancel_requested = False

    @Slot()
    def request_cancel(self) -> None:
        self._cancel_requested = True
        try:
            diag_event("onmap_export_worker_cancel_requested", title=self.title)
        except Exception:
            pass

    def _set_pixmap_dpi(self, pix, dpi: int, context: str) -> None:
        try:
            dpi_int = max(1, int(round(float(dpi))))
            setter = getattr(pix, "set_dpi", None)
            if callable(setter):
                setter(dpi_int, dpi_int)
                diag_event("onmap_export_worker_dpi_metadata_set", dpi=dpi_int, context=str(context))
        except Exception as exc:
            try:
                diag_event("onmap_export_worker_dpi_metadata_failed", dpi=int(dpi or 0), context=str(context), error=str(exc))
            except Exception:
                pass

    def _apply_layer_states(self, doc, layer_states: dict, *, doc_name: str, page_index: int) -> None:
        """Apply serialized OCG layer states inside the worker-owned fitz.Document.

        This avoids saving a GUI-thread snapshot PDF before export.  The worker
        opens the source PDF path in its own thread, applies the target layer
        visibility states to that worker document, and renders from there.
        """
        if not layer_states:
            return
        setter = getattr(doc, "set_layer_ui_config", None)
        if not callable(setter):
            diag_event("onmap_export_worker_layer_state_not_supported", doc=doc_name, page_index=int(page_index))
            return
        action_on = int(getattr(fitz, "PDF_OC_ON", 0))
        action_off = int(getattr(fitz, "PDF_OC_OFF", 2))
        applied = 0
        failed = 0
        for raw_number, raw_visible in dict(layer_states or {}).items():
            try:
                number = int(raw_number)
                visible = bool(raw_visible)
                setter(number, action_on if visible else action_off)
                applied += 1
            except Exception as exc:
                failed += 1
                try:
                    diag_event("onmap_export_worker_layer_state_item_failed", doc=doc_name, page_index=int(page_index), number=str(raw_number), error=str(exc))
                except Exception:
                    pass
        diag_event("onmap_export_worker_layer_state_applied", doc=doc_name, page_index=int(page_index), applied=int(applied), failed=int(failed))

    @Slot()
    def run(self) -> None:
        started = time.monotonic()
        saved = 0
        outputs: list[str] = []
        errors: list[dict] = []
        current_doc = None
        current_mapping = None
        current_source_key = ""
        total = len(self.tasks)
        try:
            diag_event("onmap_export_worker_begin", title=self.title, total=int(total))
            for index, task in enumerate(self.tasks):
                if self._cancel_requested:
                    diag_event("onmap_export_worker_cancelled", title=self.title, index=int(index), total=int(total))
                    break

                source_path = str(task.get("source_path") or "")
                out_path = Path(str(task.get("out_path") or ""))
                page_index = int(task.get("page_index", 0) or 0)
                zoom = float(task.get("zoom", 1.0) or 1.0)
                effective_dpi = int(task.get("effective_dpi", max(72, int(round(zoom * 72.0)))) or 72)
                image_format = str(task.get("image_format") or "png").lower()
                png_mode = str(task.get("png_mode") or ONMAP_EXPORT_PNG_MODE_ALPHA).lower()
                context = str(task.get("context") or "onmap_export_async")
                png_threshold = int(task.get("png_threshold", ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT) or ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT)
                doc_name = str(task.get("doc") or Path(source_path).name)
                layer_states = dict(task.get("layer_states") or {})
                apply_layer_states = bool(task.get("apply_layer_states", False))
                source_descriptor = {
                    "document_transport": str(task.get("document_transport", DOCUMENT_TRANSPORT_PATH) or DOCUMENT_TRANSPORT_PATH),
                    "document_shm_name": str(task.get("document_shm_name", "") or ""),
                    "document_shm_size": int(task.get("document_shm_size", 0) or 0),
                    "document_identity": str(task.get("document_identity", "") or ""),
                    "document_generation": int(task.get("document_generation", 0) or 0),
                }
                source_transport = str(source_descriptor["document_transport"])
                if source_transport == DOCUMENT_TRANSPORT_SHARED_MEMORY:
                    source_key = "|".join([
                        source_transport,
                        str(source_descriptor["document_identity"]),
                        str(source_descriptor["document_generation"]),
                        str(source_descriptor["document_shm_name"]),
                        str(source_descriptor["document_shm_size"]),
                    ])
                else:
                    source_key = f"path|{source_path}"

                try:
                    if source_transport == DOCUMENT_TRANSPORT_SHARED_MEMORY:
                        if not source_descriptor["document_shm_name"] or int(source_descriptor["document_shm_size"]) <= 0:
                            raise ValueError("secure export source descriptor is incomplete")
                    elif not source_path or not Path(source_path).exists():
                        raise FileNotFoundError(f"export source PDF not found: {source_path}")
                    if not str(out_path):
                        raise ValueError("empty output path")
                    out_path.parent.mkdir(parents=True, exist_ok=True)

                    self.progress.emit({"index": int(index), "total": int(total), "doc": doc_name, "page_index": int(page_index), "path": str(out_path), "phase": "render"})
                    diag_event(
                        "onmap_export_worker_render_begin",
                        title=self.title,
                        doc=doc_name,
                        page_index=int(page_index),
                        source=str(source_path),
                        document_transport=source_transport,
                        document_identity=str(source_descriptor.get("document_identity", "") or ""),
                        document_generation=int(source_descriptor.get("document_generation", 0) or 0),
                        path=str(out_path),
                        zoom=float(zoom),
                        dpi=int(effective_dpi),
                        image_format=image_format,
                        png_mode=png_mode,
                        png_threshold=int(png_threshold),
                    )
                    if current_doc is None or current_source_key != source_key:
                        try:
                            if current_doc is not None:
                                current_doc.close()
                        except Exception:
                            pass
                        try:
                            if current_mapping is not None:
                                current_mapping.close()
                        except Exception:
                            pass
                        current_doc, current_mapping = open_fitz_from_descriptor(source_descriptor, source_path)
                        current_source_key = source_key

                    if page_index < 0 or page_index >= int(getattr(current_doc, "page_count", 0) or 0):
                        raise IndexError(f"page index out of range: {page_index}")

                    if apply_layer_states and layer_states:
                        self._apply_layer_states(current_doc, layer_states, doc_name=doc_name, page_index=int(page_index))

                    page = current_doc.load_page(page_index)
                    pix = page.get_pixmap(matrix=fitz.Matrix(float(zoom), float(zoom)), alpha=(image_format == "png"))
                    try:
                        self._set_pixmap_dpi(pix, effective_dpi, context)
                        pix.save(str(out_path))
                    finally:
                        try:
                            del pix
                        except Exception:
                            pass

                    self.progress.emit({
                        "index": int(index), "total": int(total), "doc": doc_name,
                        "page_index": int(page_index), "path": str(out_path), "phase": "finalize",
                        "image_format": image_format, "png_mode": png_mode,
                    })
                    finalize_started = time.monotonic()
                    if image_format == "png":
                        # HOTFIX6: PNG A안(alpha)은 pix.save() 직후 이미 최종 파일이
                        # 생성된다.  불필요한 wrapper 호출까지 피해서 worker가
                        # finished 신호로 최대한 빨리 넘어가도록 한다.
                        if png_mode == ONMAP_EXPORT_PNG_MODE_ALPHA:
                            try:
                                diag_event(
                                    "onmap_export_worker_alpha_finalize_fast_done",
                                    title=self.title, doc=doc_name, page_index=int(page_index),
                                    path=str(out_path), effective_dpi=int(effective_dpi), context=context,
                                )
                            except Exception:
                                pass
                        else:
                            apply_png_export_transparency_mode(out_path, int(effective_dpi), png_mode, threshold=png_threshold, context=context)
                    else:
                        force_image_file_dpi_metadata(out_path, int(effective_dpi), context=context)
                    finalize_ms = int((time.monotonic() - finalize_started) * 1000)
                    self.progress.emit({
                        "index": int(index), "total": int(total), "doc": doc_name,
                        "page_index": int(page_index), "path": str(out_path), "phase": "complete",
                        "finalize_ms": int(finalize_ms), "image_format": image_format, "png_mode": png_mode,
                    })
                    outputs.append(str(out_path))
                    saved += 1
                    diag_event(
                        "onmap_export_worker_saved",
                        title=self.title,
                        doc=doc_name,
                        page_index=int(page_index),
                        path=str(out_path),
                        effective_dpi=int(effective_dpi),
                        image_format=image_format,
                        png_mode=png_mode,
                        png_threshold=int(png_threshold),
                    )
                except Exception as task_exc:
                    err = {
                        "index": int(index),
                        "doc": doc_name,
                        "page_index": int(page_index),
                        "path": str(out_path),
                        "error": str(task_exc),
                    }
                    errors.append(err)
                    try:
                        self.progress.emit({"index": int(index), "total": int(total), "doc": doc_name, "page_index": int(page_index), "path": str(out_path), "phase": "error", "error": str(task_exc)})
                        diag_event("onmap_export_worker_task_failed", title=self.title, **err)
                    except Exception:
                        pass
                    # If the currently opened source failed in a way that may leave
                    # PyMuPDF state uncertain, close it before the next task.
                    try:
                        if current_doc is not None:
                            current_doc.close()
                    except Exception:
                        pass
                    current_doc = None
                    try:
                        if current_mapping is not None:
                            current_mapping.close()
                    except Exception:
                        pass
                    current_mapping = None
                    current_source_key = ""
                finally:
                    # HOTFIX7: Do not run gc.collect() inside the export worker loop.
                    # On large On-Map exports the explicit full GC can hold the GIL
                    # after the output file has already been written, preventing the
                    # GUI thread from processing the queued completion signal.
                    pass

            elapsed_ms = int((time.monotonic() - started) * 1000)
            diag_event("onmap_export_worker_done", title=self.title, saved=int(saved), total=int(total), errors=len(errors), elapsed_ms=elapsed_ms)
            self.finished.emit({
                "saved": int(saved),
                "total": int(total),
                "outputs": outputs,
                "errors": errors,
                "elapsed_ms": elapsed_ms,
                "cancelled": bool(self._cancel_requested),
            })
            # HOTFIX7: Give the GUI thread a short GIL-releasing window to close
            # the progress dialog before any PyMuPDF document cleanup occurs.
            # Without this, Windows can show "응답 없음" at 100% while the output
            # file is already present but the worker is still cleaning resources.
            try:
                time.sleep(0.35)
            except Exception:
                pass
        except Exception as exc:
            try:
                diag_event("onmap_export_worker_failed", title=self.title, error=str(exc), traceback=traceback.format_exc(limit=8))
            except Exception:
                pass
            self.failed.emit({"error": str(exc), "traceback": traceback.format_exc(limit=8), "saved": int(saved), "outputs": outputs, "errors": errors})
        finally:
            try:
                if current_doc is not None:
                    current_doc.close()
            except Exception:
                pass
            try:
                if current_mapping is not None:
                    current_mapping.close()
            except Exception:
                pass
