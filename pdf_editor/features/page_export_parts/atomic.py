from __future__ import annotations

from ._imports import *


class PageExportAtomicMixin:
    def _save_pixmap_atomic(self, pix: fitz.Pixmap, out_path: Path | str, dpi: int, *, context: str) -> Path:
        """Write one image through a temporary peer file and atomically publish it."""
        final_path = Path(out_path)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        suffix = final_path.suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg"}:
            raise ValueError("지원하지 않는 이미지 출력 형식입니다. PNG 또는 JPEG를 지정하세요.")
        if final_path.exists():
            raise FileExistsError(f"기존 이미지를 덮어쓰지 않습니다: {final_path}")
        temp_path = final_path.with_name(f".{final_path.stem}.tmp_{uuid.uuid4().hex}{suffix}")
        try:
            pix.save(temp_path)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise RuntimeError("임시 이미지 결과가 생성되지 않았습니다.")
            if int(dpi) > 0:
                force_image_file_dpi_metadata(temp_path, int(dpi), context=context)
            # Decode the *serialized* image, not just the in-memory pixmap.
            # An image renderer may succeed while writing an unusable file.
            verified = fitz.Pixmap(str(temp_path))
            try:
                if verified.width != pix.width or verified.height != pix.height:
                    raise RuntimeError("이미지 재열기 검증에서 크기가 일치하지 않습니다.")
            finally:
                verified = None
            # Atomic no-clobber creation: a destination created after the
            # initial check must remain untouched (including batch jobs).
            os.link(temp_path, final_path)
            return final_path
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except Exception:
                logging.exception("image export temp cleanup failed: %s", temp_path)
