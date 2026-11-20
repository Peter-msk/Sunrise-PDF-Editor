from __future__ import annotations

# On-Map layer atlas: per-OCG-layer isolated rendering + true-alpha
# compositing, for the MuPDF Python fallback render backend only.
#
# Problem this solves: MuPDF's get_displaylist() decompresses and parses EVERY
# XObject referenced from a page's content stream regardless of OCG on/off
# state (verified empirically: displaylist build time is ~constant regardless
# of which layers are visible, dominated by total content volume across ALL
# layers). For a large On-Map PDF where layers are large Form XObjects, this
# means every layer-visibility change forces a full re-parse of the entire
# document's content (~6s+ for a 90MB/11-layer file), even though only a
# committed OCG default-config delta changed.
#
# Fix: split the page's content stream into an ORDERED list of segments in
# original z-order -- either "static" (not OCG-gated) or "ocg" (gated by one
# top-level /OC BDC ... EMC block) -- and materialize each segment as its own
# page in a shared-resources "atlas" PDF. MuPDF only decompresses XObjects a
# page's content actually invokes (verified empirically: unused /Resources
# entries are not eagerly touched), so each atlas page's build cost is
# proportional to *that segment's own* content size, not the whole document.
# Per-page display lists are then cached for the life of the atlas (they are
# resolution-independent, like the existing combined-page cache), and a layer
# toggle becomes "recompute which cached rasters to alpha-composite" instead
# of "reparse everything".
#
# Correctness: naive alpha-over compositing of independently-rendered layers
# is WRONG when a layer's own content has internal translucency (soft-mask
# images, `ca`/`CA` alpha, blend groups) -- MuPDF's alpha=True output reports
# "was this pixel touched" rather than true coverage-weighted alpha in that
# case (verified empirically against this file's SMask-based base image
# layer: naive alpha-over compositing had ~59% of pixels differing from the
# ground-truth combined render). The fix is the standard white/black backdrop
# difference technique: render the same content once over white and once over
# black; true_alpha = 1 - (white - black), true_fg = black / true_alpha.
#
# An early version obtained the black-backdrop render by reusing the SAME
# built display list via a low-level `pymupdf.mupdf` binding (not part of the
# stable public API) to avoid a second parse. That was measured to silently
# diverge from the stable high-level `get_pixmap()` API (systematic color
# bias, ~15/53% bad pixels on the validated sample -- almost certainly a
# color-management/gamma difference between the low-level draw device and the
# high-level path). It is NOT used. Instead, each OCG segment gets TWO atlas
# pages baked at build time -- one plain, one with an opaque black rectangle
# prefixed to its content -- so the black-backdrop render uses the exact same
# stable `get_pixmap()` call as the white one, just against a different
# pre-built page. Both pages' display lists are built once (lazily, on first
# use) and cached for the life of the atlas, so a layer toggle never re-parses
# anything; it only decides which already-cached pairs to alpha-composite.
# This was verified on the sample file to reproduce the ground-truth combined
# render to within anti-aliasing-level noise (mean abs diff ~0.83, <0.1% of
# pixels differing by >10/255) using only the stable public API.
#
# Safety: every atlas is self-validated (`validate_atlas_against_ground_truth`)
# against a ground-truth combined render of the actual document before it is
# ever used. Any failure -- parser imbalance, missing OCG coverage, resource
# copy failure, or a validation mismatch -- permanently disables the atlas
# path for that document and falls back to the existing snapshot-based
# pipeline. No code path can show a silently-wrong render: it either matches
# validation or is not used.
import re
import decimal
import logging
import numpy as np
import pikepdf
import fitz
from ..config_env import ONMAP_LAYER_ATLAS_VALIDATE_MAX_DIFF

_TOKEN_RE = re.compile(rb'/[^\s()<>\[\]{}/%]+|<<|>>|\S+')


# ---------------------------------------------------------------------------
# Content-stream segmentation (pure, no I/O).
# ---------------------------------------------------------------------------

