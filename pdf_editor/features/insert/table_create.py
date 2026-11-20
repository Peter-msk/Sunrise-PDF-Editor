from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from .edit_transaction import begin_insert_edit_transaction, rollback_insert_edit_transaction

class InsertTableCreateMixin:
    """Split section for InsertOpsMixin: table_create."""

    def _normalize_cell_texts(self, cell_texts, rows: int, cols: int) -> list[list[str]]:
        normalized: list[list[str]] = []
        for r in range(rows):
            row: list[str] = []
            for c in range(cols):
                value = ""
                if r < len(cell_texts) and c < len(cell_texts[r]):
                    value = str(cell_texts[r][c]).replace("\r\n", "\n").replace("\r", "\n")
                row.append(value)
            normalized.append(row)
        return normalized

    def _create_table_annotations_from_model(self, page: fitz.Page, subject: str, model: dict) -> fitz.Rect | None:
        cols = int(model["cols"])
        rows = int(model["rows"])
        cell_texts = self._normalize_cell_texts(model.get("cell_texts") or [], rows, cols)
        font_size = float(model.get("font_size") or 9.0)
        font_family = str(model.get("font_family") or "Malgun Gothic")
        text_color = tuple(model.get("text_color") or (0, 0, 0))
        line_width = float(model.get("line_width") or 0.7)
        show_vertical_lines = bool(model.get("show_vertical_lines", True))
        show_horizontal_lines = bool(model.get("show_horizontal_lines", True))
        display_outer = fitz.Rect(model["display_rect"])
        dx0, dy0, dx1, dy1 = display_outer.x0, display_outer.y0, display_outer.x1, display_outer.y1
        width = max(1.0, display_outer.width)
        height = max(1.0, display_outer.height)
        col_w = width / max(1, cols)
        row_h = height / max(1, rows)

        outer = self._display_rect_to_page_rect(page, display_outer)
        outer_annot = page.add_rect_annot(outer)
        outer_annot.set_info(title="PDFEditor", subject=subject)
        outer_annot.set_colors(stroke=(0, 0, 0), fill=None)
        try: outer_annot.set_opacity(1.0)
        except Exception: pass
        outer_annot.set_border(width=line_width)
        outer_annot.update()
        outer_xref = int(outer_annot.xref)

        if show_vertical_lines:
            for c in range(1, cols):
                x = dx0 + col_w * c
                p1 = self._display_point_to_page_point(page, fitz.Point(x, dy0))
                p2 = self._display_point_to_page_point(page, fitz.Point(x, dy1))
                line = page.add_line_annot(p1, p2)
                line.set_info(title="PDFEditor", subject=subject)
                line.set_colors(stroke=(0, 0, 0))
                line.set_border(width=line_width)
                line.update()

        if show_horizontal_lines:
            for r in range(1, rows):
                y = dy0 + row_h * r
                p1 = self._display_point_to_page_point(page, fitz.Point(dx0, y))
                p2 = self._display_point_to_page_point(page, fitz.Point(dx1, y))
                line = page.add_line_annot(p1, p2)
                line.set_info(title="PDFEditor", subject=subject)
                line.set_colors(stroke=(0, 0, 0))
                line.set_border(width=line_width)
                line.update()

        for r in range(rows):
            for c in range(cols):
                cell_text = cell_texts[r][c]
                if not cell_text.strip():
                    continue
                lines = str(cell_text).splitlines() or [str(cell_text)]
                available_h = max(4.0, row_h - 4.0)
                text_h = min(available_h, max(font_size * 1.6, len(lines) * font_size * 1.35))
                text_top = dy0 + r * row_h + (row_h - text_h) / 2.0
                display_cell = fitz.Rect(dx0 + c * col_w + 2, text_top, dx0 + (c + 1) * col_w - 2, text_top + text_h)
                cell = self._display_rect_to_page_rect(page, display_cell)
                self._add_freetext_annotation(
                    page, cell, cell_text, font_size=font_size, text_color=text_color,
                    align=1, fill_color=None, opacity=1, font_family=font_family,
                    subject=subject,
                    metadata_extra={"item_kind": "TableCell", "table_subject": subject},
                )

        self._refresh_vector_text_appearances(page)
        self._persist_table_model(page, subject, model, outer_xref=outer_xref)
        return self._group_rect(self._annotations_for_subject(page, subject))

    def _delete_annotations_for_subject(self, page: fitz.Page, subject: str) -> None:
        for annot in list(self._annotations_for_subject(page, subject)):
            # A partial table deletion must trigger caller-level rollback.
            page.delete_annot(annot)

    def _canvas_to_display_point(self, canvas_pos) -> tuple[int, fitz.Point] | None:
        for layout in self._render_layout:
            x0 = layout["x"]
            y0 = layout["y"]
            x1 = x0 + layout["width"]
            y1 = y0 + layout["height"]
            if x0 <= canvas_pos.x() <= x1 and y0 <= canvas_pos.y() <= y1:
                zoom = max(0.0001, float(layout["zoom"]))
                display_x = (canvas_pos.x() - x0) / zoom
                display_y = (canvas_pos.y() - y0) / zoom
                return int(layout["page_index"]), fitz.Point(display_x, display_y)
        return None

    def insert_table(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return

        dialog = TableInsertDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        transaction = None
        try:
            values = dialog.values()
            cols = max(1, int(values["cols"]))
            rows = max(1, int(values["rows"]))
            cell_texts = self._normalize_cell_texts(values.get("cell_texts") or [], rows, cols)
            width = float(values["width"])
            height = float(values["height"])
            font_size = float(values["font_size"])

            page = doc.doc.load_page(doc.current_page)
            page_rect = page.rect
            max_width = max(30.0, page_rect.width - 20.0)
            max_height = max(30.0, page_rect.height - 20.0)
            if width > max_width or height > max_height:
                QMessageBox.warning(self, "표 크기 오류", f"표 크기가 현재 페이지보다 큽니다.\n\n허용 가능한 최대 크기: 약 {max_width:.1f} × {max_height:.1f} pt")
                return

            dx0 = page_rect.x1 - float(values["right_margin"]) - width
            dy0 = page_rect.y0 + float(values["top_margin"])
            dx1 = dx0 + width
            dy1 = dy0 + height

            if dx0 < page_rect.x0: dx0 = page_rect.x0 + 10; dx1 = dx0 + width
            if dy1 > page_rect.y1: dy0 = page_rect.y0 + 10; dy1 = dy0 + height

            transaction = begin_insert_edit_transaction(self)
            group_id = f"PDFEditorTable:{uuid.uuid4().hex}"
            model = {
                "doc_id": id(doc),
                "page_index": doc.current_page,
                "cols": cols,
                "rows": rows,
                "cell_texts": cell_texts,
                "font_size": font_size,
                "font_family": str(values.get("font_family") or "Malgun Gothic"),
                "text_color": tuple(values.get("text_color") or (0, 0, 0)),
                "line_width": float(values.get("line_width") or 0.7),
                "show_vertical_lines": bool(values.get("show_vertical_lines", True)),
                "show_horizontal_lines": bool(values.get("show_horizontal_lines", True)),
                "display_rect": fitz.Rect(dx0, dy0, dx1, dy1),
                "width": width,
                "height": height,
                "top_margin": float(values.get("top_margin") or dy0),
                "right_margin": float(values.get("right_margin") or 0.0),
            }
            self._cache_table_model(doc, doc.current_page, group_id, model)
            table_rect = self._create_table_annotations_from_model(page, group_id, model)
            if table_rect is None or not self._annotations_for_subject(page, group_id):
                raise RuntimeError("표가 PDF에 실제로 생성되지 않았습니다.")

            self._set_dirty(True)
            self._selected_insert_highlight = {"doc_id": id(doc), "page_index": doc.current_page, "rect": table_rect}
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "표 삽입 완료", "현재 페이지에 이동 가능한 표를 삽입했습니다.")
        except Exception as exc:
            if transaction is not None and not rollback_insert_edit_transaction(self, transaction, "표 삽입 오류 복원"):
                logging.error("table insert rollback unavailable")
            QMessageBox.critical(self, "표 삽입 실패", str(exc))

