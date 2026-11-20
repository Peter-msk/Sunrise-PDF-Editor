from __future__ import annotations

import shutil
import tempfile

from ...practical_tools import _guard as _guard_lossless_pdf_export

from ._imports import *


class FileMergeMixin:
    def _find_open_work_doc_for_merge(self, raw_path: str):
        target_key = secure_path_key(raw_path)
        for work_doc in getattr(self, "work_docs", []) or []:
            existing_raw = str(getattr(work_doc, "raw_source_path", "") or getattr(work_doc, "path", "") or "")
            if existing_raw and secure_path_key(existing_raw) == target_key and getattr(work_doc, "doc", None) is not None:
                return work_doc
        return None

    def _open_merge_source(
        self,
        raw_path: str,
        owned_docs: list[fitz.Document],
        secure_sources: list,
    ) -> fitz.Document:
        path_obj = Path(raw_path)
        open_work_doc = self._find_open_work_doc_for_merge(raw_path)
        if open_work_doc is not None and getattr(open_work_doc, "doc", None) is not None:
            try:
                doc_bytes = open_work_doc.doc.tobytes()
                if doc_bytes:
                    cloned = fitz.open(stream=doc_bytes, filetype="pdf")
                    owned_docs.append(cloned)
                    return cloned
            except Exception as exc:
                raise RuntimeError("편집 중인 PDF의 병합용 복사본을 확보하지 못했습니다.") from exc

        src: fitz.Document | None = None
        normal_error: Exception | None = None
        try:
            if bool(SECURE_DIRECT_READ_FORCE):
                raise RuntimeError("secure direct-read forced by SPE_SECURE_DIRECT_READ_FORCE")
            src = fitz.open(raw_path)
        except Exception as exc:
            normal_error = exc
            if src is not None:
                try:
                    src.close()
                except Exception:
                    pass
                src = None

        if src is None:
            if not bool(SECURE_DIRECT_READ_ENABLED):
                raise normal_error or RuntimeError(f"PDF 열기에 실패했습니다: {path_obj.name}")
            secure_result = open_secure_pdf(raw_path, normal_error=normal_error)
            src = secure_result.document
            secure_sources.append(secure_result.source)

        owned_docs.append(src)
        if getattr(src, "needs_pass", False):
            auth_fn = getattr(self, "_authenticate_pdf_for_open", None)
            unlocked = False
            if callable(auth_fn):
                unlocked = bool(auth_fn(src, path_obj))
            if not unlocked:
                raise RuntimeError(f"암호가 설정된 PDF의 잠금을 해제하지 못했습니다: {path_obj.name}")
        return src

    @staticmethod
    def _insert_source_into_merged(merged: fitz.Document, src: fitz.Document) -> list[str]:
        """Insert pages, repair supported links, report *unresolved* links.

        PyMuPDF intentionally omits LINK_NAMED links while copying. A missing
        link is not necessarily a broken PDF, and should not discard all
        pages. The caller must explicitly approve any omissions before saving.
        Ordinary URI/GOTO links are recovered where the destination is known.
        """
        before_count = int(merged.page_count)
        src_pages = int(src.page_count)
        source_links = [list(src.load_page(i).get_links()) for i in range(src_pages)]
        merged.insert_pdf(src, links=True, annots=True)
        if int(merged.page_count) != before_count + src_pages:
            raise RuntimeError("PDF 병합 중 페이지 수가 일치하지 않습니다.")

        def signature(link, offset=0):
            rect = link.get('from')
            location = tuple(round(float(n), 2) for n in rect) if rect is not None else ()
            kind = int(link.get('kind', -1))
            if kind == fitz.LINK_GOTO:
                return kind, location, int(link.get('page', -1)) + offset
            if kind == fitz.LINK_URI:
                return kind, location, str(link.get('uri', ''))
            if kind in (fitz.LINK_GOTOR, fitz.LINK_LAUNCH):
                return kind, location, str(link.get('file', '')), str(link.get('to', ''))
            return kind, location, str(link.get('to', ''))

        warnings: list[str] = []
        for index, originals in enumerate(source_links):
            original = src.load_page(index)
            copied = merged.load_page(before_count + index)
            if sum(1 for _ in (original.annots() or ())) != sum(1 for _ in (copied.annots() or ())):
                raise RuntimeError(f"병합 {index + 1}쪽의 주석 보존 검증에 실패했습니다.")
            retained = [signature(link) for link in copied.get_links()]
            for link in originals:
                wanted = signature(link, before_count)
                if wanted in retained:
                    retained.remove(wanted)
                    continue
                kind = int(link.get('kind', -1))
                repair = {'kind': kind, 'from': link.get('from')}
                if kind == fitz.LINK_URI and link.get('uri'):
                    repair['uri'] = link['uri']
                elif kind == fitz.LINK_GOTO and 0 <= int(link.get('page', -1)) < src_pages:
                    repair.update(page=int(link['page']) + before_count,
                                  to=link.get('to', fitz.Point(0, 0)),
                                  zoom=link.get('zoom', 0))
                elif kind == fitz.LINK_NAMED:
                    # Standard PDF named navigation actions can be converted
                    # to page links without altering the source document.
                    named = str(link.get('nameddest', '') or '')
                    nav = {
                        'FirstPage': 0, 'LastPage': src_pages - 1,
                        'NextPage': index + 1, 'PrevPage': index - 1,
                    }
                    destination = int(link.get('page', -1))
                    if not 0 <= destination < src_pages:
                        destination = nav.get(named, -1)
                    if 0 <= destination < src_pages:
                        repair.update(kind=fitz.LINK_GOTO,
                                      page=destination + before_count,
                                      to=fitz.Point(0, 0), zoom=0)
                    else:
                        warnings.append(f"병합 {index + 1}쪽: 이름 기반 링크 ({named or '미확인'})")
                        continue
                else:
                    warnings.append(f"병합 {index + 1}쪽: 목적지를 해석할 수 없는 링크 1개")
                    continue
                try:
                    copied.insert_link(repair)
                    copied = merged.reload_page(copied)
                    if signature(repair) not in [signature(item) for item in copied.get_links()]:
                        raise RuntimeError('link not present after insert')
                except Exception:
                    warnings.append(f"병합 {index + 1}쪽: 링크 복원 불가 1개")
        return warnings

    @staticmethod
    def _serialize_merged_pdf_bytes(merged: fitz.Document) -> bytes:
        for kwargs in (
            {"garbage": 4, "deflate": True},
            {"garbage": 1, "deflate": True},
            {"garbage": 0, "deflate": False},
        ):
            try:
                payload = merged.tobytes(**kwargs)
                if payload and len(payload) > 0:
                    return bytes(payload)
            except Exception:
                continue
        raise RuntimeError("병합 PDF 데이터를 생성하지 못했습니다.")

    @staticmethod
    def _write_merged_pdf_bytes(pdf_bytes: bytes, out_path: Path, temp_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            temp_path.write_bytes(pdf_bytes)
            # Never bypass an unsuccessful atomic replacement with a direct
            # write, which could truncate an existing destination on failure.
            os.replace(temp_path, out_path)
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                logging.exception("merge temporary output cleanup failed: %s", temp_path)

    def merge_pdfs(self) -> None:
        file_ops_mod = sys.modules.get("pdf_editor.features.file_ops")
        dialog_cls = getattr(file_ops_mod, "MergePdfDialog", None) or MergePdfDialog
        # A constructor failure occurs before the progress/merge try-block.
        # Catch it here so first-launch ribbon clicks never fail silently.
        try:
            dialog = dialog_cls(self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
        except Exception as exc:
            logging.exception("PDF merge dialog failed before opening: %s", exc)
            QMessageBox.critical(
                self, "PDF 병합 창 오류",
                "PDF 병합 창을 열 수 없습니다. 프로그램 진단 로그를 확인하세요.\n"
                f"오류 유형: {type(exc).__name__}",
            )
            return

        raw_paths = dialog.merge_paths() if hasattr(dialog, "merge_paths") else dialog.files()
        paths = [os.fspath(path) for path in raw_paths if str(path).strip()]
        if len(paths) < 2:
            return
        out_raw = str(dialog.output_path() or "").strip()
        if not out_raw:
            return
        out_path = Path(out_raw)
        if out_path.suffix.lower() != ".pdf":
            out_path = out_path.with_suffix(".pdf")
        if not out_path.is_absolute():
            out_path = Path(paths[0]).parent / out_path

        protected_out = self._protected_pdf_output_path(
            out_path,
            operation_name="PDF 병합",
            source_paths=[Path(path) for path in paths],
            protect_open_documents=True,
        )
        if protected_out is None:
            return
        out_path = protected_out
        open_after = bool(dialog.open_after_create()) if hasattr(dialog, "open_after_create") else False

        merged: fitz.Document | None = None
        owned_docs: list[fitz.Document] = []
        secure_sources: list = []
        progress: QProgressDialog | None = None
        user_canceled = False
        temp_path = out_path.with_name(f".{out_path.stem}.merge_{uuid.uuid4().hex}.tmp.pdf")
        fallback_temp_path: Path | None = None
        expected_pages = 0
        merged_toc: list[list] = []
        unresolved_links: list[str] = []
        try:
            merged = fitz.open()
            progress = QProgressDialog("PDF 병합 준비 중...", "취소", 0, len(paths) + 1, self)
            progress.setWindowTitle("PDF 병합")
            progress.setMinimumDuration(500)
            progress.setAutoClose(False)
            progress.setAutoReset(False)

            def _on_cancel() -> None:
                nonlocal user_canceled
                user_canceled = True

            progress.canceled.connect(_on_cancel)

            for index, path_str in enumerate(paths):
                progress.setLabelText(f"PDF 추가 중... ({index + 1}/{len(paths)})\n{Path(path_str).name}")
                progress.setValue(index)
                # Modeless progress dialogs require event pumping to deliver
                # the cancel signal while a synchronous batch is running.
                QApplication.processEvents()
                if user_canceled:
                    return
                src = self._open_merge_source(path_str, owned_docs, secure_sources)
                self._validate_opened_pdf_document(src, Path(path_str))
                _guard_lossless_pdf_export(src, "PDF 병합")
                # A source outline is document-level data, not carried by
                # insert_pdf(). Rebase each source bookmark to the new pages.
                for level, title, page in src.get_toc():
                    merged_toc.append([level, title, page + expected_pages if page > 0 else page])
                if index == 0:
                    merged.set_metadata({k: v for k, v in src.metadata.items()
                                         if k in {"title", "author", "subject", "keywords", "creator", "producer"} and v})
                expected_pages += int(src.page_count)
                unresolved_links.extend(self._insert_source_into_merged(merged, src) or [])

            if unresolved_links:
                details = "\n".join(unresolved_links[:8])
                answer = QMessageBox.question(
                    self, "병합 링크 호환성 안내",
                    "일부 특수 링크를 PDF 엔진이 이전할 수 없습니다.\n"
                    "페이지·문서·기타 링크는 그대로 병합할 수 있습니다.\n\n"
                    f"{details}\n\n해당 링크를 제외하고 병합을 계속하시겠습니까?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return

            if expected_pages <= 0 or int(merged.page_count) != expected_pages:
                raise RuntimeError(f"병합 페이지 수 검증 실패: 예상 {expected_pages}쪽 / 생성 {merged.page_count}쪽")

            if merged_toc:
                merged.set_toc(merged_toc)
                if merged.get_toc() != merged_toc:
                    raise RuntimeError("병합 PDF의 북마크 보존 검증에 실패했습니다.")
            if user_canceled:
                return
            progress.setLabelText("병합 PDF 저장 및 무결성 확인 중...")
            progress.setValue(len(paths))

            pdf_bytes = self._serialize_merged_pdf_bytes(merged)

            merged.close()
            merged = None

            for src in owned_docs:
                try:
                    src.close()
                except Exception:
                    pass
            owned_docs.clear()
            for source in secure_sources:
                close_document_source(source)
            secure_sources.clear()

            with fitz.open(stream=pdf_bytes, filetype="pdf") as verified:
                self._validate_opened_pdf_document(verified, out_path)
                if int(verified.page_count) != expected_pages:
                    raise RuntimeError(f"병합 결과 재검증 실패: 예상 {expected_pages}쪽 / 결과 {verified.page_count}쪽")

            if user_canceled:
                return
            if out_path.exists():
                accepted = QMessageBox.question(
                    self, "병합 결과 덮어쓰기 확인",
                    f"기존 결과 파일이 있습니다. 교체할까요?\n\n{out_path}",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if accepted != QMessageBox.StandardButton.Yes:
                    return
            try:
                self._write_merged_pdf_bytes(pdf_bytes, out_path, temp_path)
            except Exception:
                fallback_dir = Path.home() / "Documents"
                if not fallback_dir.exists():
                    fallback_dir = Path.home()
                alt_default = str(fallback_dir / out_path.name)
                alt_raw, _ = QFileDialog.getSaveFileName(
                    self,
                    "병합 결과 다른 위치에 저장",
                    alt_default,
                    "PDF 파일 (*.pdf)",
                )
                if not alt_raw:
                    raise
                alt_path = Path(alt_raw)
                if alt_path.suffix.lower() != ".pdf":
                    alt_path = alt_path.with_suffix(".pdf")
                protected_alt = self._protected_pdf_output_path(
                    alt_path,
                    operation_name="PDF 병합",
                    source_paths=[Path(path) for path in paths],
                    protect_open_documents=True,
                )
                if protected_alt is None:
                    return
                out_path = protected_alt
                if out_path.exists():
                    consent = QMessageBox.question(
                        self, "병합 결과 덮어쓰기 확인",
                        f"기존 결과 파일이 있습니다. 교체할까요?\n\n{out_path}",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    )
                    if consent != QMessageBox.StandardButton.Yes:
                        return
                fallback_temp_path = out_path.with_name(f".{out_path.stem}.merge_{uuid.uuid4().hex}.tmp.pdf")
                self._write_merged_pdf_bytes(pdf_bytes, out_path, fallback_temp_path)

            if hasattr(self, "_finish_progress_dialog"):
                self._finish_progress_dialog(progress, final_value=len(paths) + 1)
            else:
                progress.setValue(len(paths) + 1)
                progress.close()
            progress = None

            if hasattr(self, "add_recent_file"):
                try:
                    self.add_recent_file(out_path)
                except Exception:
                    pass
            if hasattr(self, "add_history"):
                try:
                    self.add_history(f"PDF 병합 완료: {out_path.name} ({len(paths)}개 문서, {expected_pages}쪽)")
                except Exception:
                    pass
            if open_after and hasattr(self, "_open_one_pdf"):
                try:
                    self._open_one_pdf(out_path)
                    if getattr(self, "work_docs", None):
                        self.set_active_document(len(self.work_docs) - 1)
                except Exception:
                    logging.exception("open merged pdf failed: %s", out_path)

            QMessageBox.information(self, "병합 완료", f"저장 완료:\n{out_path}")
        except Exception as exc:
            if progress is not None:
                if hasattr(self, "_finish_progress_dialog"):
                    self._finish_progress_dialog(progress)
                else:
                    try:
                        progress.close()
                    except Exception:
                        pass
                progress = None
            logging.exception("PDF merge failed: %s", exc)
            QMessageBox.critical(self, "PDF 병합 실패", str(exc))
        finally:
            try:
                if merged is not None:
                    merged.close()
            except Exception:
                pass
            for src in owned_docs:
                try:
                    src.close()
                except Exception:
                    pass
            for source in secure_sources:
                close_document_source(source)
            for candidate in (temp_path, fallback_temp_path):
                if candidate is not None:
                    try:
                        if candidate.exists():
                            candidate.unlink()
                    except Exception:
                        logging.exception("merge temp cleanup failed: %s", candidate)
            if progress is not None:
                if hasattr(self, "_finish_progress_dialog"):
                    self._finish_progress_dialog(progress)
                else:
                    try:
                        progress.close()
                    except Exception:
                        pass
