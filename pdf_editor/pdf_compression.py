"""Non-destructive, size-aware PDF optimization for attachment workflows.

No Qt imports. Only the editor-owned in-memory PDF is read. All tentative PDFs
are saved to private temporary files and checked before a single final publish.
Never overwrite an existing output (or the source) without an explicit decision.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import os
import tempfile
import uuid
from io import BytesIO
from typing import Any

import fitz


class CompressionNotBeneficial(RuntimeError):
    """Raised when the requested PDF is already at least as small as every candidate."""


class CompressionSafetyError(RuntimeError):
    """Raised for PDFs which cannot be safely rewritten by this workflow."""


@dataclass(frozen=True)
class CompressionResult:
    output_path: Path
    initial_bytes: int
    output_bytes: int
    page_count: int
    preset_used: str
    target_bytes: int | None
    attempted: tuple[str, ...]
    protected_features: tuple[str, ...]

    @property
    def saved_bytes(self) -> int:
        return self.initial_bytes - self.output_bytes

    @property
    def reduction_pct(self) -> float:
        return 100.0 * self.saved_bytes / self.initial_bytes if self.initial_bytes else 0.0

    @property
    def target_met(self) -> bool | None:
        return self.output_bytes <= self.target_bytes if self.target_bytes is not None else None


def _pdf_value(value: Any) -> Any:
    """Compare document semantics, not xref IDs that saving may renumber."""
    if isinstance(value, (fitz.Point, fitz.Rect, fitz.IRect, fitz.Quad)):
        return tuple(round(float(part), 5) for part in value)
    if isinstance(value, dict):
        return tuple(sorted((str(key), _pdf_value(item)) for key, item in value.items()
                            if key not in {"xref", "id"}))
    if isinstance(value, (list, tuple)):
        return tuple(_pdf_value(item) for item in value)
    return value


def _feature_counts(doc: fitz.Document) -> dict[str, Any]:
    """Record *meaningful* structure rather than counts that can hide corruption.

    Image pixels are deliberately not compared: compression is permitted to
    downsample eligible photographs, but must preserve all non-image content.
    """
    ocgs = doc.get_ocgs() if hasattr(doc, "get_ocgs") else {}
    attachments = []
    if hasattr(doc, "embfile_names"):
        for name in doc.embfile_names():
            contents = doc.embfile_get(name)
            info = doc.embfile_info(name)
            attachments.append((name, hashlib.sha256(contents).hexdigest(),
                                _pdf_value({key: value for key, value in info.items() if key != "length"})))
    toc = []
    for level, title, page, dest in doc.get_toc(simple=False):
        toc.append((int(level), str(title), int(page), _pdf_value(dest)))
    annotations = []
    widgets = []
    links = []
    geometry = []
    for idx in range(doc.page_count):
        page = doc.load_page(idx)
        geometry.append((_pdf_value(page.mediabox), _pdf_value(page.cropbox),
                         int(page.rotation)))
        annotations.append(tuple((tuple(annot.type), _pdf_value(annot.rect),
                                  _pdf_value(annot.info), _pdf_value(annot.colors),
                                  float(annot.opacity))
                                 for annot in (page.annots() or ())))
        widgets.append(tuple((widget.field_name, widget.field_value,
                              int(widget.field_type), _pdf_value(widget.rect))
                             for widget in (page.widgets() or ())))
        links.append(tuple(_pdf_value(link) for link in page.get_links()))
    # OCG resource IDs can be renumbered in a garbage-collecting save; preserve
    # their descriptive state but compare no internal XRef numbering.
    ocg_descriptions = tuple(sorted((_pdf_value(info) for info in ocgs.values()), key=repr))
    return {
        "pages": int(doc.page_count),
        "geometry": tuple(geometry),
        "ocgs": ocg_descriptions,
        "attachments": tuple(attachments),
        "toc": tuple(toc),
        "annotations": tuple(annotations),
        "widgets": tuple(widgets),
        "links": tuple(links),
        "metadata": _pdf_value(doc.metadata),
    }


def _save_options() -> dict[str, Any]:
    return dict(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1)



def _semantic_snapshot(doc: fitz.Document) -> tuple[tuple[str, tuple], ...]:
    """Capture true text content and font families, not volatile PDF aliases.

    A lossless PDF save may legitimately rename internal /F0, /F1 resource
    aliases or font subset prefixes. Those are not user-visible text changes.
    Preserve Unicode exactly and compare substantive font families/types.
    """
    def canonical_font_name(name: str) -> str:
        name = str(name)
        prefix, sep, family = name.partition('+')
        return family if sep and len(prefix) == 6 and prefix.isupper() else name

    results = []
    for index in range(doc.page_count):
        page = doc.load_page(index)
        fonts = tuple(sorted((str(item[2]), canonical_font_name(item[3]))
                             for item in page.get_fonts(full=False)))
        results.append((page.get_text(sort=False), fonts))
    return tuple(results)


def _recompress_photo_streams(baseline: Path, candidate: Path, *,
                              longest_edge: int, quality: int) -> bool:
    """Re-encode eligible image XRefs individually, without PDF font rewrites.

    Images with transparency/masks, unusual color modes or layered content are
    deliberately skipped. A later full semantic verification is mandatory.
    """
    from PIL import Image, ImageOps

    changed = False
    # Duplicated image streams may have distinct XRefs after merging PDFs.
    # Reuse the JPEG encoding for byte-identical source streams only. Bound
    # resident cache bytes to prevent growth on long scanned documents.
    encoded_stream_cache: dict[tuple[int, int, bytes], bytes | None] = {}
    encoded_cache_bytes = 0
    max_encoded_cache_bytes = 32 * 1024 * 1024
    max_encoded_cache_entries = 512
    with fitz.open(baseline) as working:
        seen: set[int] = set()
        for page in working:
            for image_info in page.get_images(full=True):
                xref, mask_xref = int(image_info[0]), int(image_info[1])
                if xref in seen or mask_xref:
                    continue
                seen.add(xref)
                # PyMuPDF already returns each XRef's dimensions in the
                # image table. Avoid extracting/decoding streams which cannot
                # satisfy the selected resolution policy.
                listed_w = int(image_info[2]) if len(image_info) > 3 else 0
                listed_h = int(image_info[3]) if len(image_info) > 3 else 0
                if listed_w > 0 and listed_h > 0 and (
                    min(listed_w, listed_h) < 800 or
                    max(listed_w, listed_h) <= longest_edge or
                    listed_w * listed_h > 60_000_000
                ):
                    continue
                data = working.extract_image(xref)
                width, height = int(data['width']), int(data['height'])
                if min(width, height) < 800 or max(width, height) <= longest_edge:
                    continue
                # Avoid decoding hostile 100MP+ images in company workflows.
                if width * height > 60_000_000:
                    continue
                original_image = data['image']
                # Width/height and original bytes identify the raster input;
                # quality and edge limit are constant throughout this pass.
                stream_key = (width, height, hashlib.sha256(original_image).digest())
                cached = encoded_stream_cache.get(stream_key, ...)
                if cached is not ...:
                    if cached is None:
                        continue
                    page.replace_image(xref, stream=cached)
                    changed = True
                    continue
                with Image.open(BytesIO(original_image)) as input_image:
                    if input_image.mode not in ('RGB', 'L') or 'transparency' in input_image.info:
                        continue
                    # A PDF image stream usually has no EXIF orientation.
                    # exif_transpose() makes a *full-resolution pixel copy* even
                    # when no rotation is needed. Work directly on the decoder
                    # image in that common case; thumbnail() can then use JPEG
                    # draft/reduce before a full-size RGB buffer is allocated.
                    orientation = input_image.getexif().get(274, 1)
                    if orientation in (2, 3, 4, 5, 6, 7, 8):
                        photo = ImageOps.exif_transpose(input_image)
                    else:
                        photo = input_image
                    photo.thumbnail((longest_edge, longest_edge), Image.Resampling.LANCZOS)
                    # Avoid another megapixel allocation when RGB is already
                    # the encoder's native input mode. Gray input remains
                    # explicitly converted as in R29 for output compatibility.
                    if photo.mode != 'RGB':
                        photo = photo.convert('RGB')
                    with BytesIO() as data_out:
                        photo.save(data_out, format='JPEG', quality=quality,
                                   optimize=True, subsampling=0)
                        encoded = data_out.getvalue()
                # Never increase image stream size just to report a result.
                if len(encoded) >= len(original_image):
                    if len(encoded_stream_cache) < max_encoded_cache_entries:
                        encoded_stream_cache[stream_key] = None
                    continue
                if (len(encoded_stream_cache) < max_encoded_cache_entries and
                        encoded_cache_bytes + len(encoded) <= max_encoded_cache_bytes):
                    encoded_stream_cache[stream_key] = encoded
                    encoded_cache_bytes += len(encoded)
                page.replace_image(xref, stream=encoded)
                changed = True
        if changed:
            working.save(str(candidate), garbage=1, deflate=True,
                         deflate_images=True, deflate_fonts=False, use_objstms=0)
    return changed


def _check_pdf(candidate: Path, expected: dict[str, Any],
               semantics: tuple[tuple[str, tuple], ...] | None = None) -> None:
    if not candidate.is_file() or candidate.stat().st_size <= 0:
        raise CompressionSafetyError("압축 결과 파일이 생성되지 않았습니다.")
    with fitz.open(candidate) as opened:
        if opened.needs_pass:
            raise CompressionSafetyError("암호화된 결과는 자동 검증할 수 없습니다.")
        actual = _feature_counts(opened)
        if actual != expected:
            differences = [k for k in expected if actual.get(k) != expected[k]]
            raise CompressionSafetyError("압축 후 구조가 달라졌습니다: " + ", ".join(differences))
        if semantics is not None:
            actual_semantics = _semantic_snapshot(opened)
            if actual_semantics != semantics:
                changed_pages = [str(i + 1) for i, (a, b) in
                                 enumerate(zip(semantics, actual_semantics)) if a != b]
                raise CompressionSafetyError(
                    "압축 후 텍스트 또는 글꼴이 변경됐습니다 (페이지: "
                    + ", ".join(changed_pages[:20]) + "). 결과 저장을 차단했습니다."
                )
        # At minimum verify that every page can be loaded and its geometry remains valid.
        for idx in range(opened.page_count):
            if opened.load_page(idx).rect.is_empty:
                raise CompressionSafetyError(f"{idx+1}페이지 크기가 유효하지 않습니다.")


def compress_pdf_copy(
    source: fitz.Document,
    output_path: Path | str,
    *,
    preset: str = "balanced",
    target_mb: float | None = 10.0,
    protected_paths: tuple[Path | str, ...] = (),
    reference_bytes: int | None = None,
) -> CompressionResult:
    """Create a smaller *new* PDF, retaining pages, OCGs, forms, annotations etc.

    Presets: ``lossless``, ``balanced``, ``strong``. Image recompression is
    automatically disabled for layered PDFs. A target is advisory, never a
    promise; if no candidate shrinks the document, no output file is published.
    """
    if preset not in {"lossless", "balanced", "strong"}:
        raise ValueError("압축 방식이 유효하지 않습니다.")
    dest = Path(output_path).absolute()
    if dest.suffix.lower() != ".pdf":
        raise ValueError("PDF 파일(.pdf)을 지정하세요.")
    if dest.exists():
        raise FileExistsError(f"기존 파일을 덮어쓰지 않습니다: {dest}")
    for protected in protected_paths:
        if os.path.normcase(str(Path(protected).absolute())).casefold() == os.path.normcase(str(dest)).casefold():
            raise CompressionSafetyError("원본 또는 열린 PDF와 같은 경로에는 저장할 수 없습니다.")
    if not source.is_pdf or source.page_count < 1:
        raise CompressionSafetyError("유효한 PDF 문서가 아닙니다.")
    if source.needs_pass:
        raise CompressionSafetyError("암호화된 PDF는 인증 상태와 권한을 확인한 후 별도 처리해야 합니다.")
    if int(source.get_sigflags() or 0) > 0:
        raise CompressionSafetyError("전자서명 필드가 있는 PDF는 압축 재저장 시 서명이 무효화될 수 있어 지원하지 않습니다.")
    expected = _feature_counts(source)
    semantics = _semantic_snapshot(source)
    layered = bool(expected["ocgs"])
    protected_features = tuple(label for flag, label in (
        (layered, "OCG 레이어"),
        (bool(expected["attachments"]), "첨부파일"),
        (any(expected["widgets"]), "양식"),
        (any(expected["annotations"]), "주석"),
        (bool(expected["toc"]), "북마크"),
    ) if flag)
    if target_mb is not None and (not isinstance(target_mb, (int, float))
                                  or not math.isfinite(target_mb) or target_mb <= 0):
        raise ValueError("목표 용량은 유한한 양수여야 합니다.")
    target_bytes = int(target_mb * 1024 * 1024) if target_mb is not None else None
    if target_bytes is not None and target_bytes < 1:
        raise ValueError("목표 용량은 0MB보다 커야 합니다.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    attempted: list[str] = []
    # Use destination filesystem for atomic publish; never touch the source.
    with tempfile.TemporaryDirectory(prefix=".sunrise_pdf_compress_", dir=dest.parent) as temporary:
        root = Path(temporary)
        baseline = root / "working_lossless.pdf"
        # G18: MuPDF's aggressive garbage/object-stream rewrite can change
        # legacy CID/Hancom font mapping in otherwise valid PDFs. Try safe
        # serialization policies rather than rejecting the whole PDF on the
        # first optimization attempt. Every candidate still undergoes full
        # structure and Unicode validation before use.
        safe_variants = (
            _save_options(),
            dict(garbage=1, deflate=True, deflate_images=True,
                 deflate_fonts=False, use_objstms=0),
            dict(garbage=0, deflate=True, deflate_images=False,
                 deflate_fonts=False, use_objstms=0),
        )
        last_error = None
        for option_index, options in enumerate(safe_variants):
            candidate_baseline = root / f"lossless_policy_{option_index}.pdf"
            try:
                source.save(str(candidate_baseline), **options)
                _check_pdf(candidate_baseline, expected, semantics)
                attempted.append(f"lossless-policy-{option_index + 1}:verified")
                baseline = candidate_baseline
                # Do not serialize large PDFs three times when the first
                # verified method already preserves everything.
                break
            except (CompressionSafetyError, ValueError, RuntimeError) as exc:
                last_error = exc
                attempted.append(f"lossless-policy-{option_index + 1}:rejected")
        if not baseline.exists():
            raise CompressionSafetyError(
                "PDF의 글자·문서 구조를 보존하는 안전한 압축 방법을 찾지 못했습니다. "
                "원본은 변경되지 않았습니다. " + str(last_error or "")
            )
        initial_bytes = baseline.stat().st_size
        chosen = baseline
        chosen_preset = "lossless"
        attempted.append("lossless")
        # A source may contain both editable content and large compressed scans.
        # Only image streams are rewritten; vectors/text/pages are never rasterized.
        # With OCGs we stay strictly lossless to preserve On-Map output semantics.
        if preset != "lossless" and not layered:
            passes = [("balanced", 2000, 80)]
            if preset == "strong":
                passes.extend([("strong", 1500, 65), ("strong-target", 1200, 53)])
            for index, (label, longest_edge, quality) in enumerate(passes):
                if index > 0 and target_bytes is not None and chosen.stat().st_size <= target_bytes:
                    break
                candidate = root / f"candidate_{index}.pdf"
                try:
                    changed = _recompress_photo_streams(
                        baseline, candidate, longest_edge=longest_edge, quality=quality
                    )
                    if not changed:
                        attempted.append(f"{label}:no-eligible-images")
                        continue
                    # Critical: use text/font equality, not merely a successful
                    # reopening and a matching page count.
                    _check_pdf(candidate, expected, semantics)
                    attempted.append(label)
                    if candidate.stat().st_size < chosen.stat().st_size:
                        chosen = candidate
                        chosen_preset = label
                except Exception:
                    # An unsafe or unsupported lossy candidate is NEVER used.
                    # Preserve the independently verified lossless result.
                    attempted.append(f"{label}:verification-rejected")
        elif preset != "lossless" and layered:
            attempted.append("layered:lossless-only")

        # The baseline is a full current-document serialization, not the
        # original file size. If only the lossless result exists it is still a
        # useful independent optimized copy; never publish a larger optional
        # recompression candidate.
        if reference_bytes is not None and int(reference_bytes) > 0 and chosen.stat().st_size >= int(reference_bytes):
            raise CompressionNotBeneficial(
                "원본보다 작은 결과를 만들지 못했습니다. 원본이 이미 최적화됐거나 이미지가 적은 PDF일 수 있습니다."
            )
        if dest.exists():
            raise FileExistsError(f"결과 경로에 파일이 생겼습니다: {dest}")
        publish = dest.with_name(f".{dest.stem}.{uuid.uuid4().hex}.tmp.pdf")
        try:
            # Exclusive creation: protects accidental overwrite of independent
            # user files even when their name changes while compression runs.
            with open(publish, "xb") as out, open(chosen, "rb") as src:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            _check_pdf(publish, expected, semantics)
            if dest.exists():
                raise FileExistsError(f"기존 파일을 덮어쓰지 않습니다: {dest}")
            # Hard link is atomic and fails if destination exists. This avoids
            # os.replace's overwrite semantics (Windows and POSIX).
            try:
                os.link(publish, dest)
            except OSError:
                # Some corporate shares do not permit hard links. Exclusive
                # creation still protects existing files; remove any partial
                # new output if a copy fails.
                created_here = False
                try:
                    with open(dest, "xb") as out:
                        created_here = True
                        with open(publish, "rb") as src:
                            while True:
                                chunk = src.read(1024 * 1024)
                                if not chunk:
                                    break
                                out.write(chunk)
                        out.flush()
                        os.fsync(out.fileno())
                    _check_pdf(dest, expected, semantics)
                except BaseException:
                    # Never delete another process's file if exclusive creation
                    # failed before this process actually owned the output.
                    if created_here:
                        try:
                            dest.unlink(missing_ok=True)
                        except OSError:
                            pass
                    raise
        finally:
            if publish.exists():
                publish.unlink()
        return CompressionResult(dest, int(reference_bytes or initial_bytes), dest.stat().st_size,
                                 expected["pages"], chosen_preset, target_bytes,
                                 tuple(attempted), protected_features)
