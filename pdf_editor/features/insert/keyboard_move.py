from __future__ import annotations
from ...common import *
from .selection_state import InsertSelectionStateMixin
from .edit_transaction import (
    begin_insert_edit_transaction, rollback_insert_edit_transaction,
    discard_empty_insert_edit_transaction,
)


class _InsertMoveEventFilter(QObject):
    """Capture arrow keys before scroll areas consume them."""

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.owner = owner

    def _focus_uses_arrows(self) -> bool:
        focus = QApplication.focusWidget()
        if focus is None:
            return False
        return isinstance(
            focus,
            (QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTableWidget),
        )

    def eventFilter(self, watched, event):  # type: ignore[override]
        owner = self.owner
        if not bool(getattr(owner, "_insert_move_mode", False)):
            return False
        if not owner._selected_insert_item_is_valid():
            return False
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return False
        event_type = event.type()
        if event_type not in {QEvent.Type.KeyPress, QEvent.Type.KeyRelease}:
            return False
        key = int(event.key())
        if key not in owner._INSERT_ARROW_KEYS or self._focus_uses_arrows():
            return False
        modifiers = int(event.modifiers().value)
        if event_type == QEvent.Type.KeyPress:
            owner.on_preview_key_press(key, modifiers, bool(event.isAutoRepeat()))
        else:
            owner.on_preview_key_release(key, modifiers, bool(event.isAutoRepeat()))
        event.accept()
        return True

