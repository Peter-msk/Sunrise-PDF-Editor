from __future__ import annotations

from ._imports import *


class PageWorkbenchHelperMixin:
    def _pdf_page_size_from_mode(self, mode: str, doc=None, fallback_page_index: int = 0) -> tuple[float, float]:
        mode = str(mode or "a4p").lower()
        sizes = {
            "a4p": (595.2756, 841.8898),
            "a4l": (841.8898, 595.2756),
            "a3p": (841.8898, 1190.5512),
            "a3l": (1190.5512, 841.8898),
        }
        if mode == "current" and doc is not None and getattr(doc, "page_count", 0) > 0:
            try:
                rect = doc.doc.load_page(max(0, min(int(fallback_page_index), int(doc.page_count) - 1))).rect
                return float(rect.width), float(rect.height)
            except Exception:
                pass
        return sizes.get(mode, sizes["a4p"])

    def _insert_position_from_location(self, doc, location: str) -> int:
        selected = sorted(set(self.selected_page_indices()))
        location = str(location or "after").lower()
        if location == "start":
            return 0
        if location == "end":
            return int(doc.page_count)
        if selected:
            return selected[0] if location == "before" else selected[-1] + 1
        current = int(getattr(doc, "current_page", 0))
        return current if location == "before" else current + 1

    def _reset_doc_render_state_after_page_edit(self, doc) -> None:
        try:
            doc.render_generation += 1
            doc.render_cache.clear()
            doc.render_cache_order.clear()
        except Exception:
            pass
        for attr in (
            "layer_preview_dirty", "onmap_preview_dirty", "layer_atlas_ready",
            "layer_atlas_building", "layer_atlas", "layer_state_hash",
        ):
            try:
                if attr in {"layer_preview_dirty", "onmap_preview_dirty"}:
                    setattr(doc, attr, True)
                elif attr in {"layer_atlas_ready", "layer_atlas_building"}:
                    setattr(doc, attr, False)
                else:
                    setattr(doc, attr, None)
            except Exception:
                pass