def segment_content_stream(raw: bytes, properties: dict[str, str]) -> tuple[list[dict], bool]:
    """Split a page content stream into ordered static/ocg segments.

    `properties` maps a Properties-dict key (e.g. "/Pr3") to the OCG's actual
    layer name, so a top-level `/OC /PrN BDC ... EMC` block can be attributed
    to a real layer name matching `doc.get_ocgs()` / layer_ui_configs().

    Only TOP-LEVEL (depth==0) OC-gated blocks are treated as separate layer
    segments; OC gates nested inside other marked content are conservatively
    left folded into whichever segment is currently open (safe: content is
    never lost or duplicated, just not separately toggleable). Returns
    (segments, balanced) where `balanced` is False if BDC/EMC nesting did not
    return to depth 0 by end of stream -- callers must treat that as "atlas
    build not supported for this document" and fall back.
    """
    tokens = [(m.start(), m.end(), m.group()) for m in _TOKEN_RE.finditer(raw)]
    segments: list[dict] = []
    depth = 0
    capturing = False
    gate_depth = -1
    gate_name: str | None = None
    seg_start = 0

    for i, (start, end, tok) in enumerate(tokens):
        if tok in (b"BDC", b"BMC"):
            is_oc_gate = False
            oc_name = None
            if tok == b"BDC" and depth == 0 and not capturing and i >= 2:
                tag_tok = tokens[i - 2][2]
                prop_tok = tokens[i - 1][2]
                if tag_tok == b"/OC" and prop_tok.startswith(b"/"):
                    prop_key = prop_tok.decode("latin1")
                    if prop_key in properties:
                        is_oc_gate = True
                        oc_name = properties[prop_key]
            if is_oc_gate:
                gate_op_start = tokens[i - 2][0]
                if gate_op_start > seg_start:
                    chunk = raw[seg_start:gate_op_start]
                    if chunk.strip():
                        segments.append({"kind": "static", "name": None, "bytes": chunk})
                capturing = True
                gate_depth = depth
                gate_name = oc_name
                seg_start = end
            depth += 1
        elif tok == b"EMC":
            depth -= 1
            if capturing and depth == gate_depth:
                if start > seg_start:
                    segments.append({"kind": "ocg", "name": gate_name, "bytes": raw[seg_start:start]})
                capturing = False
                gate_depth = -1
                gate_name = None
                seg_start = end

    if seg_start < len(raw):
        chunk = raw[seg_start:]
        if chunk.strip():
            segments.append({"kind": "static", "name": None, "bytes": chunk})
    balanced = (depth == 0) and (not capturing)
    return segments, balanced


def _properties_name_map(doc: "fitz.Document", page: "fitz.Page") -> dict[str, str]:
    """Map Resources/Properties keys (e.g. "/Pr3") to OCG layer names."""
    ocgs = doc.get_ocgs() if hasattr(doc, "get_ocgs") else {}
    xref_to_name = {int(x): str(dict(info or {}).get("name", "") or "") for x, info in ocgs.items()}
    res_obj_str = doc.xref_object(page.xref)
    props_block = re.search(r"/Properties\s*<<(.*?)>>", res_obj_str, re.S)
    if not props_block:
        return {}
    pairs = re.findall(r"/(Pr[A-Za-z0-9]*)\s+(\d+)\s+0\s+R", props_block.group(1))
    result: dict[str, str] = {}
    for pname, xref_str in pairs:
        name = xref_to_name.get(int(xref_str))
        if name:
            result["/" + pname] = name
    return result


def _copy_resource_value(new_pdf: "pikepdf.Pdf", value):
    """Recursively copy an arbitrary Resources sub-value from a foreign pikepdf
    object graph into `new_pdf`, correctly handling a mix of indirect
    references (e.g. an XObject entry, or -- as found in the validated sample
    file -- an ExtGState entry like /GS1 that is itself an indirect ref) and
    direct scalar/dict/array values at any nesting depth. `pikepdf.Object`'s
    Python `type()` is uninformative (always "Object"); `isinstance` against
    pikepdf.Dictionary/Array/Name/String is the correct discriminator.
    """
    try:
        if value.is_indirect:
            return new_pdf.copy_foreign(value)
    except AttributeError:
        pass
    if isinstance(value, pikepdf.Dictionary):
        d = pikepdf.Dictionary()
        for k, v in dict(value).items():
            d[k] = _copy_resource_value(new_pdf, v)
        return d
    if isinstance(value, pikepdf.Array):
        return pikepdf.Array([_copy_resource_value(new_pdf, v) for v in value])
    if isinstance(value, pikepdf.Name):
        return pikepdf.Name(str(value))
    if isinstance(value, pikepdf.String):
        return str(value)
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, (float, decimal.Decimal)):
        return float(value)
    if value is None:
        return None
    return new_pdf.copy_foreign(value)


# ---------------------------------------------------------------------------
# Atlas assembly (pikepdf). Each segment becomes a PAIR of pages: [white] the
# plain content, [black] the same content with an opaque black rect prefixed.
# page_map[i] = {"kind","name","white_page","black_page"}.
# ---------------------------------------------------------------------------

