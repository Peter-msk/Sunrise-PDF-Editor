from __future__ import annotations

from ...common import *


class InsertSelectionStateMixin:
    """Selection ownership and contextual UI for editor-created objects."""

    def _set_selected_insert_item(
        self,
        page_index: int,
        xref: int,
        subject: str,
        rect: fitz.Rect,
    ) -> None:
        doc = self.active_doc()
        if doc is None:
            self._selected_insert_item = None
            return
        self._selected_insert_item = {
            "doc_id": id(doc),
            "page_index": int(page_index),
            "xref": int(xref),
            "subject": str(subject or ""),
            "rect": fitz.Rect(rect),
        }
        self._selected_insert_highlight = {
            "doc_id": id(doc),
            "page_index": int(page_index),
            "rect": fitz.Rect(rect),
        }
        try:
            self.viewer.page_label.setFocus(Qt.FocusReason.OtherFocusReason)
        except Exception:
            pass
        palette = getattr(self, "context_tool_palette", None)
        if palette is not None and hasattr(palette, "show_near_viewer"):
            try:
                palette.show_near_viewer(getattr(self, "viewer", None))
            except Exception:
                pass

    def _clear_selected_insert_item(self) -> None:
        self._selected_insert_item = None
        self._selected_insert_highlight = None
        if hasattr(self, "_insert_keyboard_pressed_keys"):
            self._insert_keyboard_pressed_keys.clear()
            self._insert_keyboard_key_started.clear()
        if hasattr(self, "_insert_keyboard_move_timer"):
            self._insert_keyboard_move_timer.stop()
        if hasattr(self, "_insert_keyboard_finalize_timer"):
            self._insert_keyboard_finalize_timer.stop()
        self._insert_keyboard_move_state = None
        palette = getattr(self, "context_tool_palette", None)
        if palette is not None and hasattr(palette, "hide_palette"):
            try:
                palette.hide_palette()
            except Exception:
                pass

    def _selected_insert_item_is_valid(self) -> bool:
        selected = getattr(self, "_selected_insert_item", None)
        doc = self.active_doc()
        if not selected or doc is None or selected.get("doc_id") != id(doc):
            return False
        page_index = int(selected.get("page_index", -1))
        if page_index < 0 or page_index >= doc.page_count:
            return False
        subject = str(selected.get("subject") or "")
        try:
            page = doc.doc.load_page(page_index)
            if self._is_table_subject(subject):
                return bool(self._annotations_for_subject(page, subject))
            annot = page.load_annot(int(selected.get("xref", 0)))
            return bool(annot is not None and self._is_editor_owned_annot(annot))
        except Exception:
            return False



__all__ = ["InsertSelectionStateMixin"]
