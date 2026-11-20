from __future__ import annotations

from ._imports import *
from ...practical_tools import _guard as _guard_lossless_pdf_export


class PageDocumentExportMixin:
    def extract_pages_by_dialog(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return

        selected = self.selected_page_indices()
        default_range = ",".join(str(i + 1) for i in selected) if selected else f"1-{doc.page_count}"
        default_name = f"{doc.path.stem}_extract.pdf"
        dialog = PageExtractDialog(doc.page_count, default_range, default_name, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            indices = parse_page_ranges(dialog.page_range(), doc.page_count) or list(range(doc.page_count))
            saved_path = self._save_page_indices_to_pdf(indices, dialog.output_path())
            if saved_path is None:
                return
            QMessageBox.information(self, "추출 완료", f"{len(indices)}개 페이지를 저장했습니다.\n\n{saved_path}")
        except Exception as exc:
            QMessageBox.critical(self, "페이지 추출 실패", str(exc))

    def extract_selected_pages_direct(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        indices = self.selected_page_indices()
        if not indices:
            return
        last_dir = str(self.settings.value("export/pdf_extract/last_dir", "", str) or "") if hasattr(self, "settings") else ""
        default_out = str(Path(last_dir) / f"{doc.path.stem}_selected.pdf") if last_dir else str(doc.path.parent / f"{doc.path.stem}_selected.pdf")
        out, _ = QFileDialog.getSaveFileName(self, "선택 페이지 바로 추출", default_out, "PDF 파일 (*.pdf)")
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        try:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"export/pdf_extract/last_dir": str(Path(out).parent)})
            else:
                self.settings.setValue("export/pdf_extract/last_dir", str(Path(out).parent))
        except Exception:
            pass
        try:
            saved_path = self._save_page_indices_to_pdf(indices, out)
            if saved_path is None:
                return
            QMessageBox.information(self, "추출 완료", f"{len(indices)}개 선택 페이지를 저장했습니다.\n\n{saved_path}")
        except Exception as exc:
            QMessageBox.critical(self, "선택 페이지 추출 실패", str(exc))

    def split_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        last_dir = str(self.settings.value("export/split_pdf/last_dir", "", str) or "") if hasattr(self, "settings") else ""
        folder = QFileDialog.getExistingDirectory(self, "페이지별 PDF 저장 폴더 선택", last_dir)
        if not folder:
            return
        try:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"export/split_pdf/last_dir": str(folder)})
            else:
                self.settings.setValue("export/split_pdf/last_dir", str(folder))
        except Exception:
            pass
        progress = None
        saved_count = 0
        created_paths: list[Path] = []
        canceled = False
        try:
            _guard_lossless_pdf_export(doc.doc, "페이지별 분할")
            if doc.doc.get_toc():
                raise RuntimeError("북마크가 있는 PDF는 분할 시 목차가 소실되므로 안전을 위해 차단합니다.")
            out_dir = Path(folder)
            out_dir.mkdir(parents=True, exist_ok=True)
            reserved_paths: set[str] = set()
            progress = QProgressDialog("페이지별 PDF 저장 중...", "취소", 0, doc.page_count, self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            for i in range(doc.page_count):
                progress.setValue(i)
                QApplication.processEvents()
                if progress.wasCanceled():
                    canceled = True
                    break
                requested_path = out_dir / f"{doc.path.stem}_page_{i + 1:03d}.pdf"
                out_path = self._next_available_output_path(requested_path, reserved_paths)
                reserved_paths.add(self._path_key(out_path))
                protected = self._protected_pdf_output_path(
                    out_path,
                    operation_name="페이지별 분할",
                    source_paths=[doc.path],
                    protect_open_documents=True,
                )
                if protected is None:
                    raise RuntimeError(f"출력 경로 충돌: {out_path.name}")
                temp_path = protected.with_name(f".{protected.stem}.split_{uuid.uuid4().hex}.tmp.pdf")
                new_doc = fitz.open()
                try:
                    new_doc.insert_pdf(doc.doc, from_page=i, to_page=i, links=True, annots=True)
                    new_doc.save(temp_path, garbage=4, deflate=True)
                    with fitz.open(temp_path) as verified:
                        if int(verified.page_count) != 1:
                            raise RuntimeError(f"{i + 1}쪽 분할 결과 검증 실패")
                        src_page = doc.doc.load_page(i)
                        dst_page = verified.load_page(0)
                        if (sum(1 for _ in (src_page.annots() or ())) !=
                                sum(1 for _ in (dst_page.annots() or ())) or
                                len(src_page.get_links()) != len(dst_page.get_links())):
                            raise RuntimeError(f"{i + 1}쪽의 주석/링크 보존 검증 실패")
                    os.replace(temp_path, protected)
                    created_paths.append(protected)
                    saved_count += 1
                finally:
                    new_doc.close()
                    try:
                        if temp_path.exists():
                            temp_path.unlink()
                    except Exception:
                        logging.exception("split temp cleanup failed: %s", temp_path)
            if canceled:
                self._finish_progress_dialog(progress)
            else:
                self._finish_progress_dialog(progress, final_value=doc.page_count)
            progress = None
            title = "페이지별 분할 취소" if canceled else "페이지별 분할 완료"
            QMessageBox.information(self, title, f"{saved_count}개 페이지 PDF를 저장했습니다.\n\n{out_dir}")
        except Exception as exc:
            # On failure, roll back files created by this invocation. On user
            # cancellation, completed outputs are intentionally retained.
            for created in created_paths:
                try:
                    created.unlink(missing_ok=True)
                except OSError:
                    logging.exception("split rollback cleanup failed: %s", created)
            self._finish_progress_dialog(progress)
            QMessageBox.critical(self, "분할 실패", str(exc))

    def reorder_pages(self) -> None:
        """Reorder the existing document in place to retain attachments and TOC.

        Building a replacement document with insert_pdf() destroys document-level
        metadata, embedded files and outlines.  move_page() preserves those
        resources and automatically adjusts outline page references.
        """
        doc = self.active_doc()
        if doc is None:
            return
        text, ok = QInputDialog.getText(
            self, "페이지 순서 변경", "새 순서 입력 예: 3,1,2,4-6", text=f"1-{doc.page_count}"
        )
        if not ok:
            return
        try:
            order = parse_page_ranges(text, doc.page_count)
            if len(order) != doc.page_count or sorted(order) != list(range(doc.page_count)):
                QMessageBox.warning(self, "순서 오류", "모든 페이지를 중복 없이 한 번씩 포함해야 합니다.")
                return
            if order == list(range(doc.page_count)):
                return  # No change, no undo entry.
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 페이지 재정렬을 중단했습니다.")
            try:
                # Track original page identities as they move to their new slots.
                identities = list(range(doc.page_count))
                for target_index, original_page in enumerate(order):
                    current_index = identities.index(original_page)
                    if current_index != target_index:
                        doc.doc.move_page(current_index, target_index)
                        identities.insert(target_index, identities.pop(current_index))
                doc.current_page = 0
                if hasattr(self, "_invalidate_after_page_clipboard_paste"):
                    self._invalidate_after_page_clipboard_paste(doc)
                self._set_dirty(True)
                self.refresh_left_panels()
                self.render_current_page(immediate=True)
            except Exception:
                if not self.restore_last_snapshot_for_safety("페이지 순서 변경 실패 안전 복원"):
                    logging.critical("page reorder rollback unavailable; live document may be partially changed")
                raise
        except Exception as exc:
            logging.exception("reorder pages failed: %s", exc)
            QMessageBox.critical(self, "페이지 순서 변경 실패", str(exc))

    def crop_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        text, ok = QInputDialog.getText(self, "페이지 크롭", "여백 입력 pt: 왼쪽,위,오른쪽,아래", text="20,20,20,20")
        if not ok:
            return
        try:
            values = [float(v.strip()) for v in text.split(",")]
            if len(values) != 4:
                raise ValueError("여백은 왼쪽, 위, 오른쪽, 아래 4개 값을 입력해야 합니다.")
            left, top, right, bottom = values
            if min(values) < 0:
                raise ValueError("크롭 여백은 0 이상의 값이어야 합니다.")
            indices = self.selected_page_indices()
            if not indices:
                QMessageBox.information(self, "페이지 크롭", "크롭할 페이지를 선택하세요.")
                return
            validated: list[tuple[int, fitz.Rect]] = []
            for page_index in indices:
                page = doc.doc.load_page(page_index)
                rect = page.cropbox
                new_rect = fitz.Rect(rect.x0 + left, rect.y0 + top, rect.x1 - right, rect.y1 - bottom)
                if new_rect.width <= 10 or new_rect.height <= 10:
                    raise ValueError(f"{page_index + 1}쪽의 크롭 결과가 너무 작습니다.")
                validated.append((page_index, new_rect))
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 페이지 크롭을 중단했습니다.")
            try:
                for page_index, new_rect in validated:
                    doc.doc.load_page(page_index).set_cropbox(new_rect)
            except Exception:
                if hasattr(self, "restore_last_snapshot_for_safety"):
                    self.restore_last_snapshot_for_safety("페이지 크롭 실패 안전 복원")
                raise
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
        except Exception as exc:
            QMessageBox.critical(self, "크롭 실패", str(exc))