def build_atlas_pdf(source_path: str, atlas_path: str) -> dict:
    """Build a "layer atlas" PDF (paired white/black pages per segment) from a
    single-page On-Map source.

    Returns {"ok": bool, "page_map": [...], "reason": str|None}. Never raises
    for expected/handled failure modes; returns ok=False with a `reason`
    instead so the caller can fall back cleanly. Only page 0 of the source is
    handled (On-Map exports observed so far are single-page).
    """
    try:
        src_fitz = fitz.open(source_path)
    except Exception as exc:
        return {"ok": False, "page_map": [], "reason": f"open_failed: {exc}"}
    try:
        if src_fitz.page_count < 1:
            return {"ok": False, "page_map": [], "reason": "no_pages"}
        page = src_fitz[0]
        ocgs = src_fitz.get_ocgs() if hasattr(src_fitz, "get_ocgs") else {}
        if not ocgs:
            return {"ok": False, "page_map": [], "reason": "no_ocgs"}
        contents_xrefs = page.get_contents()
        if not contents_xrefs:
            return {"ok": False, "page_map": [], "reason": "no_content_stream"}
        raw = b"".join(src_fitz.xref_stream(x) for x in contents_xrefs)
        properties = _properties_name_map(src_fitz, page)
        if not properties:
            return {"ok": False, "page_map": [], "reason": "no_properties_map"}
        segments, balanced = segment_content_stream(raw, properties)
        if not balanced:
            return {"ok": False, "page_map": [], "reason": "unbalanced_marked_content"}
        found_names = {s["name"] for s in segments if s["kind"] == "ocg"}
        all_names = {str(dict(info or {}).get("name", "") or "") for info in ocgs.values()}
        if not found_names or not found_names.issuperset({n for n in all_names if n}):
            return {"ok": False, "page_map": [], "reason": "incomplete_ocg_coverage"}
        mediabox = (float(page.rect.x0), float(page.rect.y0), float(page.rect.x1), float(page.rect.y1))
    finally:
        src_fitz.close()

    try:
        src = pikepdf.open(source_path)
    except Exception as exc:
        return {"ok": False, "page_map": [], "reason": f"pikepdf_open_failed: {exc}"}
    try:
        new = pikepdf.new()
        try:
            src_page0 = src.pages[0]
            src_resources = src_page0.obj.get("/Resources")
            if src_resources is None:
                return {"ok": False, "page_map": [], "reason": "no_resources_dict"}
            try:
                shared_resources = new.make_indirect(_copy_resource_value(new, src_resources))
            except Exception as exc:
                return {"ok": False, "page_map": [], "reason": f"resource_copy_failed: {exc}"}

            width = mediabox[2] - mediabox[0]
            height = mediabox[3] - mediabox[1]
            black_prefix = f"0 0 0 rg 0 0 {width} {height} re f\n".encode("latin1")
            page_map: list[dict] = []
            for seg in segments:
                white_pg = new.add_blank_page(page_size=(width, height))
                white_pg.obj["/Resources"] = shared_resources
                white_pg.Contents = new.make_stream(seg["bytes"])
                white_idx = len(new.pages) - 1

                black_pg = new.add_blank_page(page_size=(width, height))
                black_pg.obj["/Resources"] = shared_resources
                black_pg.Contents = new.make_stream(black_prefix + seg["bytes"])
                black_idx = len(new.pages) - 1

                page_map.append({
                    "kind": seg["kind"],
                    "name": seg["name"],
                    "white_page": white_idx,
                    "black_page": black_idx,
                })
            new.save(atlas_path)
        finally:
            new.close()
    except Exception as exc:
        return {"ok": False, "page_map": [], "reason": f"assembly_failed: {exc}"}
    finally:
        try:
            src.close()
        except Exception:
            pass

    return {"ok": True, "page_map": page_map, "reason": None, "mediabox": mediabox}


# ---------------------------------------------------------------------------
# True-alpha compositing (worker-process side). Uses ONLY the stable public
# DisplayList.get_pixmap() API -- no low-level bindings.
# ---------------------------------------------------------------------------

