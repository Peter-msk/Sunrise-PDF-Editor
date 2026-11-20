from __future__ import annotations

from ..common import *
from ..widgets import *
from ..dialogs import *


from .document_structure_transaction import (
    structure_edit_transaction, simple_toc_for_rebuild,
    write_new_attachment_file, safe_attachment_basename,
)


class NavigationOpsMixin:
    """Left sidebar panels: bookmarks, comments, attachments, search result navigation."""

    _NAV_PANEL_ATTRS = {
        "bookmarks": "bookmark_panel",
        "comments": "comments_panel",
        "attachments": "attachments_panel",
        "links": "link_panel",
    }

    def _navigation_panel_signature(self, doc: Optional[PdfWorkDocument]) -> tuple[int, int, int]:
        if doc is None:
            return (0, -1, 0)
        return (
            id(doc),
            int(getattr(doc, "render_generation", 0) or 0),
            int(getattr(doc, "page_count", 0) or 0),
        )

    def refresh_navigation_panels(self, *, force: bool = False, key: str | None = None) -> None:
        """Refresh only the visible/explicit navigation panel.

        Comments and links scan every PDF page.  R02 refreshed all four panels
        after many unrelated UI events, including when those tabs were hidden.
        R09 makes the visible tab the refresh owner and caches by document
        generation.  Manual refresh buttons pass ``force=True``.
        """
        doc = self.active_doc()
        target_key = str(key or self.current_left_panel_key())
        attr = self._NAV_PANEL_ATTRS.get(target_key)
        if not attr:
            return
        panel = getattr(self, attr, None)
        if panel is None:
            return
        signature = self._navigation_panel_signature(doc)
        cache = getattr(self, "_navigation_panel_refresh_cache", None)
        if cache is None:
            cache = {}
            self._navigation_panel_refresh_cache = cache
        if not force and cache.get(target_key) == signature:
            return
        try:
            panel.update_for_doc(doc)
            cache[target_key] = signature
        except Exception as exc:
            logging.exception("navigation panel refresh failed: %s %s", attr, exc)

    def on_left_panel_tab_changed(self, _index: int) -> None:
        key = self.current_left_panel_key()
        if key in self._NAV_PANEL_ATTRS:
            self.refresh_navigation_panels(key=key)

    def goto_panel_page(self, page_index: int) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        if not (0 <= page_index < doc.page_count):
            return
        doc.current_page = int(page_index)
        self.render_current_page(immediate=True)
        try:
            self.page_list.setCurrentRow(doc.current_page)
            self.page_jump_spin.setValue(doc.current_page + 1)
        except Exception:
            pass
        self.statusBar().showMessage(f"{doc.current_page + 1}쪽으로 이동했습니다.", 3000)

    # ------------------------------------------------------------------
    # Bookmark panel
    # ------------------------------------------------------------------
    def add_current_bookmark(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        title, ok = QInputDialog.getText(self, "북마크 추가", "북마크 이름", text=f"{doc.current_page + 1}쪽")
        title = title.strip()
        if not ok or not title:
            return
        try:
            toc = simple_toc_for_rebuild(doc.doc)
            toc.append([1, title, doc.current_page + 1])
            with structure_edit_transaction(self):
                doc.doc.set_toc(toc)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
            self.statusBar().showMessage("북마크를 추가했습니다. PDF 저장을 실행해야 파일에 반영됩니다.", 5000)
        except Exception as exc:
            logging.exception("add bookmark failed: %s", exc)
            QMessageBox.critical(self, "북마크 추가 실패", str(exc))

    def rename_selected_bookmark(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        panel = getattr(self, "bookmark_panel", None)
        index = panel.selected_toc_index() if panel is not None else None
        if index is None:
            QMessageBox.information(self, "북마크 이름 변경", "변경할 북마크를 선택하세요.")
            return
        try:
            toc = doc.doc.get_toc(simple=True) or []
            if not (0 <= index < len(toc)):
                raise IndexError("선택한 북마크 인덱스가 유효하지 않습니다.")
            title, ok = QInputDialog.getText(self, "북마크 이름 변경", "새 이름", text=str(toc[index][1] or ""))
            title = title.strip()
            if not ok or not title or title == str(toc[index][1] or ""):
                return
            # set_toc_item keeps rich destinations/styles on other bookmarks.
            with structure_edit_transaction(self):
                doc.doc.set_toc_item(index, title=title)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
        except Exception as exc:
            logging.exception("rename bookmark failed: %s", exc)
            QMessageBox.critical(self, "북마크 이름 변경 실패", str(exc))

    def delete_selected_bookmark(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        panel = getattr(self, "bookmark_panel", None)
        index = panel.selected_toc_index() if panel is not None else None
        if index is None:
            QMessageBox.information(self, "북마크 삭제", "삭제할 북마크를 선택하세요.")
            return
        try:
            toc = simple_toc_for_rebuild(doc.doc)
            if not (0 <= index < len(toc)):
                raise IndexError("선택한 북마크 인덱스가 유효하지 않습니다.")
            level = int(toc[index][0])
            end = index + 1
            while end < len(toc) and int(toc[end][0]) > level:
                end += 1
            count = end - index
            title = "북마크 삭제"
            prompt = f"선택한 북마크와 하위 {count-1}개를 삭제할까요?" if count > 1 else "선택한 북마크를 삭제할까요?"
            if QMessageBox.question(self, title, prompt, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            del toc[index:end]
            with structure_edit_transaction(self):
                doc.doc.set_toc(toc)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
        except Exception as exc:
            logging.exception("delete bookmark failed: %s", exc)
            QMessageBox.critical(self, "북마크 삭제 실패", str(exc))

    # ------------------------------------------------------------------
    # Comment panel
    # ------------------------------------------------------------------
    def export_comments_csv(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "comments_panel", None)
        if doc is None or panel is None:
            return
        rows = panel.all_comments()
        if not rows:
            QMessageBox.information(self, "주석 CSV 저장", "저장할 주석이 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "주석 CSV 저장", f"{doc.path.stem}_comments.csv", "CSV 파일 (*.csv)")
        if not out:
            return
        created = False
        try:
            with Path(out).open("x", encoding="utf-8-sig", newline="") as file:
                created = True
                writer = csv.writer(file)
                writer.writerow(["page", "type", "author", "content", "xref"])
                for row in rows:
                    if int(row.get("page_index", -1)) < 0:
                        continue
                    writer.writerow([int(row.get("page_index", 0)) + 1, row.get("type", ""), row.get("author", ""), row.get("content", ""), row.get("xref", "")])
            QMessageBox.information(self, "주석 CSV 저장", f"저장 완료:\n{out}")
        except FileExistsError:
            QMessageBox.warning(self, "주석 CSV 저장 중단", "기존 파일을 덮어쓰지 않습니다. 다른 이름을 선택하세요.")
        except Exception as exc:
            if created:
                try: Path(out).unlink()
                except OSError: pass
            logging.exception("export comments failed: %s", exc)
            QMessageBox.critical(self, "주석 CSV 저장 실패", str(exc))

    def delete_selected_comment(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "comments_panel", None)
        if doc is None or panel is None:
            return
        data = panel.selected_comment()
        if not data:
            QMessageBox.information(self, "주석 삭제", "삭제할 주석을 선택하세요.")
            return
        page_index = int(data.get("page_index", -1)); xref = int(data.get("xref", 0) or 0)
        if not (0 <= page_index < doc.doc.page_count) or xref <= 0:
            QMessageBox.warning(self, "주석 삭제", "선택한 주석 정보를 확인할 수 없습니다.")
            return
        if QMessageBox.question(self, "주석 삭제", f"{page_index+1}쪽의 선택한 주석을 삭제할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            page = doc.doc.load_page(page_index)
            target = next((a for a in (page.annots() or ()) if int(a.xref) == xref), None)
            if target is None:
                raise RuntimeError("선택한 주석을 PDF 페이지에서 찾지 못했습니다. 목록을 새로고침하세요.")
            with structure_edit_transaction(self):
                page.delete_annot(target)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="comments")
            self.render_current_page(immediate=True)
        except Exception as exc:
            logging.exception("delete comment failed: %s", exc)
            QMessageBox.critical(self, "주석 삭제 실패", str(exc))

    # ------------------------------------------------------------------
    # Attachment panel
    # ------------------------------------------------------------------
    def save_selected_attachment(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "attachments_panel", None)
        if doc is None or panel is None:
            return
        index = panel.selected_attachment_index()
        if index is None:
            QMessageBox.information(self, "첨부파일 저장", "저장할 첨부파일을 선택하세요.")
            return
        try:
            info = doc.doc.embfile_info(index) or {}
            name = safe_attachment_basename(str(info.get("filename") or info.get("name") or ""), index)
            data = doc.doc.embfile_get(index)
            out, _ = QFileDialog.getSaveFileName(self, "첨부파일 저장", name, "모든 파일 (*.*)")
            if not out:
                return
            write_new_attachment_file(Path(out), data)
            QMessageBox.information(self, "첨부파일 저장", f"저장 완료:\n{out}")
        except FileExistsError:
            QMessageBox.warning(self, "첨부파일 저장 중단", "기존 파일을 덮어쓰지 않습니다. 다른 파일명을 선택하세요.")
        except Exception as exc:
            logging.exception("save attachment failed: %s", exc)
            QMessageBox.critical(self, "첨부파일 저장 실패", str(exc))
