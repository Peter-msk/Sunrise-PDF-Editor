from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from .vector_text_engine import (
    estimate_text_rect as estimate_vector_text_rect,
    get_vector_annotation_metadata,
    install_vector_text_appearance,
    appearance_has_visible_pixels,
    is_vector_text_annotation,
    refresh_vector_text_appearances,
    normalize_insert_text,
)
from .item_metadata import set_insert_item_metadata


class InsertGeometryGuardMixin:
    """Split section for InsertOpsMixin: geometry_guard."""

    def _display_rect_to_page_rect(self, page: fitz.Page, rect: fitz.Rect) -> fitz.Rect:
        try:
            return fitz.Rect(rect * page.derotation_matrix)
        except Exception:
            return fitz.Rect(rect)

    def _display_point_to_page_point(self, page: fitz.Page, point: fitz.Point) -> fitz.Point:
        try:
            return fitz.Point(point * page.derotation_matrix)
        except Exception:
            return fitz.Point(point)

    def _page_rect_to_display_rect(self, page: fitz.Page, rect: fitz.Rect) -> fitz.Rect:
        try:
            return fitz.Rect(rect * page.rotation_matrix)
        except Exception:
            return fitz.Rect(rect)

    def _page_display_bounds(self, page: fitz.Page) -> fitz.Rect:
        """Return the visible, rotation-applied page bounds.

        Mouse coordinates, automatic insertion anchors, table margins and the
        canvas renderer all live in this coordinate space. ``page.rect`` is
        already rotation-applied in PyMuPDF and must not be transformed again.
        """
        return fitz.Rect(page.rect)

    def _page_annotation_bounds(self, page: fitz.Page) -> fitz.Rect:
        """Return the unrotated coordinate bounds used by PDF annotations.

        On /Rotate 90 or 270 pages ``page.rect`` has swapped dimensions, while
        annotation rectangles remain in unrotated PDF page coordinates. Using
        the visible bounds to clamp an annotation causes the first drag to jump
        toward the page centre and then blocks further movement toward one edge.
        """
        try:
            return fitz.Rect(page.rect * page.derotation_matrix)
        except Exception:
            try:
                return fitz.Rect(page.cropbox)
            except Exception:
                return fitz.Rect(page.rect)

    def _page_base_text_signature(self, page: fitz.Page) -> str:
        """Hash immutable page content streams, excluding annotations.

        ``page.get_text()`` can include FreeText annotation appearances.  Using
        extracted text therefore produced a false "original text changed" alarm
        when an inserted annotation was removed.  PDF page content streams are
        the correct guard: annotations live in /Annots and do not alter them.
        """
        digest = hashlib.sha256()
        try:
            xrefs = page.get_contents() or []
            if isinstance(xrefs, int):
                xrefs = [xrefs]
            for xref in xrefs:
                try:
                    stream = page.parent.xref_stream(int(xref)) or b""
                except Exception:
                    stream = str(page.parent.xref_object(int(xref), compressed=False)).encode("utf-8", errors="replace")
                digest.update(str(int(xref)).encode("ascii"))
                digest.update(b"\0")
                digest.update(stream)
                digest.update(b"\0")
            digest.update(f"rotation={int(page.rotation)}".encode("ascii"))
            return digest.hexdigest()
        except Exception:
            # Conservative fallback for unusual documents.  The fallback is used
            # only when content streams cannot be read at all.
            try:
                return text_sha256(page.get_text("text") or "")
            except Exception:
                return ""

    def _new_insert_subject(self, kind: str) -> str:
        safe_kind = re.sub(r"[^0-9A-Za-z_-]+", "", str(kind or "Item")) or "Item"
        return f"SunrisePDFEditorInsert:{safe_kind}:{uuid.uuid4().hex}"

    def _ensure_base_text_unchanged(self, page: fitz.Page, before_signature: str, action_name: str) -> None:
        if not before_signature:
            return
        after_signature = self._page_base_text_signature(page)
        if after_signature and after_signature != before_signature:
            # Do NOT pop Undo here. The caller owns the precise snapshot token
            # and is responsible for rollback. A nested restore here could
            # consume unrelated history or leave prior dirty/redo state lost.
            raise RuntimeError(
                f"{action_name} 중 PDF 원문 콘텐츠 변경이 감지되어 작업을 중단했습니다."
            )

    def _make_annotation_transparent(self, annot, stroke=None) -> None:
        try:
            annot.set_colors(stroke=stroke, fill=None)
        except Exception:
            pass

    def _estimate_text_rect(
        self, x: float, y: float, text: str, fontsize: float,
        max_width: float = 320.0, font_family: str | None = None,
    ) -> fitz.Rect:
        # Measure with the same embedded system font used by the annotation AP.
        # This keeps the dialog preview, insertion box and actual PDF text close
        # to one another while preserving repeated spaces and line breaks.
        return estimate_vector_text_rect(
            x, y, normalize_insert_text(text), fontsize,
            max_width=max_width, font_family=font_family,
        )

    def _is_vector_text_annot(self, annot) -> bool:
        return bool(is_vector_text_annotation(annot))

    def _vector_text_meta(self, annot) -> dict:
        return dict(get_vector_annotation_metadata(annot) or {})

    def _refresh_vector_text_appearances(self, page: fitz.Page) -> int:
        return int(refresh_vector_text_appearances(page))

    def _choose_page_indexes(self, title: str, default: str | None = None) -> list[int] | None:
        doc = self.active_doc()
        if doc is None:
            return None
        if default is None:
            selected = self.selected_page_indices()
            default = ",".join(str(i + 1) for i in selected) if selected else f"1-{doc.page_count}"
        text, ok = QInputDialog.getText(self, title, "적용할 페이지 범위 (예: 1,3,5-8)", text=default)
        if not ok:
            return None
        try:
            return parse_page_ranges(text, doc.page_count) or list(range(doc.page_count))
        except Exception as exc:
            QMessageBox.warning(self, "페이지 범위 오류", str(exc))
            return None

    def _clamp_rect_to_page(self, rect: fitz.Rect, page_rect: fitz.Rect) -> fitz.Rect:
        rect = fitz.Rect(rect)
        dx = 0.0
        dy = 0.0
        if rect.x0 < page_rect.x0:
            dx = page_rect.x0 - rect.x0
        elif rect.x1 > page_rect.x1:
            dx = page_rect.x1 - rect.x1
        if rect.y0 < page_rect.y0:
            dy = page_rect.y0 - rect.y0
        elif rect.y1 > page_rect.y1:
            dy = page_rect.y1 - rect.y1
        return fitz.Rect(rect.x0 + dx, rect.y0 + dy, rect.x1 + dx, rect.y1 + dy)

    def _watermark_box(
        self, page_rect: fitz.Rect, width_margin: float, height: float,
        position: str, rotate: int = 0,
    ) -> fitz.Rect:
        h = max(24.0, min(height, page_rect.height - 20))
        horizontal_width = max(24.0, page_rect.width - (2.0 * width_margin))
        rotation = int(rotate or 0) % 360
        if rotation in {90, 270}:
            # A quarter-turn needs a tall annotation rectangle. Keeping the old
            # wide/short box forced PyMuPDF to wrap `(인)` and other text into
            # several vertical fragments before applying the rotation.
            box_width = min(h, page_rect.width - 20.0)
            box_height = min(horizontal_width, page_rect.height - 20.0)
            x0 = page_rect.x0 + (page_rect.width - box_width) / 2.0
            if position == "상단":
                y0 = page_rect.y0 + 40.0
            elif position == "하단":
                y0 = page_rect.y1 - box_height - 40.0
            else:
                y0 = page_rect.y0 + (page_rect.height - box_height) / 2.0
            return self._clamp_rect_to_page(
                fitz.Rect(x0, y0, x0 + box_width, y0 + box_height), page_rect
            )
        if position == "상단":
            y0 = page_rect.y0 + 40
        elif position == "하단":
            y0 = page_rect.y1 - h - 40
        else:
            y0 = page_rect.y0 + (page_rect.height - h) / 2
        return fitz.Rect(page_rect.x0 + width_margin, y0, page_rect.x1 - width_margin, y0 + h)

    def _add_freetext_annotation(
        self, page: fitz.Page, rect: fitz.Rect, text: str, font_size: float,
        text_color, align: int = 0, fill_color=None, opacity: float = 1.0,
        font_family: str | None = None, subject: str | None = None, title: str = "PDFEditor",
        rotate: int = 0, metadata_extra: dict | None = None,
    ):
        normalized_text = normalize_insert_text(text)
        fontname = safe_annotation_font(font_family)
        kwargs = dict(
            fontsize=font_size, text_color=text_color, fill_color=fill_color,
            opacity=opacity, align=align,
        )
        if fontname:
            kwargs["fontname"] = fontname
        try:
            annot = page.add_freetext_annot(rect, normalized_text, **kwargs)
        except Exception:
            kwargs.pop("fontname", None)
            annot = page.add_freetext_annot(rect, normalized_text, **kwargs)

        try:
            annot.set_info(
                content=normalized_text,
                title=title or None,
                subject=subject,
            )
        except Exception:
            try:
                if subject is not None:
                    annot.set_info(title=title, subject=subject)
                elif title:
                    annot.set_info(title=title)
            except Exception:
                pass

        try:
            annot.set_border(width=0)
        except Exception:
            pass

        # PyMuPDF FreeText's built-in Korean CID appearance assigns full-width
        # advances to mixed Hangul / Latin punctuation.  It can render `(인)` as
        # `( 인)`.  Replace only the appearance stream with embedded vector text;
        # /Contents, ownership, move and delete semantics remain annotations.
        vector_installed = False
        try:
            vector_installed = bool(
                install_vector_text_appearance(
                    annot,
                    text=normalized_text,
                    font_size=float(font_size),
                    text_color=text_color,
                    align=int(align),
                    opacity=float(opacity),
                    font_family=font_family,
                    rotate=int(rotate or 0),
                    metadata_extra=metadata_extra,
                )
            )
        except Exception as exc:
            logging.exception("vector FreeText appearance install failed; legacy fallback used: %s", exc)

        if vector_installed:
            current_xref = int(annot.xref)
            if metadata_extra:
                set_insert_item_metadata(annot, dict(metadata_extra))
            # Adding any later PDF annotation can make PyMuPDF regenerate the
            # previously added FreeText AP. Repair all editor-owned vector text
            # on the page now; the metadata survives that regeneration.
            self._refresh_vector_text_appearances(page)
            try:
                return page.load_annot(current_xref)
            except Exception:
                return annot

        # Compatibility fallback for an unexpected PyMuPDF build without the
        # graft API.  Keep the existing safe/deletable FreeText behavior.
        if int(rotate or 0) % 360:
            try:
                annot.set_rotation(int(rotate) % 360)
            except Exception:
                pass
        if fill_color is None:
            self._make_annotation_transparent(annot, stroke=None)
        try:
            update_kwargs = dict(
                opacity=opacity, fontsize=font_size,
                text_color=text_color, fill_color=fill_color,
            )
            if fontname:
                update_kwargs["fontname"] = fontname
            annot.update(**update_kwargs)
        except Exception:
            try:
                annot.update(
                    opacity=opacity, fontsize=font_size,
                    text_color=text_color, fill_color=fill_color,
                )
            except Exception:
                annot.update()
        try:
            annot.set_border(width=0)
        except Exception:
            pass
        if fill_color is None:
            self._make_annotation_transparent(annot, stroke=None)
            try:
                annot.update(
                    opacity=opacity, fontsize=font_size,
                    text_color=text_color, fill_color=None,
                )
            except Exception:
                try:
                    annot.update()
                except Exception:
                    pass
        if metadata_extra:
            try:
                set_insert_item_metadata(annot, dict(metadata_extra))
            except Exception:
                logging.exception("insert item metadata write failed")
        try:
            current = page.load_annot(int(annot.xref))
        except Exception:
            current = annot
        if current is None or not appearance_has_visible_pixels(current):
            try:
                if current is not None:
                    page.delete_annot(current)
            except Exception:
                pass
            raise RuntimeError(
                "삽입 항목은 생성됐지만 화면에 표시 가능한 문구가 만들어지지 않았습니다. "
                "글꼴 또는 PDF 표시 스트림을 확인하세요."
            )
        return current
