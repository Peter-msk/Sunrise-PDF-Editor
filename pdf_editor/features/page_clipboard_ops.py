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
from ..practical_tools import _guard as _guard_lossless_pdf_export

class PageClipboardOpsMixin:
    def _save_page_indices_to_pdf(self, indices: list[int], out: str) -> Path | None:
        """Save selected pages without ever replacing an original/open PDF."""
        doc = self.active_doc()
        if doc is None:
            return None
        normalized = list(dict.fromkeys(int(i) for i in indices))
        if not normalized:
            raise ValueError("저장할 페이지가 없습니다.")
        if any(i < 0 or i >= int(doc.page_count) for i in normalized):
            raise ValueError("저장할 페이지 범위가 문서 범위를 벗어납니다.")
        _guard_lossless_pdf_export(doc.doc, "페이지 추출")
        is_full_ordered_document = normalized == list(range(int(doc.page_count)))
        if doc.doc.get_toc() and not is_full_ordered_document:
            raise RuntimeError("북마크가 있는 PDF의 부분 추출은 목차 손실을 방지하기 위해 제한합니다.")
        out_path = self._protected_pdf_output_path(
            out,
            operation_name="페이지 추출",
            source_paths=[doc.path],
            protect_open_documents=True,
        )
        if out_path is None:
            return None
        # The typed extract destination is not an explicit overwrite consent.
        # Do not replace a prior user result even if it is not the source PDF.
        if out_path.exists():
            raise FileExistsError(f"이미 존재하는 PDF 결과입니다. 다른 파일명을 선택하세요: {out_path.name}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = out_path.with_name(f".{out_path.stem}.extract_{uuid.uuid4().hex}.tmp.pdf")
        new_doc = fitz.open()
        try:
            for page_index in normalized:
                new_doc.insert_pdf(doc.doc, from_page=page_index, to_page=page_index, links=True, annots=True)
            if is_full_ordered_document:
                if doc.doc.get_toc():
                    new_doc.set_toc(doc.doc.get_toc())
                new_doc.set_metadata({k: v for k, v in doc.doc.metadata.items()
                                      if k in {"title", "author", "subject", "keywords", "creator", "producer"} and v})
            new_doc.save(temp_path, garbage=4, deflate=True)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise RuntimeError("페이지 추출 임시 결과가 생성되지 않았습니다.")
            with fitz.open(temp_path) as verified:
                if int(verified.page_count) != len(normalized):
                    raise RuntimeError(
                        f"페이지 추출 결과 검증 실패: 예상 {len(normalized)}쪽 / 결과 {verified.page_count}쪽"
                    )
                for output_index, source_index in enumerate(normalized):
                    original_page = doc.doc.load_page(source_index)
                    output_page = verified.load_page(output_index)
                    if (sum(1 for _ in (original_page.annots() or ())) !=
                            sum(1 for _ in (output_page.annots() or ())) or
                            len(original_page.get_links()) != len(output_page.get_links())):
                        raise RuntimeError(f"추출 {source_index + 1}쪽의 주석/링크 보존 검증 실패")
                if is_full_ordered_document and verified.get_toc() != doc.doc.get_toc():
                    raise RuntimeError("전체 페이지 추출 후 북마크가 일치하지 않습니다.")
            os.replace(temp_path, out_path)
            return out_path
        finally:
            new_doc.close()
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except Exception:
                logging.exception("page extract temp cleanup failed: %s", temp_path)


    def copy_selected_pages_to_clipboard(self) -> bool:
        """Copy selected pages into the program-local PDF page clipboard."""
        doc = self.active_doc()
        if doc is None:
            return False
        indices = self.selected_page_indices()
        if not indices:
            QMessageBox.information(self, "페이지 복사", "복사할 페이지를 선택하세요.")
            return False
        try:
            indices = sorted(dict.fromkeys(int(i) for i in indices if 0 <= int(i) < doc.page_count))
        except Exception:
            indices = []
        if not indices:
            QMessageBox.warning(self, "페이지 복사", "유효한 선택 페이지가 없습니다.")
            return False

        # Large On-Map / heavy-layer documents may carry OCG resources.  Allow the
        # operation, but make the cost and possible layer/cache reset explicit.
        source_heavy = bool(is_onmap_or_heavy_confirmed(doc))
        if source_heavy:
            result = QMessageBox.question(
                self,
                "대용량/온맵 페이지 복사",
                "선택한 문서는 온맵 또는 대용량 레이어 PDF입니다.\n"
                "페이지 내용은 복사할 수 있지만 레이어/렌더링 캐시가 커질 수 있습니다.\n\n"
                "계속 복사할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if result != QMessageBox.StandardButton.Yes:
                return False

        temp_doc = fitz.open()
        try:
            for page_index in indices:
                temp_doc.insert_pdf(doc.doc, from_page=page_index, to_page=page_index)
            pdf_bytes = temp_doc.tobytes(garbage=4, deflate=True)
        finally:
            temp_doc.close()

        max_bytes = 300 * 1024 * 1024
        if len(pdf_bytes) > max_bytes:
            QMessageBox.warning(
                self,
                "페이지 복사 제한",
                f"복사 결과가 너무 큽니다.\n\n크기: {len(pdf_bytes) / (1024 * 1024):.1f} MB\n제한: {max_bytes // (1024 * 1024)} MB",
            )
            return False

        self._page_clipboard = PdfPageClipboard(
            pdf_bytes=pdf_bytes,
            source_name=doc.file_name,
            source_path=str(doc.path),
            page_indices=indices,
            page_count=len(indices),
            copied_at=time.time(),
            source_onmap_or_heavy=source_heavy,
        )
        self._update_actions()
        try:
            self.statusBar().showMessage(
                f"페이지 복사 완료: {doc.file_name} / {len(indices)}개 / {len(pdf_bytes) / (1024 * 1024):.1f} MB",
                5000,
            )
        except Exception:
            pass
        return True

    def _copied_pages_label(self) -> str:
        clip = getattr(self, "_page_clipboard", None)
        if not clip or not getattr(clip, "pdf_bytes", None):
            return "복사된 페이지 없음"
        try:
            return f"복사됨: {clip.source_name} / {clip.page_count}개"
        except Exception:
            return "복사된 페이지 있음"

    def _invalidate_after_page_clipboard_paste(self, doc: PdfWorkDocument) -> None:
        """Reset document-local render/layer accelerators after page insertion."""
        try:
            doc.render_generation += 1
            doc.render_cache.clear()
            doc.render_cache_order.clear()
            doc.page_size_cache.clear()
        except Exception:
            pass
        try:
            doc.layer_configs_cache = []
            doc.layer_configs_cache_generation = -1
        except Exception:
            pass
        if bool(is_onmap_or_heavy_confirmed(doc)):
            try:
                doc.layer_atlas_status = "unknown"
                doc.layer_atlas_reason = "page_clipboard_paste"
                doc.layer_atlas_path = ""
                doc.layer_atlas_sig = ""
                doc.layer_atlas_page_map = []
                doc.layer_atlas_build_in_progress = False
            except Exception:
                pass
            try:
                doc.layer_state_hash = ""
                doc.worker_preview_key = ""
                doc.worker_preview_path = ""
                doc.native_snapshot_required = True
                doc.onmap_preview_dirty = True
                doc.layer_preview_dirty = True
                doc.layer_preview_reason = "페이지 삽입 후 미리보기 갱신 필요"
            except Exception:
                pass
        try:
            if hasattr(self, "_clear_render_cache"):
                self._clear_render_cache(doc)
        except Exception:
            pass

    def _paste_anchor_pages(self, target: PdfWorkDocument) -> list[int]:
        """Return target-side selected pages for paste anchoring.

        If pages are selected in the target document, insertion uses the first
        selected page for "before" and the last selected page for "after".  If
        nothing is selected, the current page is used.  This matches common PDF
        editors and keeps Ctrl+V predictable.
        """
        try:
            indices = sorted({int(self.page_list.row(item)) for item in self.page_list.selectedItems()})
            indices = [i for i in indices if 0 <= i < int(target.page_count)]
        except Exception:
            indices = []
        if not indices:
            try:
                indices = [max(0, min(int(target.current_page), int(target.page_count) - 1))]
            except Exception:
                indices = [0]
        return indices

    def paste_copied_pages_with_dialog(self) -> None:
        """Ctrl+V entry point: ask the user where the copied pages should go."""
        target = self.active_doc()
        clip = getattr(self, "_page_clipboard", None)
        if target is None:
            return
        if not clip or not getattr(clip, "pdf_bytes", None):
            QMessageBox.information(self, "페이지 붙여넣기", "먼저 Ctrl+C 또는 [선택 페이지 복사]로 페이지를 복사하세요.")
            return
        dialog = PagePasteLocationDialog(
            clipboard_label=self._copied_pages_label(),
            target_label=f"대상 PDF: {getattr(target, 'file_name', '')} / 현재 {int(getattr(target, 'current_page', 0)) + 1}쪽",
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.paste_copied_pages(dialog.location())

    def paste_copied_pages(self, where: str = "after") -> None:
        """Paste copied PDF pages into the active document.

        where: start | before | after | end
        """
        target = self.active_doc()
        clip = getattr(self, "_page_clipboard", None)
        if target is None:
            return
        if not clip or not getattr(clip, "pdf_bytes", None):
            QMessageBox.information(self, "페이지 붙여넣기", "먼저 다른 PDF 또는 현재 PDF에서 페이지를 복사하세요.")
            return

        old_count = int(target.page_count)
        anchors = self._paste_anchor_pages(target)
        first_anchor = min(anchors) if anchors else max(0, min(int(target.current_page), old_count - 1))
        last_anchor = max(anchors) if anchors else max(0, min(int(target.current_page), old_count - 1))
        if where == "start":
            start_at = 0
            inserted_first_page = 0
            where_text = "PDF 맨 앞"
        elif where == "before":
            start_at = max(0, min(int(first_anchor), old_count))
            inserted_first_page = start_at
            where_text = "선택/현재 페이지 앞"
        elif where == "end":
            start_at = -1
            inserted_first_page = old_count
            where_text = "PDF 맨 끝"
        else:
            after_pos = int(last_anchor) + 1
            start_at = after_pos if after_pos < old_count else -1
            inserted_first_page = after_pos if after_pos < old_count else old_count
            where_text = "선택/현재 페이지 뒤"

        if bool(getattr(clip, "source_onmap_or_heavy", False)) or bool(is_onmap_or_heavy_confirmed(target)):
            result = QMessageBox.question(
                self,
                "대용량/온맵 페이지 붙여넣기",
                "원본 또는 대상이 온맵/대용량 레이어 PDF입니다.\n"
                "붙여넣기 후 대상 문서의 레이어/렌더링 캐시는 초기화되고 미리보기 갱신이 필요할 수 있습니다.\n\n"
                f"{where_text}에 {int(getattr(clip, 'page_count', 0) or 0)}개 페이지를 붙여넣을까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if result != QMessageBox.StandardButton.Yes:
                return

        src = None
        previous_snapshots = len(target.undo_stack)
        self.save_snapshot()
        if len(target.undo_stack) <= previous_snapshots:
            QMessageBox.warning(self, "페이지 붙여넣기", "원본 보호용 Undo 스냅샷을 만들 수 없어 붙여넣기를 중단했습니다.")
            return
        try:
            src = fitz.open(stream=bytes(clip.pdf_bytes), filetype="pdf")
            target.doc.insert_pdf(src, start_at=start_at)
            target.current_page = max(0, min(inserted_first_page, target.page_count - 1))
            self._invalidate_after_page_clipboard_paste(target)
            self._set_dirty(True)
            self.refresh_left_panels()
            try:
                self.page_list.setCurrentRow(target.current_page)
            except Exception:
                pass
            self.render_current_page(immediate=True)
            try:
                self.statusBar().showMessage(
                    f"페이지 붙여넣기 완료: {clip.source_name}에서 {clip.page_count}개 → {target.file_name} {where_text}",
                    6000,
                )
            except Exception:
                pass
        except Exception as exc:
            logging.exception("page paste failed: %s", exc)
            if not self.restore_last_snapshot_for_safety("페이지 붙여넣기 실패 안전 복원"):
                logging.critical("page paste rollback unavailable; live document may be partially modified")
            QMessageBox.critical(self, "페이지 붙여넣기 실패", str(exc))
        finally:
            if src is not None:
                try:
                    src.close()
                except Exception:
                    pass

    def paste_copied_pages_to_start(self) -> None:
        self.paste_copied_pages("start")

    def paste_copied_pages_before(self) -> None:
        self.paste_copied_pages("before")

    def paste_copied_pages_after(self) -> None:
        self.paste_copied_pages("after")

    def paste_copied_pages_to_end(self) -> None:
        self.paste_copied_pages("end")

