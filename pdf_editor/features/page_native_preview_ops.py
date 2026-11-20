from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *
from ..tile_cache import TileCacheEntry
from ..worker_transport import release_worker_payload, worker_result_samples
from ..viewport import geometry as viewport_geometry
from ..viewport import snapshot_manager as viewport_snapshot_manager
from ..viewport import tile_result as viewport_tile_result
from ..viewport import tile_pipeline as viewport_tile_pipeline

class PageNativePreviewOpsMixin:
    def _qtpdf_preview_cache_dir(self) -> Path:
        root = app_data_dir() / "render_cache" / "qtpdf"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _qtpdf_close_preview_document(self, work_doc: PdfWorkDocument | None = None, remove_file: bool = False) -> None:
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return
        try:
            qdoc = getattr(work_doc, "qtpdf_preview_doc", None)
            if qdoc is not None:
                try:
                    qdoc.close()
                except Exception:
                    pass
                try:
                    qdoc.deleteLater()
                except Exception:
                    pass
            work_doc.qtpdf_preview_doc = None
        except Exception:
            pass
        if remove_file:
            try:
                path = Path(str(getattr(work_doc, "qtpdf_preview_path", "") or ""))
                if path.exists() and path.is_file():
                    path.unlink(missing_ok=True)
            except Exception:
                pass
            try:
                work_doc.qtpdf_preview_path = ""
                work_doc.qtpdf_preview_key = ""
            except Exception:
                pass

    def _qtpdf_renderer_allowed(self, work_doc: PdfWorkDocument | None = None) -> bool:
        """Decide whether the QtPdf bridge can be used for this render.

        QtPdf is included in the main EXE build, but the runtime rule is guarded:
        1) never load it during app startup;
        2) never use it for the updater;
        3) use it only for On-Map / heavy layered PDFs in auto mode;
        4) force-disable per document after repeated failures;
        5) fall back to PyMuPDF without stopping the app.
        """
        if work_doc is None:
            return False
        if bool(getattr(work_doc, "is_secure_direct", False)):
            # QtPdf can only load from a file path in this bridge and therefore
            # requires a derivative PDF under AppData. Secure documents stay on
            # the shared-memory PDFium/MuPDF pipeline instead.
            return False
        mode = qtpdf_backend_mode() if "qtpdf_backend_mode" in globals() else "auto"
        if mode in {"off", "disabled", "pymupdf"}:
            return False
        if not bool(HEAVY_LAYER_NATIVE_RENDERER_ENABLED):
            return False
        if bool(getattr(work_doc, "qtpdf_renderer_disabled", False)):
            return False
        # Auto mode is conservative: only large OCG documents use QtPdf.
        if mode == "auto" and not is_onmap_or_heavy_confirmed(work_doc):
            return False
        try:
            qdoc_cls = get_qtpdf_document_class() if "get_qtpdf_document_class" in globals() else None
        except Exception as exc:
            diag_event("qtpdf_lazy_import_failed", doc=getattr(work_doc, "file_name", None), mode=mode, error=str(exc))
            return False
        if qdoc_cls is None:
            diag_event("qtpdf_unavailable_fallback", doc=getattr(work_doc, "file_name", None), mode=mode)
            return False
        return True

    def _ensure_qtpdf_preview_document(self, work_doc: PdfWorkDocument) -> Any:
        """Return a QPdfDocument for the current committed layer state.

        PyMuPDF is still used to own/edit the PDF and apply OCG state.  For heavy
        preview rendering we save the current committed state to a temporary PDF
        and render that file through QtPdf.  This avoids depending on only one
        in-process PDF rasterizer for large map/CAD layer PDFs.
        """
        if not self._qtpdf_renderer_allowed(work_doc):
            return None
        key_source = "|".join([
            str(work_doc.path),
            str(getattr(work_doc, "render_generation", 0)),
            str(getattr(work_doc, "layer_state_hash", "")),
            str(getattr(work_doc, "current_page", 0)),
        ])
        key = hashlib.sha256(key_source.encode("utf-8", errors="ignore")).hexdigest()[:20]
        existing_doc = getattr(work_doc, "qtpdf_preview_doc", None)
        existing_key = str(getattr(work_doc, "qtpdf_preview_key", "") or "")
        existing_path = Path(str(getattr(work_doc, "qtpdf_preview_path", "") or ""))
        if existing_doc is not None and existing_key == key and existing_path.exists():
            return existing_doc

        self._qtpdf_close_preview_document(work_doc, remove_file=True)
        tmp_path = self._qtpdf_preview_cache_dir() / f"preview_{key}.pdf"
        try:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            diag_event("qtpdf_preview_save_begin", doc=work_doc.file_name, path=str(tmp_path), key=key)
            # QtPdf renders a reopened file, not PyMuPDF's in-memory UI layer state.
            # Before saving the temporary bridge PDF, synchronize the current OCG
            # UI state into the document default /ON and /OFF arrays.
            try:
                if hasattr(self, "_sync_persistent_ocg_state_for_doc"):
                    self._sync_persistent_ocg_state_for_doc(work_doc)
            except Exception as sync_exc:
                logging.exception("QtPdf OCG sync before temp save failed: %s", sync_exc)
                diag_event("qtpdf_preview_ocg_sync_failed", doc=work_doc.file_name, error=str(sync_exc))
            work_doc.doc.save(str(tmp_path), garbage=0, deflate=False)
            diag_event("qtpdf_preview_save_done", doc=work_doc.file_name, bytes=int(tmp_path.stat().st_size) if tmp_path.exists() else 0)
            # Optional native structural bridge: rewrite the temporary layered PDF
            # through qpdf.exe before QtPdf opens it.  This is not required for
            # normal operation, but gives us a non-Python native PDF structure
            # path for difficult On-Map/CAD OCG files.  If qpdf.exe is absent or
            # fails, the temp PDF above is used as-is.
            try:
                if "qpdf_native_rewrite_pdf" in globals() and callable(qpdf_native_rewrite_pdf):
                    qpdf_tmp = tmp_path.with_name(tmp_path.stem + "_qpdf.pdf")
                    ok, result = qpdf_native_rewrite_pdf(tmp_path, qpdf_tmp)
                    if ok and Path(str(result)).exists():
                        diag_event("qpdf_structural_rewrite_done", doc=work_doc.file_name, source=str(tmp_path), output=str(result))
                        tmp_path = Path(str(result))
                    else:
                        diag_event("qpdf_structural_rewrite_skipped", doc=work_doc.file_name, reason=str(result))
            except Exception as qpdf_exc:
                logging.exception("QPDF structural rewrite failed: %s", qpdf_exc)
                diag_event("qpdf_structural_rewrite_failed", doc=work_doc.file_name, error=str(qpdf_exc))
        except Exception as exc:
            logging.exception("QtPdf preview temp save failed: %s", exc)
            diag_event("qtpdf_preview_save_failed", doc=work_doc.file_name, error=str(exc))
            return None

        try:
            qdoc_cls = get_qtpdf_document_class() if "get_qtpdf_document_class" in globals() else None
            if qdoc_cls is None:
                diag_event("qtpdf_preview_load_skipped", doc=work_doc.file_name, reason="qtpdf_unavailable_or_disabled")
                return None
            qdoc = qdoc_cls(self)
            err = qdoc.load(str(tmp_path))
            # Local file loading is usually synchronous, but give Qt a short chance
            # to finish status transitions on slower company PCs.
            for _ in range(8):
                try:
                    status_name = str(qdoc.status()).lower()
                    if "ready" in status_name:
                        break
                    if "error" in status_name:
                        break
                except Exception:
                    pass
                QApplication.processEvents()
                time.sleep(0.015)
            work_doc.qtpdf_preview_doc = qdoc
            work_doc.qtpdf_preview_path = str(tmp_path)
            work_doc.qtpdf_preview_key = key
            diag_event("qtpdf_preview_load_done", doc=work_doc.file_name, error=str(err), status=str(qdoc.status()), mode=qtpdf_backend_mode() if "qtpdf_backend_mode" in globals() else "auto")
            return qdoc
        except Exception as exc:
            logging.exception("QtPdf preview load failed: %s", exc)
            diag_event("qtpdf_preview_load_failed", doc=work_doc.file_name, error=str(exc))
            self._qtpdf_close_preview_document(work_doc, remove_file=True)
            return None

    def _page_to_image_qtpdf(self, page: fitz.Page, render_zoom: float, work_doc: PdfWorkDocument, page_index: int) -> QImage | None:
        if not self._qtpdf_renderer_allowed(work_doc):
            return None
        try:
            width = max(1, int(float(page.rect.width) * float(render_zoom)))
            height = max(1, int(float(page.rect.height) * float(render_zoom)))
            qdoc = self._ensure_qtpdf_preview_document(work_doc)
            if qdoc is None:
                return None
            diag_event("qtpdf_render_begin", doc=work_doc.file_name, page_index=int(page_index), width=int(width), height=int(height), mode=qtpdf_backend_mode() if "qtpdf_backend_mode" in globals() else "auto")
            image = qdoc.render(int(page_index), QSize(width, height))
            if image is None or image.isNull():
                diag_event("qtpdf_render_empty", doc=work_doc.file_name, page_index=int(page_index))
                work_doc.qtpdf_render_fail_count = int(getattr(work_doc, "qtpdf_render_fail_count", 0)) + 1
                if work_doc.qtpdf_render_fail_count >= QTPDF_MAX_FAILURES_PER_DOCUMENT:
                    work_doc.qtpdf_renderer_disabled = True
                    diag_event("qtpdf_renderer_disabled", doc=work_doc.file_name, reason="empty_images", max_failures=QTPDF_MAX_FAILURES_PER_DOCUMENT)
                return None
            image = image.convertToFormat(QImage.Format.Format_RGB888).copy()
            work_doc.qtpdf_render_fail_count = 0
            diag_event("qtpdf_render_done", doc=work_doc.file_name, page_index=int(page_index), width=int(image.width()), height=int(image.height()))
            return image
        except Exception as exc:
            logging.exception("QtPdf render failed: %s", exc)
            diag_event("qtpdf_render_failed", doc=getattr(work_doc, "file_name", None), page_index=int(page_index), error=str(exc))
            try:
                work_doc.qtpdf_render_fail_count = int(getattr(work_doc, "qtpdf_render_fail_count", 0)) + 1
                if work_doc.qtpdf_render_fail_count >= QTPDF_MAX_FAILURES_PER_DOCUMENT:
                    work_doc.qtpdf_renderer_disabled = True
                    diag_event("qtpdf_renderer_disabled", doc=work_doc.file_name, reason="exceptions", max_failures=QTPDF_MAX_FAILURES_PER_DOCUMENT)
            except Exception:
                pass
            return None

    def _page_to_image(self, page: fitz.Page, zoom: float, work_doc: PdfWorkDocument | None = None, page_index: int = 0) -> QImage:
        target_zoom = max(0.05, float(zoom))
        if is_onmap_document(work_doc):
            diag_event("onmap_page_to_image_begin", doc=work_doc.file_name, page_index=page_index, zoom=float(zoom), page_rect=str(page.rect))
        render_zoom = target_zoom
        cache_key = ""
        if work_doc is not None:
            try:
                manual_layer = bool(is_onmap_or_heavy_confirmed(work_doc))
                if manual_layer:
                    layer_hash = getattr(work_doc, "layer_state_hash", "") or f"g{getattr(work_doc, 'render_generation', 0)}"
                else:
                    layer_hash = self._pdf_layer_state_hash(work_doc) if hasattr(self, "_pdf_layer_state_hash") else getattr(work_doc, "layer_state_hash", "")
                generation = getattr(work_doc, "render_generation", 0)
                base_pixels = max(1.0, float(page.rect.width) * float(page.rect.height))
                # Dedicated viewers such as PDF-XChange usually use tiled / high-quality
                # preview paths for map drawings.  We do not yet have a full tiled
                # viewport renderer, but explicit [미리보기 갱신] should not be forced
                # through the old ultra-low 1.2 MP cap.  Use a larger but still bounded
                # cap for the one-shot manual refresh, while keeping a smaller fast cap
                # available for passive/safe modes.
                if is_onmap_or_heavy_confirmed(work_doc):
                    quality = onmap_preview_quality_mode() if "onmap_preview_quality_mode" in globals() else "sharp"
                    sharp = bool(getattr(work_doc, "layer_preview_sharp_next_render", False))
                    if quality == "fast":
                        cap_pixels = ONMAP_MAX_PREVIEW_PIXELS_FAST if is_onmap_document(work_doc) else HEAVY_LAYER_MAX_PREVIEW_PIXELS
                    elif sharp or quality == "sharp":
                        cap_pixels = ONMAP_MAX_PREVIEW_PIXELS_SHARP if is_onmap_document(work_doc) else HEAVY_LAYER_MAX_PREVIEW_PIXELS_SHARP
                    else:
                        cap_pixels = ONMAP_MAX_PREVIEW_PIXELS if is_onmap_document(work_doc) else HEAVY_LAYER_MAX_PREVIEW_PIXELS
                    if base_pixels * render_zoom * render_zoom > float(cap_pixels):
                        render_zoom = max(0.08, math.sqrt(float(cap_pixels) / base_pixels))
                    try:
                        work_doc.layer_preview_last_cap_pixels = int(cap_pixels)
                        work_doc.layer_preview_last_effective_dpi = int(round(float(render_zoom) * 72.0))
                    except Exception:
                        pass
                    diag_event(
                        "layer_preview_quality_selected",
                        doc=getattr(work_doc, "file_name", None),
                        page_index=int(page_index),
                        quality=str(quality),
                        sharp=bool(sharp),
                        cap_pixels=int(cap_pixels),
                        render_zoom=float(render_zoom),
                        effective_dpi=int(round(float(render_zoom) * 72.0)),
                    )
                cache_key = f"p{page_index}|z{target_zoom:.4f}|rz{render_zoom:.4f}|g{generation}|l{layer_hash}|q{getattr(work_doc, 'layer_preview_last_cap_pixels', 0)}"
                cached = work_doc.render_cache.get(cache_key)
                if cached is not None:
                    return cached.copy()
            except Exception:
                cache_key = ""
                render_zoom = target_zoom

        image = None
        if is_onmap_or_heavy_confirmed(work_doc):
            image = self._page_to_image_qtpdf(page, render_zoom, work_doc, page_index)
        if image is None:
            diag_event("pixmap_begin", doc=getattr(work_doc, "file_name", None), page_index=page_index, render_zoom=float(render_zoom), target_zoom=float(target_zoom)) if work_doc is not None and (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False)) else None
            pix = page.get_pixmap(matrix=fitz.Matrix(render_zoom, render_zoom), alpha=False)
            diag_event("pixmap_done", doc=getattr(work_doc, "file_name", None), page_index=page_index, width=int(pix.width), height=int(pix.height), stride=int(pix.stride)) if work_doc is not None and (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False)) else None
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            try:
                del pix
            except Exception:
                pass

        # On-Map PDFs can contain hundreds of thousands of vector objects.
        # If the preview render was capped, do NOT scale it back to the requested
        # zoom size because that recreates a huge QImage/QPixmap and can terminate
        # the Qt process under repeated layer toggles.  The viewer layout below
        # derives the effective zoom from the resulting image size.
        if abs(render_zoom - target_zoom) > 0.0001 and not (work_doc is not None and (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False))):
            target_width = max(1, int(float(page.rect.width) * target_zoom))
            target_height = max(1, int(float(page.rect.height) * target_zoom))
            image = image.scaled(
                target_width,
                target_height,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )

        if work_doc is not None and cache_key:
            try:
                work_doc.render_cache[cache_key] = image.copy()
                work_doc.render_cache_order.append(cache_key)
                max_cache = ONMAP_MAX_CACHE_ITEMS if getattr(work_doc, "onmap_mode", False) else (HEAVY_LAYER_MAX_CACHE_ITEMS if getattr(work_doc, "heavy_layer_mode", False) else 12)
                while len(work_doc.render_cache_order) > max_cache:
                    old_key = work_doc.render_cache_order.pop(0)
                    work_doc.render_cache.pop(old_key, None)
            except Exception:
                pass
        return image
