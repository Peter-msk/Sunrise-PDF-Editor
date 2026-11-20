from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *

class InsertSelectionMoveMixin:
    """Split section for InsertOpsMixin: selection_move."""

    def _annot_subject(self, annot) -> str:
        try:
            info = annot.info or {}
            return str(info.get("subject") or "")
        except Exception:
            return ""

    def _is_table_subject(self, subject: str) -> bool:
        return subject.startswith("PDFEditorTable:")

    def _is_editor_owned_annot(self, annot) -> bool:
        """Return True only for objects created by Sunrise PDF Editor.

        Original PDFs can contain FreeText/Text/Stamp annotations that visually
        look like normal PDF text.  The move/delete tool must never treat those
        existing annotations as editor-created insert objects, otherwise moving
        an inserted object can appear to make original PDF text disappear.
        """
        try:
            info = annot.info or {}
            subject = str(info.get("subject") or "")
            title = str(info.get("title") or "")
            if self._is_table_subject(subject):
                return True
            if subject.startswith("PDFEditor") or subject.startswith("SunrisePDFEditor"):
                return True
            if title in {"PDFEditor", APP_NAME, "Sunrise PDF Editor"}:
                return True
        except Exception:
            pass
        return False

    def _insert_kind_label(self, subject: str, annot_type: str) -> str:
        value = str(subject or "")
        mapping = {
            "Text": "텍스트",
            "Note": "주석",
            "Stamp": "스탬프",
            "Watermark": "워터마크",
        }
        if value.startswith("SunrisePDFEditorInsert:"):
            parts = value.split(":", 2)
            if len(parts) >= 2:
                return mapping.get(parts[1], parts[1])
        return {
            "FreeText": "텍스트",
            "Text": "주석",
            "Stamp": "스탬프",
            "Square": "도형",
            "Line": "선",
            "Circle": "원",
        }.get(str(annot_type or ""), str(annot_type or "항목"))

    def _annotations_for_subject(self, page: fitz.Page, subject: str):
        result = []
        annot = page.first_annot
        while annot is not None:
            if self._annot_subject(annot) == subject:
                result.append(annot)
            annot = annot.next
        return result

    def _group_rect(self, annots) -> Optional[fitz.Rect]:
        group_rect = None
        for annot in annots:
            rect = fitz.Rect(annot.rect)
            if group_rect is None: group_rect = rect
            else: group_rect |= rect
        return group_rect

    def _insert_items_on_current_page(self) -> list[InsertItemRef]:
        doc = self.active_doc()
        if doc is None:
            return []
        page = doc.doc.load_page(doc.current_page)
        result: list[InsertItemRef] = []
        annot = page.first_annot
        order = 1
        seen_table_subjects: set[str] = set()

        while annot is not None:
            annot_type = annot.type[1] if annot.type else ""
            subject = self._annot_subject(annot)

            if self._is_table_subject(subject):
                if subject not in seen_table_subjects:
                    self._load_table_model(page, subject)
                    table_annots = self._annotations_for_subject(page, subject)
                    group_rect = self._group_rect(table_annots) or fitz.Rect(annot.rect)
                    result.append(InsertItemRef(page_index=doc.current_page, xref=annot.xref, label=f"{order}. 표 / x={group_rect.x0:.1f}, y={group_rect.y0:.1f}", rect=group_rect))
                    seen_table_subjects.add(subject)
                    order += 1
            elif annot_type in MOVABLE_ANNOT_TYPES and self._is_editor_owned_annot(annot):
                content = ""
                try: content = (annot.info or {}).get("content") or ""
                except Exception: content = ""
                label_text = content.strip() if content else annot_type
                if len(label_text) > 70:
                    label_text = label_text[:70] + "..."
                kind_label = self._insert_kind_label(subject, annot_type)
                result.append(InsertItemRef(
                    page_index=doc.current_page, xref=annot.xref,
                    label=f"{order}. {kind_label} / {label_text} / x={annot.rect.x0:.1f}, y={annot.rect.y0:.1f}",
                    rect=fitz.Rect(annot.rect),
                ))
                order += 1

            annot = annot.next
        return result

    def _capture_table_annotation_data(self, page: fitz.Page, subject: str) -> list[dict]:
        data: list[dict] = []
        for annot in self._annotations_for_subject(page, subject):
            annot_type = annot.type[1] if annot.type else ""
            info = annot.info or {}

            meta = self._vector_text_meta(annot) if annot_type == "FreeText" else {}
            item = {
                "type": annot_type,
                "rect": fitz.Rect(annot.rect),
                "content": str(info.get("content") or ""),
                "fontsize": float(meta.get("font_size") or 9.0),
                "font_family": str(meta.get("font_family") or "Malgun Gothic"),
                "text_color": tuple(meta.get("text_color") or (0, 0, 0)),
                "align": int(meta.get("align") if meta.get("align") is not None else 1),
                "opacity": float(meta.get("opacity") if meta.get("opacity") is not None else 1.0),
                "rotate": int(meta.get("rotate") or 0),
            }

            if annot_type == "Line":
                vertices = getattr(annot, "vertices", None) or []
                if len(vertices) >= 2:
                    item["p1"] = fitz.Point(vertices[0])
                    item["p2"] = fitz.Point(vertices[1])

            data.append(item)
        return data

    def _recreate_table_annotations(self, page: fitz.Page, subject: str, captured: list[dict], dx: float, dy: float) -> fitz.Rect | None:
        for annot in list(self._annotations_for_subject(page, subject)):
            try: page.delete_annot(annot)
            except Exception: pass

        moved_rect = None
        for item in captured:
            annot_type = item.get("type")
            rect = fitz.Rect(item["rect"])

            if annot_type == "Square":
                new_rect = fitz.Rect(rect.x0 + dx, rect.y0 + dy, rect.x1 + dx, rect.y1 + dy)
                new_annot = page.add_rect_annot(new_rect)
                new_annot.set_info(title="PDFEditor", subject=subject)
                new_annot.set_colors(stroke=(0, 0, 0), fill=None)
                try: new_annot.set_opacity(1.0)
                except Exception: pass
                new_annot.set_border(width=0.7)
                new_annot.update()
                moved_rect = new_rect if moved_rect is None else (moved_rect | new_rect)

            elif annot_type == "Line":
                p1 = item.get("p1")
                p2 = item.get("p2")
                if p1 is None or p2 is None: continue
                new_p1 = fitz.Point(p1.x + dx, p1.y + dy)
                new_p2 = fitz.Point(p2.x + dx, p2.y + dy)
                new_annot = page.add_line_annot(new_p1, new_p2)
                new_annot.set_info(title="PDFEditor", subject=subject)
                new_annot.set_colors(stroke=(0, 0, 0), fill=None)
                try: new_annot.set_opacity(1.0)
                except Exception: pass
                new_annot.set_border(width=0.7)
                new_annot.update()
                line_rect = fitz.Rect(min(new_p1.x, new_p2.x), min(new_p1.y, new_p2.y), max(new_p1.x, new_p2.x), max(new_p1.y, new_p2.y))
                line_rect.x0 -= 1; line_rect.y0 -= 1; line_rect.x1 += 1; line_rect.y1 += 1
                moved_rect = line_rect if moved_rect is None else (moved_rect | line_rect)

            elif annot_type == "FreeText":
                new_rect = fitz.Rect(rect.x0 + dx, rect.y0 + dy, rect.x1 + dx, rect.y1 + dy)
                content = item.get("content") or ""
                self._add_freetext_annotation(
                    page, new_rect, content, font_size=float(item.get("fontsize") or 9.0),
                    text_color=tuple(item.get("text_color") or (0, 0, 0)),
                    align=int(item.get("align") if item.get("align") is not None else 1),
                    fill_color=None, opacity=float(item.get("opacity") or 1.0),
                    font_family=str(item.get("font_family") or "Malgun Gothic"),
                    subject=subject, title="PDFEditor", rotate=int(item.get("rotate") or 0),
                )
                moved_rect = new_rect if moved_rect is None else (moved_rect | new_rect)

        self._refresh_vector_text_appearances(page)
        return moved_rect

    def _set_insert_move_mode(self, enabled: bool) -> None:
        if enabled:
            # Install the application-level arrow-key filter before focus can be
            # captured by the PDF scroll area.
            self._ensure_insert_keyboard_move_runtime()
        if not enabled and getattr(self, "_insert_keyboard_move_state", None) is not None:
            self._finish_insert_keyboard_move_session()
        self._insert_move_mode = enabled
        self._drag_annot = None
        if hasattr(self.viewer.page_label, "set_insert_keyboard_move_enabled"):
            self.viewer.page_label.set_insert_keyboard_move_enabled(enabled)
        if enabled:
            if hasattr(self, "_clear_selected_insert_item"):
                self._clear_selected_insert_item()
            else:
                self._selected_insert_highlight = None
                self._selected_insert_item = None
            self.viewer.page_label.setCursor(Qt.CursorShape.OpenHandCursor)
            self.viewer.page_label.setFocus(Qt.FocusReason.OtherFocusReason)
            self.statusBar().showMessage(
                "삽입 항목 이동 모드 ON: 항목을 클릭한 뒤 마우스로 드래그하거나 방향키로 부드럽게 이동하세요. "
                "Alt=0.25pt, Shift=8pt",
                15000,
            )
        else:
            self.viewer.page_label.unsetCursor()
            if hasattr(self, "_clear_selected_insert_item"):
                self._clear_selected_insert_item()
            else:
                self._selected_insert_highlight = None
            self.statusBar().showMessage("삽입 항목 이동 모드 OFF", 5000)
        self.move_insert_item_action.blockSignals(True)
        self.move_insert_item_action.setChecked(enabled)
        self.move_insert_item_action.blockSignals(False)
        self.render_current_page(immediate=True)

    def move_insert_item(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        if self._insert_move_mode:
            self._set_insert_move_mode(False)
            return
        items = self._insert_items_on_current_page()
        if not items:
            self.move_insert_item_action.setChecked(False)
            QMessageBox.information(self, "삽입 항목 이동", "현재 페이지에 이동 가능한 텍스트/주석/스탬프/도형/표 항목이 없습니다.")
            return
        self._set_insert_move_mode(True)

