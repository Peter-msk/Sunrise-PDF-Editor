from __future__ import annotations

from ._imports import *


class ReviewSecurityHelperMixin:
    def _derived_pdf_output_path(self, raw_path: str, source_path: Path, operation_name: str) -> Path | None:
        return self._protected_pdf_output_path(
            raw_path,
            operation_name=operation_name,
            source_paths=[source_path],
            protect_open_documents=True,
        )

    def _save_pdf_atomic_copy(self, pdf_doc, out_path: Path, **save_kwargs) -> None:
        from .output_integrity import publish_pdf_no_overwrite
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.exists():
            raise FileExistsError(f"이미 존재하는 PDF 결과 파일은 덮어쓰지 않습니다: {out_path}")
        # An encrypted PDF still exposes page_count before authentication.
        # The old page-count-only check could publish an unreadable result.
        encrypted_output = save_kwargs.get("encryption") == fitz.PDF_ENCRYPT_AES_256
        verification_password = save_kwargs.get("user_pw") if encrypted_output else None
        if encrypted_output and not verification_password:
            raise ValueError("암호화 PDF 저장에는 비어 있지 않은 열람 암호가 필요합니다.")
        temp_path = out_path.with_name(f".{out_path.stem}.tmp_{uuid.uuid4().hex}.pdf")
        try:
            pdf_doc.save(temp_path, **save_kwargs)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise RuntimeError("임시 PDF 결과가 생성되지 않았습니다.")
            with fitz.open(temp_path) as verified:
                if encrypted_output:
                    if not verified.needs_pass:
                        raise RuntimeError("결과 PDF에 요청한 암호화가 적용되지 않았습니다.")
                    if not verified.authenticate(verification_password):
                        raise RuntimeError("암호화된 결과 PDF를 지정한 암호로 열 수 없습니다.")
                elif verified.needs_pass:
                    raise RuntimeError("검증할 수 없는 암호화 PDF가 생성되었습니다.")
                if int(verified.page_count) != int(pdf_doc.page_count):
                    raise RuntimeError(f"결과 페이지 수 검증 실패: 원본 {pdf_doc.page_count}쪽 / 결과 {verified.page_count}쪽")
                if verified.page_count:
                    # Loading a page verifies access, rather than just reading
                    # the unprotected page tree entry.
                    if verified.load_page(0).rect.is_empty:
                        raise RuntimeError("결과 PDF의 첫 페이지가 유효하지 않습니다.")
            publish_pdf_no_overwrite(temp_path, out_path)
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except Exception:
                logging.exception("derived PDF temp cleanup failed: %s", temp_path)

    def _safe_page_text(self, pdf_doc, page_index: int) -> str:
        try:
            return pdf_doc.load_page(page_index).get_text("text") or ""
        except Exception as exc:
            logging.exception("page text extraction failed: page=%s error=%s", page_index, exc)
            return ""
