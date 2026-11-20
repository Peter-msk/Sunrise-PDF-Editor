from __future__ import annotations

from ...common import *
from .item_metadata import (
    get_insert_item_metadata,
    infer_insert_kind,
    set_insert_item_metadata,
)
from .vector_text_engine import install_vector_text_appearance, normalize_insert_text


class InsertVectorItemStateMixin:
    """Read and update persistent state for vector-text insert annotations."""

    def _insert_item_kind(self, annot) -> str:
        metadata = get_insert_item_metadata(annot)
        kind = str(metadata.get("item_kind") or "")
        if kind:
            return kind
        vector = self._vector_text_meta(annot)
        kind = str(vector.get("item_kind") or "")
        if kind:
            return kind
        return infer_insert_kind(self._annot_subject(annot))

    def _vector_edit_defaults(self, annot, kind: str) -> dict:
        info = annot.info or {}
        vector = self._vector_text_meta(annot)
        custom = get_insert_item_metadata(annot)
        fallback_size = 22 if kind == "Stamp" else 42 if kind == "Watermark" else 12
        fallback_align = 1 if kind in {"Stamp", "Watermark"} else 0
        return {
            "text": str(info.get("content") or ""),
            "font_size": float(vector.get("font_size") or fallback_size),
            "font_family": str(vector.get("font_family") or "Malgun Gothic"),
            "text_color": tuple(vector.get("text_color") or (0, 0, 0)),
            "align": int(
                vector.get("align")
                if vector.get("align") is not None
                else fallback_align
            ),
            "opacity": float(
                vector.get("opacity")
                if vector.get("opacity") is not None
                else 1.0
            ),
            "rotation": int(vector.get("rotate") or 0) % 360,
            "position": str(
                custom.get("position") or vector.get("position") or "중앙"
            ),
            "group_id": str(
                custom.get("group_id") or vector.get("group_id") or ""
            ),
        }

    def _resized_rect_keep_center(
        self,
        page: fitz.Page,
        old_rect: fitz.Rect,
        text: str,
        font_size: float,
        font_family: str,
        max_width: float,
        rotation: int = 0,
    ) -> fitz.Rect:
        estimate = self._estimate_text_rect(
            0,
            0,
            text,
            font_size,
            max_width=max_width,
            font_family=font_family,
        )
        width, height = float(estimate.width), float(estimate.height)
        if int(rotation or 0) % 180:
            width, height = height, width
        old_display_rect = self._page_rect_to_display_rect(page, fitz.Rect(old_rect))
        center = old_display_rect.tl + (old_display_rect.br - old_display_rect.tl) * 0.5
        resized_display = fitz.Rect(
            center.x - width / 2.0,
            center.y - height / 2.0,
            center.x + width / 2.0,
            center.y + height / 2.0,
        )
        clamped_display = self._clamp_rect_to_page(
            resized_display, self._page_display_bounds(page)
        )
        return self._display_rect_to_page_rect(page, clamped_display)

    def _update_vector_insert_annotation(
        self,
        page: fitz.Page,
        annot,
        values: dict,
        kind: str,
        *,
        position: str | None = None,
    ) -> fitz.Rect:
        if not self._is_editor_owned_annot(annot):
            raise RuntimeError("Sunrise PDF Editor에서 삽입한 항목만 수정할 수 있습니다.")
        text = normalize_insert_text(values.get("text"))
        if not text.strip():
            raise ValueError("수정할 문구를 입력하세요.")

        defaults = self._vector_edit_defaults(annot, kind)
        font_size = float(values.get("font_size") or defaults["font_size"])
        font_family = str(values.get("font_family") or defaults["font_family"])
        text_color = tuple(values.get("text_color") or defaults["text_color"])
        opacity = float(
            values.get("opacity")
            if values.get("opacity") is not None
            else defaults["opacity"]
        )
        rotation = int(
            values.get("rotation")
            if values.get("rotation") is not None
            else defaults["rotation"]
        ) % 360
        align = 1 if kind in {"Stamp", "Watermark"} else int(defaults["align"])
        old_rect = fitz.Rect(annot.rect)

        if kind == "Watermark":
            selected_position = str(
                position or values.get("position") or defaults["position"] or "중앙"
            )
            display_rect = self._watermark_box(
                self._page_display_bounds(page),
                40,
                max(font_size * 2.2, 48),
                selected_position,
                rotate=rotation,
            )
            new_rect = self._display_rect_to_page_rect(page, display_rect)
        else:
            selected_position = ""
            new_rect = self._resized_rect_keep_center(
                page,
                old_rect,
                text,
                font_size,
                font_family,
                max_width=320 if kind == "Stamp" else 360,
                rotation=rotation,
            )

        subject = self._annot_subject(annot)
        custom = get_insert_item_metadata(annot)
        custom["item_kind"] = kind
        if defaults["group_id"]:
            custom["group_id"] = defaults["group_id"]
        if kind == "Watermark":
            custom["position"] = selected_position

        annot.set_rect(new_rect)
        annot.set_info(content=text, title="PDFEditor", subject=subject)
        install_vector_text_appearance(
            annot,
            text=text,
            font_size=font_size,
            text_color=text_color,
            align=align,
            opacity=opacity,
            font_family=font_family,
            rotate=rotation,
            metadata_extra=custom,
        )
        set_insert_item_metadata(annot, custom)
        return fitz.Rect(new_rect)


__all__ = ["InsertVectorItemStateMixin"]
