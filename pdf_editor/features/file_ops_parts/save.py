from __future__ import annotations

from ._imports import *


class FileSaveMixin:
    def _safe_save_document(self, work_doc: PdfWorkDocument, target_path: Path) -> None:
        """Atomic-style PDF save: write temp file first, then replace target after success."""
        target_path = target_path.with_suffix(".pdf") if target_path.suffix.lower() != ".pdf" else target_path
        if self._path_key(target_path) == self._path_key(work_doc.path):
            raise RuntimeError(
                "원본 PDF는 직접 덮어쓸 수 없습니다. 파일명에 _edited 등을 붙여 새 PDF로 저장하세요."
            )
        for other_doc in list(getattr(self, "work_docs", []) or []):
            if other_doc is work_doc:
                continue
            try:
                if self._path_key(target_path) == self._path_key(other_doc.path):
                    raise RuntimeError(
                        f"현재 열려 있는 다른 PDF를 덮어쓸 수 없습니다: {other_doc.file_name}"
                    )
            except AttributeError:
                continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target_path.with_name(f".{target_path.stem}.tmp_{uuid.uuid4().hex}.pdf")
        backup_path = target_path.with_name(f".{target_path.stem}.bak_{uuid.uuid4().hex}.pdf")
        same_path = False
        closed_for_replace = False
        try:
            work_doc.doc.save(tmp_path, garbage=4, deflate=True, clean=True)
            if tmp_path.stat().st_size <= 0:
                raise RuntimeError("임시 저장 파일이 비어 있습니다.")

            if same_path:
                # Windows에서는 열려 있는 원본 PDF 교체가 실패할 수 있으므로 교체 직전에 닫고 교체 후 다시 엽니다.
                try:
                    work_doc.doc.close()
                    closed_for_replace = True
                except Exception as exc:
                    logging.exception("document close before replace failed: %s", exc)

            if target_path.exists():
                try:
                    # Never delete a pre-existing .bak.pdf belonging to the user.
                    # A unique private rollback path belongs only to this save.
                    os.replace(target_path, backup_path)
                except Exception as exc:
                    raise RuntimeError(f"기존 파일 백업 실패: {exc}") from exc
            os.replace(tmp_path, target_path)

            if same_path or closed_for_replace:
                work_doc.doc = fitz.open(target_path)

            try:
                if backup_path.exists():
                    backup_path.unlink()
            except Exception:
                logging.exception("backup cleanup failed: %s", backup_path)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception:
                logging.exception("temp cleanup failed: %s", tmp_path)
            if backup_path.exists() and not target_path.exists():
                try:
                    os.replace(backup_path, target_path)
                except Exception:
                    logging.exception("backup restore failed: %s", backup_path)
            if closed_for_replace:
                try:
                    work_doc.doc = fitz.open(work_doc.path)
                except Exception:
                    logging.exception("document reopen after failed save failed: %s", work_doc.path)
            raise

    def _promote_secure_document_after_save(self, work_doc: PdfWorkDocument, target_path: Path) -> None:
        """Reopen an explicitly saved secure document on the normal fast path.

        The protected source mapping must remain alive while the stream-backed
        PyMuPDF document is open.  After Save As succeeds, reopening the output
        path releases that mapping and restores the ordinary high-performance
        path for all subsequent rendering.
        """
        if not bool(getattr(work_doc, "is_secure_direct", False)):
            return
        reopened = fitz.open(str(target_path))
        try:
            self._validate_opened_pdf_document(reopened, target_path)
        except Exception:
            reopened.close()
            raise
        old_doc = work_doc.doc
        try:
            old_doc.close()
        finally:
            self._release_secure_sources(work_doc)
        work_doc.doc = reopened
        work_doc.source_mode = SECURE_SOURCE_MODE_PATH
        work_doc.raw_source_path = str(target_path)
        work_doc.source_size_bytes = int(target_path.stat().st_size)
        work_doc.source_identity = secure_path_key(str(target_path))
        work_doc.secure_open_diagnostic = {}
        work_doc.secure_read_only = False
        work_doc.secure_autosave_suppressed = False
        work_doc.worker_preview_path = ""
        work_doc.worker_preview_key = ""
        work_doc.worker_preview_source_path = ""
        work_doc.snapshot_base_path = ""
        work_doc.snapshot_base_sig = ""
        work_doc.snapshot_write_incr_count = 0
        diag_event("secure_document_promoted_to_path", doc=work_doc.file_name, path=str(target_path))

    def _save_work_doc_as(self, work_doc: PdfWorkDocument) -> bool:
        last_dir = str(self.settings.value("file/save_last_dir", "", str) or "") if hasattr(self, "settings") else ""
        default_name = f"{work_doc.path.stem}_edited.pdf"
        default_path = str(Path(last_dir) / default_name) if last_dir else str(work_doc.path.parent / default_name)
        out, _ = QFileDialog.getSaveFileName(self, "PDF 저장", default_path, "PDF 파일 (*.pdf)")
        if not out:
            return False
        try:
            out_path = self._protected_pdf_output_path(
                out,
                operation_name="PDF 저장",
                source_paths=[work_doc.path],
                protect_open_documents=True,
            )
            if out_path is None:
                return False
            self._safe_save_document(work_doc, out_path)
            self._promote_secure_document_after_save(work_doc, out_path)
            work_doc.path = out_path
            try:
                if hasattr(self.settings, "setValues"):
                    self.settings.setValues({"file/save_last_dir": str(work_doc.path.parent)})
                else:
                    self.settings.setValue("file/save_last_dir", str(work_doc.path.parent))
            except Exception:
                pass
            work_doc.dirty = False
            self._refresh_tabs()
            if hasattr(self, "add_recent_file"):
                self.add_recent_file(work_doc.path)
            if hasattr(self, "add_history"):
                self.add_history(f"PDF 저장: {work_doc.path.name}")
            self.statusBar().showMessage(f"저장 완료: {work_doc.path.name}")
            return True
        except Exception as exc:
            logging.exception("save failed: %s", exc)
            QMessageBox.critical(self, "저장 실패", str(exc))
            return False

    def save_as(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        self._save_work_doc_as(doc)
