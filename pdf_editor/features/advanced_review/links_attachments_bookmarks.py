from __future__ import annotations

from ...common import *
from ...diagnostics.runtime_health import collect_runtime_health, format_runtime_health_report
from ...widgets import *
from ...dialogs import *

from ..document_structure_transaction import (
    structure_edit_transaction, simple_toc_for_rebuild,
    write_new_attachment_file, safe_attachment_basename,
)


class AdvancedReviewLinksAttachmentsBookmarksMixin:
    """Split section for AdvancedReviewOpsMixin: links_attachments_bookmarks."""

    def export_links_csv(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "link_panel", None)
        if doc is None or panel is None:
            return
        rows = panel.all_links()
        if not rows:
            QMessageBox.information(self, "링크 CSV 저장", "저장할 링크가 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "링크 CSV 저장", f"{doc.path.stem}_links.csv", "CSV 파일 (*.csv)")
        if not out:
            return
        created = False
        try:
            with Path(out).open("x", encoding="utf-8-sig", newline="") as file:
                created = True
                writer = csv.writer(file)
                writer.writerow(["page", "type", "target", "rect"])
                for row in rows:
                    writer.writerow([int(row.get("page_index", 0)) + 1, row.get("type", ""), row.get("target", ""), row.get("rect", "")])
            QMessageBox.information(self, "링크 CSV 저장", f"저장 완료:\n{out}")
        except FileExistsError:
            QMessageBox.warning(self, "링크 CSV 저장 중단", "기존 파일을 덮어쓰지 않습니다. 다른 이름을 선택하세요.")
        except Exception as exc:
            if created:
                try: Path(out).unlink()
                except OSError: pass
            QMessageBox.critical(self, "링크 CSV 저장 실패", str(exc))

    def delete_selected_link(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "link_panel", None)
        if doc is None or panel is None:
            return
        data = panel.selected_link()
        if not data:
            QMessageBox.information(self, "링크 제거", "제거할 링크를 선택하세요.")
            return
        page_index = int(data.get("page_index", -1)); raw = data.get("raw")
        if not (0 <= page_index < doc.doc.page_count) or not isinstance(raw, dict) or not int(raw.get("xref") or 0):
            QMessageBox.warning(self, "링크 제거", "선택한 링크 정보를 확인할 수 없습니다.")
            return
        if QMessageBox.question(self, "링크 제거", f"{page_index + 1}쪽의 선택한 링크를 제거할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            page = doc.doc.load_page(page_index)
            xref = int(raw["xref"])
            existing = next((link for link in page.get_links() if int(link.get("xref") or 0) == xref), None)
            if existing is None or int(existing.get("kind") or 0) != int(raw.get("kind") or 0):
                raise RuntimeError("선택한 링크가 현재 PDF와 일치하지 않습니다. 목록을 새로고침하세요.")
            with structure_edit_transaction(self):
                page.delete_link(existing)
                if any(int(l.get("xref") or 0) == xref for l in page.get_links()):
                    raise RuntimeError("링크가 실제로 삭제되지 않았습니다.")
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="links")
            self.render_current_page(immediate=True)
            self.add_history("선택 링크 제거")
        except Exception as exc:
            QMessageBox.critical(self, "링크 제거 실패", str(exc))

    def save_all_attachments(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        try:
            count = int(doc.doc.embfile_count())
            if count <= 0:
                QMessageBox.information(self, "첨부파일 일괄 저장", "내장 첨부파일이 없습니다.")
                return
            folder = QFileDialog.getExistingDirectory(self, "첨부파일 저장 폴더 선택")
            if not folder:
                return
            out_dir = Path(folder)
            out_dir.mkdir(parents=True, exist_ok=True)
            saved = 0
            used_names: set[str] = set()
            for idx in range(count):
                info = doc.doc.embfile_info(idx) or {}
                name = safe_attachment_basename(str(info.get("filename") or info.get("name") or ""), idx)
                data = doc.doc.embfile_get(idx)
                stem = Path(name).stem or f"embedded_{idx + 1}"
                suffix = Path(name).suffix
                candidate = name
                serial = 2
                while True:
                    if candidate.casefold() in used_names:
                        candidate = f"{stem}_{serial}{suffix}"; serial += 1
                        continue
                    try:
                        write_new_attachment_file(out_dir / candidate, data)
                        break
                    except FileExistsError:
                        candidate = f"{stem}_{serial}{suffix}"; serial += 1
                used_names.add(candidate.casefold())
                saved += 1
            QMessageBox.information(self, "첨부파일 일괄 저장", f"{saved}개 파일 저장 완료:\n{folder}")
            self.add_history(f"첨부파일 일괄 저장: {saved}개")
        except Exception as exc:
            QMessageBox.critical(self, "첨부파일 일괄 저장 실패", f"{exc}\n완료된 파일은 유지됩니다. 미완료 파일만 다시 저장하세요.")

    def add_file_attachment(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "PDF에 첨부할 파일 선택", "", "모든 파일 (*.*)")
        if not file_path:
            return
        path = Path(file_path)
        desc, ok = QInputDialog.getText(self, "첨부파일 설명", "설명", text="Sunrise PDF Editor 첨부파일")
        if not ok:
            return
        try:
            data = path.read_bytes()
            if path.name in (doc.doc.embfile_names() or []):
                raise RuntimeError("같은 이름의 내장 첨부파일이 이미 존재합니다.")
            with structure_edit_transaction(self):
                try:
                    doc.doc.embfile_add(path.name, data, filename=path.name, desc=desc)
                except TypeError:
                    doc.doc.embfile_add(path.name, data)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="attachments")
            self.add_history(f"첨부파일 추가: {path.name}")
        except Exception as exc:
            QMessageBox.critical(self, "첨부파일 추가 실패", str(exc))

    def delete_selected_attachment(self) -> None:
        doc = self.active_doc(); panel = getattr(self, "attachments_panel", None)
        if doc is None or panel is None:
            return
        idx = panel.selected_attachment_index()
        if idx is None:
            QMessageBox.information(self, "첨부파일 삭제", "삭제할 첨부파일을 선택하세요.")
            return
        if QMessageBox.question(self, "첨부파일 삭제", "선택한 첨부파일을 삭제할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            # Do not guess a different attachment identifier after a failure.
            names_before = list(doc.doc.embfile_names())
            if not (0 <= idx < len(names_before)):
                raise RuntimeError("선택한 첨부파일이 현재 문서에 없습니다.")
            name = names_before[idx]
            expected = names_before[:idx] + names_before[idx + 1:]
            with structure_edit_transaction(self):
                doc.doc.embfile_del(name)
                # Some PyMuPDF versions remove a wrong neighbouring item for
                # embedded-file indices; verify the complete remaining list.
                if list(doc.doc.embfile_names()) != expected:
                    raise RuntimeError("첨부파일 엔진이 선택한 파일과 다른 항목을 삭제하여 변경을 복원했습니다.")
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="attachments")
            self.add_history("첨부파일 삭제")
        except Exception as exc:
            QMessageBox.critical(self, "첨부파일 삭제 실패", str(exc))

    def _selected_toc(self) -> tuple[list[list], int] | None:
        doc = self.active_doc(); panel = getattr(self, "bookmark_panel", None)
        if doc is None or panel is None:
            return None
        idx = panel.selected_toc_index()
        if idx is None:
            QMessageBox.information(self, "북마크", "북마크를 선택하세요.")
            return None
        toc = doc.doc.get_toc(simple=True) or []
        if not (0 <= idx < len(toc)):
            return None
        return toc, idx

    def move_selected_bookmark_up(self) -> None:
        self._move_selected_bookmark(-1)

    def move_selected_bookmark_down(self) -> None:
        self._move_selected_bookmark(1)

    def _move_selected_bookmark(self, delta: int) -> None:
        doc = self.active_doc(); selected = self._selected_toc()
        if doc is None or selected is None:
            return
        _, idx = selected
        try:
            toc = simple_toc_for_rebuild(doc.doc)
            # Flat outlines can be reordered without severing nested branches.
            if any(int(row[0]) != 1 for row in toc):
                raise RuntimeError("하위 북마크를 포함한 목차의 순서 변경은 계층 손실 방지를 위해 제한합니다.")
            new_idx = idx + delta
            if not (0 <= new_idx < len(toc)):
                return
            toc[idx], toc[new_idx] = toc[new_idx], toc[idx]
            with structure_edit_transaction(self):
                doc.doc.set_toc(toc)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
            self.add_history("북마크 순서 변경")
        except Exception as exc:
            QMessageBox.critical(self, "북마크 이동 실패", str(exc))

    def indent_selected_bookmark(self) -> None:
        self._change_selected_bookmark_level(1)

    def outdent_selected_bookmark(self) -> None:
        self._change_selected_bookmark_level(-1)

    def _change_selected_bookmark_level(self, delta: int) -> None:
        doc = self.active_doc(); selected = self._selected_toc()
        if doc is None or selected is None:
            return
        _, idx = selected
        try:
            toc = simple_toc_for_rebuild(doc.doc)
            if not (0 <= idx < len(toc)):
                raise RuntimeError("선택한 북마크를 찾을 수 없습니다.")
            old_level = int(toc[idx][0]); level = max(1, min(8, old_level + delta))
            if idx == 0:
                level = 1
            if level == old_level:
                return
            if level > 1 and (idx == 0 or int(toc[idx - 1][0]) < level - 1):
                raise RuntimeError("상위 북마크 없이 하위 단계로 이동할 수 없습니다.")
            if idx + 1 < len(toc) and int(toc[idx + 1][0]) > level + 1:
                raise RuntimeError("하위 북마크 계층이 유효하지 않아 단계를 변경할 수 없습니다.")
            toc[idx][0] = level
            with structure_edit_transaction(self):
                doc.doc.set_toc(toc)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
            self.add_history("북마크 계층 변경")
        except Exception as exc:
            QMessageBox.critical(self, "북마크 계층 변경 실패", str(exc))

    def auto_bookmarks_from_headings(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        prefixes, ok = QInputDialog.getText(self, "목차형 북마크 자동 생성", "제목으로 인식할 줄 시작 패턴(쉼표 구분)", text="1.,2.,3.,4.,Ⅰ,Ⅱ,Ⅲ,제1,제2,제3")
        if not ok:
            return
        markers = [x.strip() for x in prefixes.split(",") if x.strip()]
        if not markers:
            return
        try:
            toc = simple_toc_for_rebuild(doc.doc)
            added = 0
            existing = {(int(row[2]), str(row[1]).strip()) for row in toc}
            for page_index in range(doc.page_count):
                text = doc.doc.load_page(page_index).get_text("text") or ""
                for line in text.splitlines()[:35]:
                    title = line.strip()
                    key = (page_index + 1, title)
                    if 4 <= len(title) <= 80 and any(title.startswith(m) for m in markers):
                        if key not in existing:
                            toc.append([1, title, page_index + 1]); added += 1; existing.add(key)
                        break
            if added <= 0:
                QMessageBox.information(self, "목차형 북마크 자동 생성", "추가할 제목 후보를 찾지 못했습니다.")
                return
            with structure_edit_transaction(self):
                doc.doc.set_toc(toc)
                self._set_dirty(True)
            self.refresh_navigation_panels(force=True, key="bookmarks")
            self.add_history(f"북마크 자동 생성: {added}개")
            QMessageBox.information(self, "목차형 북마크 자동 생성", f"북마크 {added}개를 추가했습니다. 저장해야 PDF에 반영됩니다.")
        except Exception as exc:
            QMessageBox.critical(self, "목차형 북마크 자동 생성 실패", str(exc))

