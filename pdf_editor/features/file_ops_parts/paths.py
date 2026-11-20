from __future__ import annotations

from ._imports import *


class FilePathPolicyMixin:
    @staticmethod
    def _path_key(path: Path | str) -> str:
        """Return a stable, case-insensitive key for output collision checks."""
        try:
            return secure_path_key(os.fspath(path))
        except Exception:
            candidate = Path(path)
            return os.path.normcase(os.path.abspath(str(candidate))).casefold()

    def _next_available_output_path(
        self,
        raw_path: Path | str,
        reserved_paths: set[str] | None = None,
    ) -> Path:
        """Return a non-existing output path without overwriting prior results.

        Folder-based batch commands do not show the operating system's normal
        overwrite confirmation.  Re-running those commands must therefore keep
        existing user files and choose ``_2``, ``_3`` ... automatically.
        ``reserved_paths`` prevents collisions between outputs planned in the
        same batch before they are all written.
        """
        candidate = Path(raw_path)
        reserved = reserved_paths if reserved_paths is not None else set()
        if not candidate.exists() and self._path_key(candidate) not in reserved:
            return candidate
        counter = 2
        while True:
            numbered = candidate.with_name(f"{candidate.stem}_{counter}{candidate.suffix}")
            if not numbered.exists() and self._path_key(numbered) not in reserved:
                return numbered
            counter += 1

    def _protected_pdf_output_path(
        self,
        raw_path: Path | str,
        *,
        operation_name: str,
        source_paths: Iterable[Path | str] = (),
        protect_open_documents: bool = True,
    ) -> Path | None:
        """Normalize a PDF output path and reject every original/open PDF collision.

        Sunrise Group policy forbids direct overwrite of original PDFs.  The
        check also covers other PDFs currently open in the workspace because
        replacing one behind an active document can invalidate its file handle
        and silently discard unsaved work.
        """
        out_path = Path(raw_path)
        if out_path.suffix.lower() != ".pdf":
            out_path = out_path.with_suffix(".pdf")
        protected: list[Path | str] = list(source_paths or ())
        if protect_open_documents:
            for work_doc in list(getattr(self, "work_docs", []) or []):
                try:
                    protected.append(work_doc.path)
                except Exception:
                    continue
        output_key = self._path_key(out_path)
        for source in protected:
            if output_key == self._path_key(source):
                QMessageBox.warning(
                    self,
                    operation_name,
                    "결과 파일을 원본 또는 현재 열려 있는 PDF와 같은 경로에 저장할 수 없습니다.\n"
                    "원본 보호를 위해 다른 파일명을 지정하세요.",
                )
                return None
        return out_path

    @staticmethod
    def _validate_opened_pdf_document(doc: fitz.Document, path: Path) -> None:
        """Reject structurally unusable PDFs before they enter the workspace.

        MuPDF can repair a truncated cross-reference table and still report a
        plausible page count.  Such a document may fail later during thumbnail
        generation, search, or save.  Normal PDFs get a lightweight boundary
        check; repaired PDFs get a complete page-tree/xref check.
        """
        page_count = int(getattr(doc, "page_count", 0) or 0)
        if page_count <= 0:
            raise RuntimeError(f"페이지가 없거나 손상된 PDF입니다: {path.name}")

        xref_length = int(doc.xref_length() or 0)
        repaired = bool(getattr(doc, "is_repaired", False))
        indexes = range(page_count) if repaired else sorted({0, page_count - 1})
        for page_index in indexes:
            try:
                page_xref = int(doc.page_xref(page_index))
                if page_xref <= 0 or (xref_length > 0 and page_xref >= xref_length):
                    raise RuntimeError(
                        f"페이지 트리 참조가 유효하지 않습니다 ({page_index + 1}쪽, xref={page_xref})."
                    )
                page = doc.load_page(page_index)
                rect = page.rect
                if not all(math.isfinite(float(value)) for value in (rect.x0, rect.y0, rect.x1, rect.y1)):
                    raise RuntimeError(f"페이지 크기 정보가 유효하지 않습니다 ({page_index + 1}쪽).")
                if rect.width <= 0 or rect.height <= 0:
                    raise RuntimeError(f"페이지 크기가 0 이하입니다 ({page_index + 1}쪽).")
            except Exception as exc:
                raise RuntimeError(f"손상된 PDF 페이지 구조를 확인했습니다: {path.name} / {exc}") from exc
