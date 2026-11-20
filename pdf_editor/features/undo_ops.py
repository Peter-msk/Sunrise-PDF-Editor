from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *


class UndoOpsMixin:
    def _snapshot_table_models_for_active_doc(self, doc: PdfWorkDocument) -> dict[str, dict]:
        """Return a deep copy of table models that belong to the active PDF document."""
        doc_id = id(doc)
        copied: dict[str, dict] = {}
        for subject, model in self._table_models.items():
            try:
                if model.get("doc_id") != doc_id:
                    continue
                clone = copy.deepcopy(model)
                if "display_rect" in clone:
                    clone["display_rect"] = fitz.Rect(clone["display_rect"])
                copied[subject] = clone
            except Exception:
                continue
        return copied


    def _restore_table_models_for_active_doc(self, doc: PdfWorkDocument, models: dict[str, dict]) -> None:
        """Replace table models for the active document with a snapshot copy."""
        doc_id = id(doc)
        for subject in list(self._table_models.keys()):
            try:
                if self._table_models[subject].get("doc_id") == doc_id:
                    self._table_models.pop(subject, None)
            except Exception:
                self._table_models.pop(subject, None)
        for subject, model in (models or {}).items():
            clone = copy.deepcopy(model)
            clone["doc_id"] = doc_id
            if "display_rect" in clone:
                clone["display_rect"] = fitz.Rect(clone["display_rect"])
            self._table_models[subject] = clone


    def _snapshot_size(self, snap) -> int:
        try:
            if isinstance(snap, (bytes, bytearray)):
                return len(snap)
            return int(snap.get("snapshot_size", len(snap.get("pdf_bytes", b""))))
        except Exception:
            return 0


    def _stack_total_bytes(self, stack: list) -> int:
        return sum(self._snapshot_size(snap) for snap in stack)


    def _trim_stack(self, stack: list) -> None:
        while len(stack) > MAX_UNDO_COUNT:
            stack.pop(0)
        while stack and self._stack_total_bytes(stack) > MAX_UNDO_TOTAL_BYTES:
            stack.pop(0)


    def _make_snapshot_for_doc(self, doc: PdfWorkDocument) -> dict | None:
        try:
            # Undo capture runs on the UI thread. Deflating a PDF containing
            # embedded Korean vector fonts can block the first arrow-key move
            # for several seconds. Compact unreachable objects but keep streams
            # uncompressed here; final save/export performs normal compression.
            pdf_bytes = doc.doc.tobytes(garbage=1, deflate=False)
            snapshot_size = len(pdf_bytes)
            if snapshot_size > MAX_SINGLE_SNAPSHOT_BYTES:
                logging.warning("PDF snapshot skipped: %s bytes for %s", snapshot_size, doc.file_name)
                return None
            return {
                "pdf_bytes": pdf_bytes,
                "snapshot_size": snapshot_size,
                "table_models": self._snapshot_table_models_for_active_doc(doc),
                "current_page": int(doc.current_page),
                "pages_per_view": int(doc.pages_per_view),
                "zoom": float(doc.zoom),
                "fit_width": bool(doc.fit_width),
                "fit_page": bool(doc.fit_page),
            }
        except Exception as exc:
            logging.exception("Snapshot capture failed: %s", exc)
            return None


    def save_snapshot(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        snapshot = self._make_snapshot_for_doc(doc)
        if snapshot is None:
            self.statusBar().showMessage("대용량 PDF라 Undo/Redo 스냅샷을 생략했습니다.", 8000)
            return
        doc.undo_stack.append(snapshot)
        # 새 편집이 시작되면 이전 Redo 경로는 더 이상 유효하지 않다.
        if hasattr(doc, "redo_stack"):
            doc.redo_stack.clear()
        self._trim_stack(doc.undo_stack)
        self._update_actions()


    def record_history_state(self, label: str) -> int | None:
        """Record the current document state for the left History panel.

        This is intentionally separated from undo_stack.  The visible history
        behaves like Photoshop: clicking an older state restores that state and
        hides newer states.  If the user edits after restoring an older state,
        newer hidden states are discarded and a new branch starts.
        """
        doc = self.active_doc()
        if doc is None:
            return None
        snapshot = self._make_snapshot_for_doc(doc)
        if snapshot is None:
            return None
        states = getattr(doc, "history_states", None)
        if states is None:
            doc.history_states = []
            states = doc.history_states
        cursor = int(getattr(doc, "history_cursor", len(states) - 1))
        if cursor < len(states) - 1:
            del states[cursor + 1:]
        snapshot["history_text"] = str(label)
        snapshot["history_stamp"] = datetime.now().strftime("%H:%M:%S")
        states.append(snapshot)
        while len(states) > MAX_UNDO_COUNT:
            states.pop(0)
        doc.history_cursor = len(states) - 1
        return doc.history_cursor


    def refresh_history_panel_from_doc(self) -> None:
        try:
            doc = self.active_doc()
            panel = getattr(self, "history_panel", None)
            if doc is None or panel is None:
                return
            states = getattr(doc, "history_states", [])
            cursor = int(getattr(doc, "history_cursor", len(states) - 1))
            if hasattr(panel, "populate_from_states"):
                panel.populate_from_states(states, cursor)
        except Exception:
            logging.exception("history panel refresh failed")


    def restore_history_state(self, state_index: int) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        states = getattr(doc, "history_states", [])
        if not states or not (0 <= int(state_index) < len(states)):
            return
        try:
            state_index = int(state_index)
            current = self._make_snapshot_for_doc(doc)

            # Build Undo/Redo stacks around the selected visible history point.
            doc.undo_stack = list(states[:state_index])
            newer = list(states[state_index + 1:])
            doc.redo_stack = list(reversed(newer))
            if current is not None and state_index == len(states) - 1:
                doc.redo_stack.clear()

            doc.history_cursor = state_index
            self._restore_snapshot_state(doc, states[state_index])
            self.refresh_history_panel_from_doc()
            self._after_history_restore(f"작업이력 복원: {states[state_index].get('history_text', '')}")
        except Exception as exc:
            QMessageBox.critical(self, "작업이력 복원 실패", str(exc))


    def _restore_snapshot_state(self, doc: PdfWorkDocument, snapshot) -> None:
        if isinstance(snapshot, (bytes, bytearray)):
            state_bytes = bytes(snapshot)
            table_models = {}
            current_page = doc.current_page
            pages_per_view = doc.pages_per_view
            zoom = doc.zoom
            fit_width = doc.fit_width
            fit_page = doc.fit_page
        else:
            state_bytes = snapshot["pdf_bytes"]
            table_models = snapshot.get("table_models") or {}
            current_page = int(snapshot.get("current_page", doc.current_page))
            pages_per_view = int(snapshot.get("pages_per_view", doc.pages_per_view))
            zoom = float(snapshot.get("zoom", doc.zoom))
            fit_width = bool(snapshot.get("fit_width", doc.fit_width))
            fit_page = bool(snapshot.get("fit_page", doc.fit_page))

        old_doc = doc.doc
        doc.doc = fitz.open("pdf", state_bytes)
        try:
            old_doc.close()
        except Exception:
            pass

        doc.current_page = max(0, min(current_page, max(0, doc.page_count - 1)))
        doc.pages_per_view = max(1, min(pages_per_view, max(1, doc.page_count)))
        doc.zoom = max(0.1, min(8.0, zoom))
        doc.fit_width = fit_width
        doc.fit_page = fit_page
        self._restore_table_models_for_active_doc(doc, table_models)

        self._selected_insert_highlight = None
        self._drag_annot = None
        self._insert_move_mode = False
        try:
            self.viewer.page_label.unsetCursor()
            self.move_insert_item_action.blockSignals(True)
            self.move_insert_item_action.setChecked(False)
            self.move_insert_item_action.blockSignals(False)
        except Exception:
            pass


    def _after_history_restore(self, message: str) -> None:
        self._set_dirty(True)
        self.refresh_left_panels()
        self.render_current_page(immediate=True)
        self.statusBar().showMessage(message, 4000)
        self.refresh_history_panel_from_doc()
        self._update_actions()


    def undo(self) -> None:
        doc = self.active_doc()
        if doc is None or not doc.undo_stack:
            return
        try:
            current = self._make_snapshot_for_doc(doc)
            snapshot = doc.undo_stack.pop()
            if current is not None:
                doc.redo_stack.append(current)
                self._trim_stack(doc.redo_stack)
            if hasattr(doc, "history_cursor"):
                doc.history_cursor = max(-1, int(getattr(doc, "history_cursor", -1)) - 1)
            self._restore_snapshot_state(doc, snapshot)
            self._after_history_restore("실행 취소(Undo) 완료")
        except Exception as exc:
            QMessageBox.critical(self, "실행 취소 실패", str(exc))


    def redo(self) -> None:
        doc = self.active_doc()
        if doc is None or not getattr(doc, "redo_stack", []):
            return
        try:
            current = self._make_snapshot_for_doc(doc)
            snapshot = doc.redo_stack.pop()
            if current is not None:
                doc.undo_stack.append(current)
                self._trim_stack(doc.undo_stack)
            if hasattr(doc, "history_cursor"):
                doc.history_cursor = min(len(getattr(doc, "history_states", [])) - 1, int(getattr(doc, "history_cursor", -1)) + 1)
            self._restore_snapshot_state(doc, snapshot)
            self._after_history_restore("다시 실행(Redo) 완료")
        except Exception as exc:
            QMessageBox.critical(self, "다시 실행 실패", str(exc))


    def restore_last_snapshot_for_safety(self, message: str = "작업 안전 복원") -> bool:
        """Rollback the last snapshot without pushing a redo entry.

        Used by annotation/table safety checks when a supposedly annotation-only
        operation unexpectedly changes original page text content.
        """
        doc = self.active_doc()
        if doc is None or not doc.undo_stack:
            return False
        try:
            snapshot = doc.undo_stack.pop()
            self._restore_snapshot_state(doc, snapshot)
            self._after_history_restore(message)
            return True
        except Exception:
            logging.exception("safety restore failed")
            return False
