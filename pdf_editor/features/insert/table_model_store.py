from __future__ import annotations

import copy

import fitz

from .item_metadata import get_table_model_metadata, set_table_model_metadata


class InsertTableModelStoreMixin:
    """Lazy persistence/cache bridge for editable table groups."""

    def _cache_table_model(self, doc, page_index: int, subject: str, model: dict) -> dict:
        cached = copy.deepcopy(model or {})
        cached["doc_id"] = id(doc)
        cached["page_index"] = int(page_index)
        if "display_rect" in cached:
            cached["display_rect"] = fitz.Rect(cached["display_rect"])
        self._table_models[str(subject)] = cached
        return cached

    def _display_point_from_page(self, page: fitz.Page, point: fitz.Point) -> fitz.Point:
        try:
            return fitz.Point(point * page.rotation_matrix)
        except Exception:
            return fitz.Point(point)

    def _reconstruct_legacy_table_model(self, page: fitz.Page, subject: str) -> dict:
        """Recover pre-persistence v4.6.3 tables from their grouped annotations."""
        annots = list(self._annotations_for_subject(page, subject))
        squares = [a for a in annots if (a.type[1] if a.type else "") == "Square"]
        if not squares:
            return {}
        outer_annot = max(squares, key=lambda a: float(a.rect.width * a.rect.height))
        outer = self._page_rect_to_display_rect(page, fitz.Rect(outer_annot.rect))
        if outer.width <= 1 or outer.height <= 1:
            return {}

        vertical_positions: list[float] = []
        horizontal_positions: list[float] = []
        text_annots = []
        for annot in annots:
            annot_type = annot.type[1] if annot.type else ""
            if annot_type == "Line":
                vertices = getattr(annot, "vertices", None) or []
                if len(vertices) < 2:
                    continue
                p1 = self._display_point_from_page(page, fitz.Point(vertices[0]))
                p2 = self._display_point_from_page(page, fitz.Point(vertices[1]))
                if abs(p1.x - p2.x) <= abs(p1.y - p2.y):
                    vertical_positions.append((p1.x + p2.x) / 2.0)
                else:
                    horizontal_positions.append((p1.y + p2.y) / 2.0)
            elif annot_type == "FreeText":
                text_annots.append(annot)

        def unique_positions(values: list[float]) -> list[float]:
            result: list[float] = []
            for value in sorted(values):
                if not result or abs(value - result[-1]) > 1.0:
                    result.append(value)
            return result

        vertical_positions = unique_positions(vertical_positions)
        horizontal_positions = unique_positions(horizontal_positions)
        cols = max(1, len(vertical_positions) + 1)
        rows = max(1, len(horizontal_positions) + 1)
        cell_texts = [["" for _ in range(cols)] for _ in range(rows)]
        font_size = 9.0
        font_family = "Malgun Gothic"
        text_color = (0.0, 0.0, 0.0)

        for annot in text_annots:
            display_rect = self._page_rect_to_display_rect(page, fitz.Rect(annot.rect))
            center = display_rect.tl + (display_rect.br - display_rect.tl) * 0.5
            col = min(cols - 1, max(0, int((center.x - outer.x0) / max(1.0, outer.width) * cols)))
            row = min(rows - 1, max(0, int((center.y - outer.y0) / max(1.0, outer.height) * rows)))
            content = str((annot.info or {}).get("content") or "")
            cell_texts[row][col] = content if not cell_texts[row][col] else f"{cell_texts[row][col]}\n{content}"
            meta = self._vector_text_meta(annot)
            if meta:
                font_size = float(meta.get("font_size") or font_size)
                font_family = str(meta.get("font_family") or font_family)
                text_color = tuple(meta.get("text_color") or text_color)

        try:
            line_width = float((outer_annot.border or {}).get("width") or 0.7)
        except Exception:
            line_width = 0.7
        page_display = self._page_display_bounds(page)
        return {
            "rows": rows,
            "cols": cols,
            "cell_texts": cell_texts,
            "font_size": font_size,
            "font_family": font_family,
            "text_color": text_color,
            "line_width": line_width,
            "show_vertical_lines": bool(vertical_positions),
            "show_horizontal_lines": bool(horizontal_positions),
            "display_rect": fitz.Rect(outer),
            "width": float(outer.width),
            "height": float(outer.height),
            "top_margin": float(outer.y0 - page_display.y0),
            "right_margin": float(page_display.x1 - outer.x1),
            "legacy_reconstructed": True,
        }

    def _load_table_model(self, page: fitz.Page, subject: str) -> dict:
        doc_state = self.active_doc()
        cached = self._table_models.get(subject)
        if cached and doc_state is not None and cached.get("doc_id") == id(doc_state):
            return cached
        for annot in self._annotations_for_subject(page, subject):
            model = get_table_model_metadata(annot)
            if model:
                return self._cache_table_model(doc_state, int(page.number), subject, model)
        reconstructed = self._reconstruct_legacy_table_model(page, subject)
        if reconstructed:
            return self._cache_table_model(doc_state, int(page.number), subject, reconstructed)
        return {}

    def _persist_table_model(self, page: fitz.Page, subject: str, model: dict, outer_xref: int | None = None) -> None:
        candidates = self._annotations_for_subject(page, subject)
        target = None
        if outer_xref is not None:
            try:
                target = page.load_annot(int(outer_xref))
            except Exception:
                target = None
        if target is None:
            for annot in candidates:
                annot_type = annot.type[1] if annot.type else ""
                if annot_type == "Square":
                    target = annot
                    break
        if target is None and candidates:
            target = candidates[0]
        if target is None:
            raise RuntimeError("표 모델을 저장할 주석을 찾지 못했습니다.")
        set_table_model_metadata(target, subject, model)


__all__ = ["InsertTableModelStoreMixin"]
