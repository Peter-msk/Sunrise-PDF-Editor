from __future__ import annotations

from ._imports import *


class PageImageExportMixin:
    def export_current_page_image(self) -> None:
        """Export the active page through the ordinary PDF image path.

        This command deliberately never delegates to On-Map export.  On-Map
        export remains a separate explicit action on the On-Map ribbon tab.
        """
        doc = self.active_doc()
        if doc is None:
            return
        default_name = str(doc.path.parent / f"{doc.path.stem}_page_{doc.current_page + 1}.png")
        dialog = CurrentPageImageExportDialog(default_name, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        out = dialog.output_path()
        dpi = int(dialog.dpi())
        try:
            page = doc.doc.load_page(doc.current_page)
            zoom = max(1.0, float(dpi) / 72.0)
            if page.rect.width * page.rect.height * zoom * zoom > 60_000_000:
                raise RuntimeError("선택한 DPI의 이미지가 너무 큽니다(6천만 픽셀 초과). DPI를 낮추세요.")
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            try:
                if hasattr(pix, "set_dpi"):
                    pix.set_dpi(dpi, dpi)
            except Exception:
                pass
            saved_path = self._save_pixmap_atomic(pix, Path(out), dpi, context="current_page_export")
            QMessageBox.information(self, "이미지 저장 완료", str(saved_path))
        except Exception as exc:
            QMessageBox.critical(self, "이미지 저장 실패", str(exc))

    def export_pages_images(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return

        selected = self.selected_page_indices()
        if selected:
            default_range = ",".join(str(i + 1) for i in selected)
        else:
            default_range = f"1-{doc.page_count}"

        dialog = PageImageExportDialog(doc.page_count, default_range, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        progress = None
        out_dir = None
        saved_count = 0
        created_paths: list[Path] = []
        canceled = False
        try:
            indexes = parse_page_ranges(dialog.page_range(), doc.page_count) or list(range(doc.page_count))
            out_dir = Path(dialog.folder())
            out_dir.mkdir(parents=True, exist_ok=True)
            reserved_paths: set[str] = set()

            fmt = dialog.image_format()
            suffix = "jpg" if fmt == "jpg" else fmt
            zoom = dialog.dpi() / 72.0

            progress = QProgressDialog("페이지 이미지 저장 중...", "취소", 0, len(indexes), self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            for pos, page_index in enumerate(indexes):
                progress.setValue(pos)
                QApplication.processEvents()
                if progress.wasCanceled():
                    canceled = True
                    break
                page = doc.doc.load_page(page_index)
                if page.rect.width * page.rect.height * zoom * zoom > 60_000_000:
                    raise RuntimeError(f"{page_index + 1}쪽의 이미지가 너무 큽니다. DPI를 낮추세요.")
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                try:
                    if hasattr(pix, "set_dpi"):
                        pix.set_dpi(int(dialog.dpi()), int(dialog.dpi()))
                except Exception:
                    pass
                requested_path = out_dir / f"{doc.path.stem}_page_{page_index + 1:03d}.{suffix}"
                out_path = self._next_available_output_path(requested_path, reserved_paths)
                reserved_paths.add(self._path_key(out_path))
                saved = self._save_pixmap_atomic(pix, out_path, int(dialog.dpi()), context="page_batch_export")
                created_paths.append(saved)
                saved_count += 1

            self._finish_progress_dialog(progress, final_value=len(indexes))
            progress = None
            title = "페이지 이미지 추출 취소" if canceled else "페이지 이미지 추출 완료"
            QMessageBox.information(self, title, f"{saved_count}개 이미지를 저장했습니다.\n\n{out_dir}")
        except Exception as exc:
            # Unexpected failures undo only outputs published by this batch;
            # pre-existing files and other applications' files are untouched.
            cleanup_errors = []
            for created in created_paths:
                try:
                    created.unlink()
                except OSError as cleanup_exc:
                    cleanup_errors.append(str(created))
                    logging.error("page image rollback failed: %s", cleanup_exc)
            self._finish_progress_dialog(progress)
            progress = None
            detail = str(exc)
            if cleanup_errors:
                detail += "\n일부 생성 파일을 정리하지 못했습니다: " + ", ".join(cleanup_errors)
            QMessageBox.critical(self, "페이지 이미지 추출 실패", detail)

    def extract_internal_images(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        last_dir = ""
        try:
            last_dir = str(self.settings.value("export/internal_images/last_dir", "", str) or "")
        except Exception:
            pass
        folder = QFileDialog.getExistingDirectory(self, "내장 이미지 저장 폴더 선택", last_dir)
        if not folder:
            return
        try:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"export/internal_images/last_dir": str(folder)})
            else:
                self.settings.setValue("export/internal_images/last_dir", str(folder))
        except Exception:
            pass
        progress = None
        canceled = False
        try:
            out_dir = Path(folder)
            out_dir.mkdir(parents=True, exist_ok=True)
            count = 0
            used: set[int] = set()
            reserved_paths: set[str] = set()
            progress = QProgressDialog("내장 이미지 추출 중...", "취소", 0, doc.page_count, self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            for page_index in range(doc.page_count):
                progress.setValue(page_index)
                QApplication.processEvents()
                if progress.wasCanceled():
                    canceled = True
                    break
                page = doc.doc.load_page(page_index)
                for image_info in page.get_images(full=True):
                    xref = image_info[0]
                    if xref in used:
                        continue
                    used.add(xref)
                    pix = fitz.Pixmap(doc.doc, xref)
                    if pix.n >= 5:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    requested_path = out_dir / f"{doc.path.stem}_image_{count + 1:03d}.png"
                    out_path = self._next_available_output_path(requested_path, reserved_paths)
                    reserved_paths.add(self._path_key(out_path))
                    self._save_pixmap_atomic(pix, out_path, 0, context="internal_image_extract")
                    count += 1
            self._finish_progress_dialog(progress, final_value=doc.page_count)
            progress = None
            title = "이미지 추출 취소" if canceled else "이미지 추출 완료"
            QMessageBox.information(self, title, f"{count}개 이미지를 추출했습니다.")
        except Exception as exc:
            self._finish_progress_dialog(progress)
            progress = None
            QMessageBox.critical(self, "이미지 추출 실패", str(exc))
