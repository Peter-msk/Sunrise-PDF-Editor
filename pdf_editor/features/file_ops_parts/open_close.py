from __future__ import annotations

from ._imports import *


class FileOpenCloseMixin:
    def create_blank_document(self) -> None:
        """Create an unsaved, editable A4 PDF in memory, without touching user files."""
        document = None
        try:
            document = fitz.open()
            document.new_page(width=595.28, height=841.89)
            suffix = 1
            known_names = {item.file_name for item in self.work_docs}
            name = f"새_문서_{suffix}.pdf"
            while name in known_names:
                suffix += 1
                name = f"새_문서_{suffix}.pdf"
            work_doc = PdfWorkDocument(path=Path(name), doc=document, dirty=True)
            self.work_docs.append(work_doc)
            self.set_active_document(len(self.work_docs) - 1)
            if hasattr(self, "add_history"):
                self.add_history(f"새 빈 PDF 생성: {name}")
            self.statusBar().showMessage(f"새 문서: {name} · 다른 이름으로 저장하세요.", 4000)
        except Exception as exc:
            logging.exception("new blank PDF creation failed")
            if document is not None and not any(item.doc is document for item in self.work_docs):
                document.close()
            QMessageBox.critical(self, "새 빈 문서 생성 실패", str(exc))

    def open_pdfs(self) -> None:
        start_dir = str(self.settings.value("file/open_last_dir", "", str) or "") if hasattr(self, "settings") else ""
        paths, _ = QFileDialog.getOpenFileNames(self, "PDF 열기", start_dir, "PDF 파일 (*.pdf)")
        if not paths:
            return
        try:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"file/open_last_dir": str(Path(paths[-1]).parent)})
            else:
                self.settings.setValue("file/open_last_dir", str(Path(paths[-1]).parent))
        except Exception:
            pass
        for path_str in paths:
            self._open_one_pdf(Path(path_str))
        if self.work_docs:
            self.set_active_document(len(self.work_docs) - 1)

    @staticmethod
    def _authenticate_pdf_for_open(doc: fitz.Document, path: Path) -> bool:
        if not doc.needs_pass:
            return True
        password, ok = QInputDialog.getText(None, "암호 PDF", f"{path.name}\n비밀번호를 입력하세요.")
        if not ok:
            return False
        if not doc.authenticate(password):
            QMessageBox.warning(None, "암호 오류", "비밀번호가 맞지 않습니다.")
            return False
        return True

    @staticmethod
    def _release_secure_sources(work_doc: PdfWorkDocument) -> None:
        snapshot = getattr(work_doc, "secure_snapshot_source", None)
        source = getattr(work_doc, "secure_source", None)
        work_doc.secure_snapshot_source = None
        work_doc.secure_source = None
        if snapshot is source:
            snapshot = None
        close_document_source(snapshot)
        close_document_source(source)

    def _open_one_pdf(self, path: Path | str) -> None:
        # Preserve the exact Unicode path supplied by QFileDialog.  Do not call
        # resolve()/realpath() before the first open: protected virtual drives may
        # attach authorization semantics to the original path string.
        raw_path = os.fspath(path)
        path_obj = Path(raw_path)
        if path_obj.suffix.lower() != ".pdf":
            QMessageBox.warning(self, "PDF 열기", "PDF 파일만 열 수 있습니다.")
            return

        stat_size = 0
        try:
            stat_size = int(os.stat(raw_path).st_size)
            if stat_size >= LARGE_FILE_WARNING_BYTES:
                result = QMessageBox.question(
                    self,
                    "대용량 PDF 경고",
                    f"파일 크기가 큽니다.\n\n{path_obj.name}\n{stat_size / 1024 / 1024:.1f} MB\n\n계속 열까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if result != QMessageBox.StandardButton.Yes:
                    return
        except Exception as stat_exc:
            # A protected/virtual path may reject stat while still allowing an
            # approved process to CreateFileW + ReadFile.  Continue to the open
            # attempt and record the real failure boundary there.
            logging.info("pre-open stat unavailable; secure fallback remains eligible: %s / %s", raw_path, stat_exc)

        incoming_key = secure_path_key(raw_path)
        for idx, existing in enumerate(self.work_docs):
            existing_raw = str(getattr(existing, "raw_source_path", "") or existing.path)
            if secure_path_key(existing_raw) == incoming_key:
                self.set_active_document(idx)
                return

        doc: fitz.Document | None = None
        secure_source = None
        secure_diag: dict[str, Any] = {}
        source_mode = SECURE_SOURCE_MODE_PATH
        normal_error: Exception | None = None
        try:
            # Performance guard: normal files keep the exact existing path-based
            # PyMuPDF open.  No extra file copy, memory mapping, or worker policy
            # change is introduced on this successful path.
            try:
                if bool(SECURE_DIRECT_READ_FORCE):
                    raise RuntimeError("secure direct-read forced by SPE_SECURE_DIRECT_READ_FORCE")
                doc = fitz.open(raw_path)
                if not self._authenticate_pdf_for_open(doc, path_obj):
                    doc.close()
                    return
                self._validate_opened_pdf_document(doc, path_obj)
            except Exception as exc:
                normal_error = exc
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:
                        pass
                doc = None

            if doc is None:
                if not bool(SECURE_DIRECT_READ_ENABLED):
                    raise normal_error or RuntimeError("PDF 경로 열기에 실패했습니다.")
                secure_result = open_secure_pdf(raw_path, normal_error=normal_error)
                doc = secure_result.document
                secure_source = secure_result.source
                secure_diag = secure_result.diagnostic.to_dict()
                source_mode = SECURE_SOURCE_MODE_DIRECT
                stat_size = int(getattr(secure_source, "size", 0) or stat_size)
                if not self._authenticate_pdf_for_open(doc, path_obj):
                    doc.close()
                    close_document_source(secure_source)
                    return
                self._validate_opened_pdf_document(doc, path_obj)

            if doc.page_count >= LARGE_PAGE_WARNING_COUNT:
                result = QMessageBox.question(
                    self,
                    "대용량 페이지 경고",
                    f"이 PDF는 {doc.page_count}쪽입니다. 썸네일 생성과 렌더링이 느릴 수 있습니다. 계속 열까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if result != QMessageBox.StandardButton.Yes:
                    doc.close()
                    close_document_source(secure_source)
                    return

            work_doc = PdfWorkDocument(
                path=path_obj,
                doc=doc,
                source_mode=source_mode,
                raw_source_path=raw_path,
                source_size_bytes=int(stat_size or 0),
                source_identity=str(getattr(secure_source, "identity", "") or incoming_key),
                secure_source=secure_source,
                secure_open_diagnostic=secure_diag,
                secure_read_only=bool(source_mode == SECURE_SOURCE_MODE_DIRECT),
                secure_autosave_suppressed=bool(source_mode == SECURE_SOURCE_MODE_DIRECT),
            )
            if hasattr(self, "prepare_onmap_document"):
                self.prepare_onmap_document(work_doc)
            self.work_docs.append(work_doc)
            if hasattr(self, "add_recent_file") and (source_mode != SECURE_SOURCE_MODE_DIRECT or bool(SECURE_RECENT_FILE_PATH_ENABLED)):
                self.add_recent_file(path_obj)
            if hasattr(self, "add_history"):
                suffix = " (시큐어 직접 읽기)" if source_mode == SECURE_SOURCE_MODE_DIRECT else ""
                self.add_history(f"PDF 열기: {path_obj.name}{suffix}")
            if source_mode == SECURE_SOURCE_MODE_DIRECT:
                self.statusBar().showMessage(f"시큐어 직접 읽기 완료: {path_obj.name}")
            else:
                self.statusBar().showMessage(f"열기 완료: {path_obj.name}")
        except Exception as exc:
            try:
                if doc is not None and not getattr(doc, "is_closed", True):
                    doc.close()
            except Exception:
                logging.exception("failed to close rejected PDF: %s", raw_path)
            close_document_source(secure_source)
            if isinstance(exc, SecureOpenError):
                detail = exc.diagnostic.summary()
                QMessageBox.critical(
                    self,
                    "PDF 열기 실패",
                    f"일반 경로와 시큐어 직접 읽기 경로에서 모두 열지 못했습니다.\n\n{detail}",
                )
            else:
                QMessageBox.critical(self, "PDF 열기 실패", str(exc))

    def close_document(self, index: int) -> None:
        if not (0 <= index < len(self.work_docs)):
            return
        doc = self.work_docs[index]
        if doc.dirty:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("변경사항 확인")
            box.setText(f"'{doc.file_name}'에 저장되지 않은 변경사항이 있습니다.")
            save_btn = box.addButton("저장", QMessageBox.ButtonRole.AcceptRole)
            discard_btn = box.addButton("저장하지 않고 닫기", QMessageBox.ButtonRole.DestructiveRole)
            cancel_btn = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            # Closing the dialog with X / Esc must never silently discard edits.
            # Only an explicit Save or Discard action is allowed to close a dirty document.
            if clicked is save_btn:
                if not self._save_work_doc_as(doc):
                    return
            elif clicked is not discard_btn:
                return
        try:
            if hasattr(self, "_shutdown_snapshot_write_threads"):
                self._shutdown_snapshot_write_threads(doc)
        except Exception as exc:
            logging.exception("snapshot thread shutdown on close failed: %s", exc)
        try:
            if hasattr(self, "_shutdown_layer_atlas_threads"):
                self._shutdown_layer_atlas_threads(doc)
        except Exception as exc:
            logging.exception("layer atlas thread shutdown on close failed: %s", exc)
        try:
            doc.doc.close()
        except Exception as exc:
            logging.exception("document close failed: %s", exc)
        try:
            self._release_secure_sources(doc)
        except Exception as exc:
            logging.exception("secure document source close failed: %s", exc)
        del self.work_docs[index]
        if not self.work_docs:
            self.active_index = -1
            self._refresh_tabs()
            self.page_list.clear()
            self.page_status.setText("현재 페이지: - / 전체 페이지: -")
            self.page_jump_spin.setRange(1, 1)
            self.page_jump_spin.setEnabled(False)
            self.page_jump_button.setEnabled(False)
            self.viewer.set_empty()
            self.layer_panel.update_for_doc(None)
            if hasattr(self, "left_layer_panel"):
                self.left_layer_panel.update_for_doc(None)
            if hasattr(self, "refresh_navigation_panels"):
                self.refresh_navigation_panels()
            if hasattr(self, "search_results_panel"):
                self.search_results_panel.clear_results()
            self.info_panel.setPlainText("열려 있는 PDF가 없습니다.")
            bar = getattr(self, "workspace_command_bar", None)
            if bar is not None and hasattr(bar, "set_document"):
                bar.set_document()
            strip = getattr(self, "render_status_strip", None)
            if strip is not None and hasattr(strip, "set_document"):
                strip.set_document(None)
            self._update_actions()
            return
        self.active_index = min(index, len(self.work_docs) - 1)
        self.set_active_document(self.active_index)

    def on_document_tab_changed(self, index: int) -> None:
        if 0 <= index < len(self.work_docs) and index != self.active_index:
            self.set_active_document(index)

    def set_active_document(self, index: int) -> None:
        if not (0 <= index < len(self.work_docs)):
            return
        if index != self.active_index:
            self._insert_move_mode = False
            self._drag_annot = None
            if hasattr(self, "_clear_selected_insert_item"):
                self._clear_selected_insert_item()
            else:
                self._selected_insert_highlight = None
            try:
                self.viewer.page_label.unsetCursor()
                self.move_insert_item_action.blockSignals(True)
                self.move_insert_item_action.setChecked(False)
                self.move_insert_item_action.blockSignals(False)
            except Exception:
                pass
        self.active_index = index
        self._refresh_tabs()
        self.refresh_left_panels()
        doc = self.active_doc()
        if doc is not None and hasattr(self.viewer, "set_document_present"):
            self.viewer.set_document_present(True)
        if doc is not None and bool(getattr(doc, "onmap_mode", False) or getattr(doc, "heavy_layer_mode", False)):
            # Avoid doing the first native tile request inside the tab/drop event
            # stack.  Even with native rendering, the first layout/page-size pass
            # can briefly block the event that opened the file.  Deferring by one
            # short timer tick makes drag/drop feel like a dedicated viewer: the
            # document appears immediately, then the native tile arrives.
            try:
                label = "온맵" if getattr(doc, "onmap_mode", False) else "대용량 레이어 PDF"
                self.viewer.page_label.setText(f"{label}을 열었습니다.\n초기 뷰포트 타일을 백그라운드로 준비합니다...")
                self.viewer.page_label.adjustSize()
                self.statusBar().showMessage(f"{label} 초기 렌더링 예약 중...")
                diag_event("onmap_initial_render_deferred", doc=doc.file_name, delay_ms=int(ONMAP_INITIAL_RENDER_DEFER_MS))
            except Exception:
                pass
            self._render_timer.stop()
            self._render_timer.start(max(0, int(ONMAP_INITIAL_RENDER_DEFER_MS)))
        else:
            self.render_current_page(immediate=True)
        self._update_actions()