class InsertKeyboardMoveMixin(InsertSelectionStateMixin):
    """Keyboard nudge / smooth held-key movement for editor-owned insert items.

    Arrow taps move by an exact small amount.  Holding an arrow advances a
    target position continuously while a short easing filter moves the actual
    PDF annotation toward that target.  A movement burst creates one undo
    snapshot and commits dirty/original-content checks only once after input
    settles, avoiding one expensive transaction for every auto-repeat event.
    """

    _INSERT_ARROW_KEYS = {
        int(Qt.Key.Key_Left),
        int(Qt.Key.Key_Right),
        int(Qt.Key.Key_Up),
        int(Qt.Key.Key_Down),
    }

    def _ensure_insert_keyboard_move_runtime(self) -> None:
        if hasattr(self, "_insert_keyboard_move_timer"):
            return
        self._insert_keyboard_pressed_keys: set[int] = set()
        self._insert_keyboard_key_started: dict[int, float] = {}
        self._insert_keyboard_modifiers = Qt.KeyboardModifier.NoModifier
        self._insert_keyboard_move_state: dict | None = None
        self._insert_keyboard_move_timer = QTimer(self)
        self._insert_keyboard_move_timer.setInterval(16)
        self._insert_keyboard_move_timer.timeout.connect(self._advance_insert_keyboard_move)
        self._insert_keyboard_finalize_timer = QTimer(self)
        self._insert_keyboard_finalize_timer.setSingleShot(True)
        self._insert_keyboard_finalize_timer.setInterval(180)
        self._insert_keyboard_finalize_timer.timeout.connect(self._finish_insert_keyboard_move_session)
        # QScrollArea consumes arrow keys for scrolling before the canvas or main
        # window can see them on Windows. Install one application-level filter so
        # selected insert items receive arrows regardless of whether focus sits on
        # the canvas, its scroll viewport, or the main workspace.
        self._insert_keyboard_event_filter = _InsertMoveEventFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._insert_keyboard_event_filter)

    def _insert_key_vector(self, keys: set[int]) -> tuple[float, float]:
        dx = float(int(Qt.Key.Key_Right) in keys) - float(int(Qt.Key.Key_Left) in keys)
        dy = float(int(Qt.Key.Key_Down) in keys) - float(int(Qt.Key.Key_Up) in keys)
        length = math.hypot(dx, dy)
        if length > 1.0:
            dx /= length
            dy /= length
        return dx, dy

    def _insert_keyboard_profile(self, modifiers) -> tuple[float, float]:
        """Return (tap_step_pt, hold_speed_pt_per_second)."""
        modifiers = Qt.KeyboardModifier(modifiers)
        if modifiers & Qt.KeyboardModifier.AltModifier:
            return 0.25, 14.0
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            return 8.0, 190.0
        return 1.0, 66.0

    def _begin_insert_keyboard_move_session(self) -> bool:
        self._ensure_insert_keyboard_move_runtime()
        if self._insert_keyboard_move_state is not None:
            self._insert_keyboard_finalize_timer.stop()
            return True
        if not self._selected_insert_item_is_valid():
            self.statusBar().showMessage("먼저 이동할 삽입 항목을 클릭해 선택하세요.", 5000)
            return False
        doc = self.active_doc()
        selected = dict(self._selected_insert_item or {})
        if doc is None:
            return False
        page = doc.doc.load_page(int(selected["page_index"]))
        try:
            transaction = begin_insert_edit_transaction(self)
        except RuntimeError as exc:
            self.statusBar().showMessage(str(exc), 7000)
            return False
        now = time.perf_counter()
        self._insert_keyboard_move_state = {
            "doc_id": id(doc),
            "transaction": transaction,
            "page_index": int(selected["page_index"]),
            "before_text_signature": self._page_base_text_signature(page),
            "target_x": 0.0,
            "target_y": 0.0,
            "current_x": 0.0,
            "current_y": 0.0,
            "applied_x": 0.0,
            "applied_y": 0.0,
            "last_tick": now,
            "last_apply": 0.0,
            "moved": False,
        }
        return True

    def on_preview_key_press(self, key: int, modifiers: int, auto_repeat: bool = False) -> None:
        if not self._insert_move_mode or int(key) not in self._INSERT_ARROW_KEYS:
            return
        self._ensure_insert_keyboard_move_runtime()
        if not self._begin_insert_keyboard_move_session():
            return
        key = int(key)
        self._insert_keyboard_finalize_timer.stop()
        self._insert_keyboard_modifiers = Qt.KeyboardModifier(modifiers)
        if key not in self._insert_keyboard_pressed_keys:
            self._insert_keyboard_pressed_keys.add(key)
            self._insert_keyboard_key_started[key] = time.perf_counter()
            tap_step, _ = self._insert_keyboard_profile(self._insert_keyboard_modifiers)
            dx, dy = self._insert_key_vector({key})
            state = self._insert_keyboard_move_state
            if state is not None:
                state["target_x"] += dx * tap_step
                state["target_y"] += dy * tap_step
        # Qt auto-repeat is intentionally ignored. The frame timer owns held-key
        # motion, which removes platform-dependent jump intervals.
        if not self._insert_keyboard_move_timer.isActive():
            self._insert_keyboard_move_timer.start()
        self.statusBar().showMessage(
            "방향키 이동: 1pt / Alt+방향키 0.25pt / Shift+방향키 8pt · 길게 누르면 부드럽게 연속 이동",
            7000,
        )

    def on_preview_key_release(self, key: int, modifiers: int, auto_repeat: bool = False) -> None:
        if int(key) not in self._INSERT_ARROW_KEYS:
            return
        self._ensure_insert_keyboard_move_runtime()
        if auto_repeat:
            return
        self._insert_keyboard_pressed_keys.discard(int(key))
        self._insert_keyboard_key_started.pop(int(key), None)
        self._insert_keyboard_modifiers = Qt.KeyboardModifier(modifiers)
        if self._insert_keyboard_move_state is not None and not self._insert_keyboard_move_timer.isActive():
            self._insert_keyboard_move_timer.start()

    def _clamp_display_rect(self, rect: fitz.Rect, page_display_rect: fitz.Rect) -> fitz.Rect:
        return self._clamp_rect_to_page(fitz.Rect(rect), fitz.Rect(page_display_rect))

    def _replace_line_annotation(self, page: fitz.Page, annot, dx: float, dy: float):
        vertices = list(getattr(annot, "vertices", None) or [])
        if len(vertices) < 2:
            raise RuntimeError("선 주석의 좌표를 읽을 수 없습니다.")
        p1_display = self._display_point_from_page(page, fitz.Point(vertices[0]))
        p2_display = self._display_point_from_page(page, fitz.Point(vertices[1]))
        p1 = self._display_point_to_page_point(page, fitz.Point(p1_display.x + dx, p1_display.y + dy))
        p2 = self._display_point_to_page_point(page, fitz.Point(p2_display.x + dx, p2_display.y + dy))
        info = dict(annot.info or {})
        colors = dict(annot.colors or {})
        border = dict(annot.border or {})
        try:
            opacity = float(annot.opacity)
        except Exception:
            opacity = 1.0
        page.delete_annot(annot)
        new_annot = page.add_line_annot(p1, p2)
        new_annot.set_info(
            title=str(info.get("title") or "PDFEditor"),
            subject=str(info.get("subject") or ""),
            content=str(info.get("content") or ""),
        )
        new_annot.set_colors(stroke=colors.get("stroke"), fill=colors.get("fill"))
        new_annot.set_border(width=float(border.get("width") or 1.0))
        try:
            new_annot.set_opacity(opacity)
        except Exception:
            pass
        new_annot.update()
        return new_annot

    def _apply_insert_keyboard_delta(self, dx_display: float, dy_display: float) -> tuple[float, float]:
        selected = getattr(self, "_selected_insert_item", None)
        doc = self.active_doc()
        if not selected or doc is None or selected.get("doc_id") != id(doc):
            return 0.0, 0.0
        page_index = int(selected["page_index"])
        page = doc.doc.load_page(page_index)
        subject = str(selected.get("subject") or "")
        page_display = self._page_display_bounds(page)
        if self._is_table_subject(subject):
            model = self._load_table_model(page, subject)
            if not model:
                raise RuntimeError("표 이동 모델을 복원할 수 없습니다.")
            current_display = fitz.Rect(model["display_rect"])
            requested = fitz.Rect(
                current_display.x0 + dx_display,
                current_display.y0 + dy_display,
                current_display.x1 + dx_display,
                current_display.y1 + dy_display,
            )
            clamped = self._clamp_display_rect(requested, page_display)
            actual_dx = clamped.x0 - current_display.x0
            actual_dy = clamped.y0 - current_display.y0
            if abs(actual_dx) < 1e-7 and abs(actual_dy) < 1e-7:
                return 0.0, 0.0
            model["display_rect"] = clamped
            model["width"] = float(clamped.width)
            model["height"] = float(clamped.height)
            model["top_margin"] = float(clamped.y0 - page_display.y0)
            model["right_margin"] = float(page_display.x1 - clamped.x1)
            model["doc_id"] = id(doc)
            model["page_index"] = page_index
            self._delete_annotations_for_subject(page, subject)
            moved_rect = self._create_table_annotations_from_model(page, subject, model)
            annots = self._annotations_for_subject(page, subject)
            xref = int(annots[0].xref) if annots else 0
            self._set_selected_insert_item(
                page_index, xref, subject,
                moved_rect or self._page_annotation_bounds(page),
            )
            return actual_dx, actual_dy
        annot = page.load_annot(int(selected.get("xref", 0)))
        if annot is None or not self._is_editor_owned_annot(annot):
            raise RuntimeError("선택한 삽입 항목을 다시 찾을 수 없습니다.")
        current_page_rect = fitz.Rect(annot.rect)
        current_display = self._page_rect_to_display_rect(page, current_page_rect)
        requested = fitz.Rect(
            current_display.x0 + dx_display,
            current_display.y0 + dy_display,
            current_display.x1 + dx_display,
            current_display.y1 + dy_display,
        )
        clamped = self._clamp_display_rect(requested, page_display)
        actual_dx = clamped.x0 - current_display.x0
        actual_dy = clamped.y0 - current_display.y0
        if abs(actual_dx) < 1e-7 and abs(actual_dy) < 1e-7:
            return 0.0, 0.0
        annot_type = annot.type[1] if annot.type else ""
        if annot_type == "Line":
            annot = self._replace_line_annotation(page, annot, actual_dx, actual_dy)
            new_rect = fitz.Rect(annot.rect)
        else:
            new_rect = self._display_rect_to_page_rect(page, clamped)
            annot.set_rect(new_rect)
            # Updating vector FreeText would regenerate its AP with a legacy CID
            # font on some Windows/PyMuPDF combinations. Its custom AP moves with
            # the annotation rectangle and must remain untouched.
            if not self._is_vector_text_annot(annot):
                annot.update()
        self._set_selected_insert_item(page_index, int(annot.xref), subject, new_rect)
        return actual_dx, actual_dy

    def _advance_insert_keyboard_move(self) -> None:
        state = self._insert_keyboard_move_state
        if state is None:
            self._insert_keyboard_move_timer.stop()
            return
        doc = self.active_doc()
        if doc is None or state.get("doc_id") != id(doc):
            self._cancel_insert_keyboard_move_session("활성 문서가 변경되어 키보드 이동을 취소했습니다.")
            return
        now = time.perf_counter()
        dt = max(0.001, min(0.05, now - float(state.get("last_tick") or now)))
        state["last_tick"] = now
        if self._insert_keyboard_pressed_keys:
            held = any(now - self._insert_keyboard_key_started.get(key, now) >= 0.16 for key in self._insert_keyboard_pressed_keys)
            if held:
                _, speed = self._insert_keyboard_profile(self._insert_keyboard_modifiers)
                dx, dy = self._insert_key_vector(self._insert_keyboard_pressed_keys)
                state["target_x"] += dx * speed * dt
                state["target_y"] += dy * speed * dt
        alpha = 1.0 - math.exp(-dt / 0.042)
        proposed_x = float(state["current_x"]) + (float(state["target_x"]) - float(state["current_x"])) * alpha
        proposed_y = float(state["current_y"]) + (float(state["target_y"]) - float(state["current_y"])) * alpha
        if not self._insert_keyboard_pressed_keys:
            if abs(float(state["target_x"]) - proposed_x) < 0.01:
                proposed_x = float(state["target_x"])
            if abs(float(state["target_y"]) - proposed_y) < 0.01:
                proposed_y = float(state["target_y"])
        min_apply_interval = 0.040 if self._is_table_subject(str((self._selected_insert_item or {}).get("subject") or "")) else 0.028
        should_apply = (
            now - float(state.get("last_apply") or 0.0) >= min_apply_interval
            or (not self._insert_keyboard_pressed_keys and proposed_x == float(state["target_x"]) and proposed_y == float(state["target_y"]))
        )
        if should_apply:
            delta_x = proposed_x - float(state["applied_x"])
            delta_y = proposed_y - float(state["applied_y"])
            if abs(delta_x) >= 0.005 or abs(delta_y) >= 0.005:
                try:
                    actual_x, actual_y = self._apply_insert_keyboard_delta(delta_x, delta_y)
                    state["applied_x"] += actual_x
                    state["applied_y"] += actual_y
                    state["moved"] = bool(state["moved"] or abs(actual_x) >= 1e-7 or abs(actual_y) >= 1e-7)
                    # Hitting a page boundary cancels unreachable target distance.
                    if abs(actual_x - delta_x) > 0.01:
                        proposed_x = float(state["applied_x"])
                        state["target_x"] = proposed_x
                    if abs(actual_y - delta_y) > 0.01:
                        proposed_y = float(state["applied_y"])
                        state["target_y"] = proposed_y
                    state["last_apply"] = now
                    self.render_current_page(immediate=True)
                except Exception as exc:
                    self._cancel_insert_keyboard_move_session(str(exc), restore=True)
                    return
        state["current_x"] = proposed_x
        state["current_y"] = proposed_y
        settled = (
            not self._insert_keyboard_pressed_keys
            and abs(float(state["target_x"]) - float(state["current_x"])) < 0.01
            and abs(float(state["target_y"]) - float(state["current_y"])) < 0.01
            and abs(float(state["current_x"]) - float(state["applied_x"])) < 0.01
            and abs(float(state["current_y"]) - float(state["applied_y"])) < 0.01
        )
        if settled:
            self._insert_keyboard_move_timer.stop()
            self._insert_keyboard_finalize_timer.start()

    def _finish_insert_keyboard_move_session(self) -> None:
        state = self._insert_keyboard_move_state
        if state is None:
            return
        try:
            doc = self.active_doc()
            if doc is not None and state.get("doc_id") == id(doc):
                page = doc.doc.load_page(int(state["page_index"]))
                self._ensure_base_text_unchanged(page, str(state.get("before_text_signature") or ""), "삽입 항목 키보드 이동")
                if state.get("moved"):
                    self._set_dirty(True)
                    self.render_current_page(immediate=True)
                    self.statusBar().showMessage("삽입 항목을 방향키로 이동했습니다.", 5000)
                else:
                    discard_empty_insert_edit_transaction(self, state["transaction"])
        except Exception as exc:
            rollback_insert_edit_transaction(self, state["transaction"], "방향키 이동 오류 복원")
            logging.exception("insert keyboard move finalize failed: %s", exc)
            self.statusBar().showMessage(f"삽입 항목 이동을 복원했습니다: {exc}", 7000)
        finally:
            self._insert_keyboard_move_state = None

    def _cancel_insert_keyboard_move_session(self, message: str, restore: bool = False) -> None:
        self._ensure_insert_keyboard_move_runtime()
        self._insert_keyboard_move_timer.stop()
        self._insert_keyboard_finalize_timer.stop()
        state = self._insert_keyboard_move_state
        self._insert_keyboard_pressed_keys.clear()
        self._insert_keyboard_key_started.clear()
        self._insert_keyboard_move_state = None
        if restore and state is not None:
            rollback_insert_edit_transaction(self, state["transaction"], "삽입 항목 키보드 이동 오류 복원")
        self.statusBar().showMessage(message, 7000)


__all__ = ["InsertKeyboardMoveMixin"]