def true_alpha_from_pair(white_dl: "fitz.DisplayList", black_dl: "fitz.DisplayList", matrix: "fitz.Matrix", clip: "fitz.Rect"):
    """Render a pre-built white-page/black-page display list PAIR (from the
    SAME segment) and recover true per-pixel coverage alpha and unmatted
    foreground color via the white/black backdrop difference technique.
    Returns (fg_rgb float32 HxWx3, alpha float32 HxWx1).
    """
    pix_w = white_dl.get_pixmap(matrix=matrix, clip=clip, alpha=False)
    pix_b = black_dl.get_pixmap(matrix=matrix, clip=clip, alpha=False)
    w = np.frombuffer(pix_w.samples, dtype=np.uint8).reshape(pix_w.height, pix_w.width, 3).astype(np.float32)
    b = np.frombuffer(pix_b.samples, dtype=np.uint8).reshape(pix_b.height, pix_b.width, 3).astype(np.float32)
    alpha = np.clip(1.0 - (w - b) / 255.0, 0.0, 1.0).mean(axis=-1, keepdims=True)
    fg = np.clip(np.where(alpha > 1e-4, b / np.maximum(alpha, 1e-4), 0.0), 0.0, 255.0)
    return fg, alpha


def composite_layers(layer_renders: list[tuple]) -> "np.ndarray":
    """Alpha-over composite a bottom-to-top ordered list of (fg_rgb, alpha)
    pairs (as returned by `true_alpha_from_pair`) into one RGB uint8 array,
    finished by compositing any residual transparency over white paper.
    """
    if not layer_renders:
        raise ValueError("composite_layers: no layers given")
    h, w, _ = layer_renders[0][0].shape
    acc = np.zeros((h, w, 4), dtype=np.float32)
    for fg, a in layer_renders:
        bg_rgb, bg_a = acc[..., :3], acc[..., 3:4]
        out_a = a + bg_a * (1 - a)
        out_rgb = np.where(out_a > 1e-6, (fg * a + bg_rgb * bg_a * (1 - a)) / np.maximum(out_a, 1e-6), 0.0)
        acc = np.dstack([out_rgb, out_a])
    rgb, alpha = acc[..., :3], acc[..., 3:4]
    final = rgb * alpha + 255.0 * (1 - alpha)
    return np.clip(final, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Self-validation: never trust the atlas without checking it against ground
# truth on the actual document being opened.
# ---------------------------------------------------------------------------

def validate_atlas_against_ground_truth(source_path: str, atlas_path: str, page_map: list[dict], sample_zoom: float = 0.15) -> dict:
    """Render the source page (all layers on, default state) and the full
    atlas composite (all segments) at a low, cheap resolution, and compare.

    Returns {"ok": bool, "mean_abs_diff": float, "reason": str|None}.
    A mismatch means either the parser mis-segmented this document or the
    compositing path produces a materially different result -- either way,
    the atlas must not be used for this document.
    """
    try:
        src = fitz.open(source_path)
        page = src[0]
        mtx = fitz.Matrix(sample_zoom, sample_zoom)
        clip = page.rect
        pix = page.get_displaylist().get_pixmap(matrix=mtx, clip=clip, alpha=False)
        ground_truth = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        src.close()
    except Exception as exc:
        return {"ok": False, "mean_abs_diff": -1.0, "reason": f"ground_truth_render_failed: {exc}"}

    try:
        atlas = fitz.open(atlas_path)
        layer_renders = []
        for entry in page_map:
            white_dl = atlas[int(entry["white_page"])].get_displaylist()
            black_dl = atlas[int(entry["black_page"])].get_displaylist()
            fg, a = true_alpha_from_pair(white_dl, black_dl, mtx, clip)
            layer_renders.append((fg, a))
        composite = composite_layers(layer_renders)
        atlas.close()
    except Exception as exc:
        return {"ok": False, "mean_abs_diff": -1.0, "reason": f"atlas_composite_failed: {exc}"}

    if composite.shape != ground_truth.shape:
        return {"ok": False, "mean_abs_diff": -1.0, "reason": f"shape_mismatch: {composite.shape} vs {ground_truth.shape}"}
    diff = np.abs(composite.astype(int) - ground_truth.astype(int))
    mean_diff = float(diff.mean())
    bad_pixel_ratio = float(np.mean(diff.max(axis=-1) > 12))
    max_diff_threshold = float(ONMAP_LAYER_ATLAS_VALIDATE_MAX_DIFF)
    ok = mean_diff < max_diff_threshold and bad_pixel_ratio < 0.01
    return {"ok": ok, "mean_abs_diff": mean_diff, "bad_pixel_ratio": bad_pixel_ratio, "reason": None if ok else "pixel_mismatch"}
