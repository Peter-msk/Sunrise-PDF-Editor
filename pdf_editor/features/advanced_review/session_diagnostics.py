from __future__ import annotations

from ...common import *
from ...diagnostics.runtime_health import collect_runtime_health, format_runtime_health_report
from ...widgets import *
from ...dialogs import *
from ...secure_io import secure_path_key

class AdvancedReviewSessionDiagnosticsMixin:
    """Split section for AdvancedReviewOpsMixin: session_diagnostics."""

    def _recent_files_key(self) -> str:
        return "recent_files_json"

    def recent_files(self) -> list[str]:
        try:
            raw = self.settings.value(self._recent_files_key(), "[]", str)
            values = json.loads(raw) if isinstance(raw, str) else []
            return [str(v) for v in values if v]
        except Exception:
            return []

    def add_recent_file(self, path: Path) -> None:
        try:
            # Preserve the selected path string; resolve()/realpath() can destroy
            # virtual secure-drive semantics.  Secure paths are omitted by the
            # caller unless the administrator explicitly enables them.
            selected = os.fspath(path)
            selected_key = secure_path_key(selected)
            files = [p for p in self.recent_files() if secure_path_key(p) != selected_key]
            files.insert(0, selected)
            self._save_recent_files(files)
        except Exception:
            logging.exception("add recent file failed")

    def open_recent_file_path(self, path_text: str) -> None:
        path = Path(path_text)
        if not path.exists():
            QMessageBox.warning(self, "최근 파일", "파일이 존재하지 않습니다. 목록에서 정리합니다.")
            self._save_recent_files([p for p in self.recent_files() if p != path_text])
            return
        self._open_one_pdf(path)
        if self.work_docs:
            self.set_active_document(len(self.work_docs)-1)

    def clear_recent_files(self) -> None:
        self._save_recent_files([])
        self.add_history("최근 파일 목록 지움")

    def _autosave_dir(self) -> Path:
        path = app_data_dir() / "autosave"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _autosave_manifest_path(self) -> Path:
        return self._autosave_dir() / "autosave_manifest.json"

    def _load_autosave_manifest(self) -> list[dict]:
        path = self._autosave_manifest_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            return [row for row in data if isinstance(row, dict)]
        except Exception:
            logging.exception("autosave manifest load failed")
            return []

    def _save_autosave_manifest(self, rows: list[dict]) -> None:
        cleaned = []
        seen = set()
        for row in rows:
            autosave_path = str(row.get("autosave_path") or "")
            if not autosave_path or autosave_path in seen:
                continue
            if Path(autosave_path).exists():
                cleaned.append(row)
                seen.add(autosave_path)
        self._autosave_manifest_path().write_text(json.dumps(cleaned[:120], ensure_ascii=False, indent=2), encoding="utf-8")

    def _cleanup_old_autosaves(self, max_files: int = 80, max_age_days: int = 21) -> None:
        base = self._autosave_dir()
        now = datetime.now().timestamp()
        max_age_seconds = max_age_days * 24 * 60 * 60
        files = sorted(base.glob("*_autosave.pdf"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        keep = set(files[:max_files])
        for path in files:
            try:
                too_old = now - path.stat().st_mtime > max_age_seconds
                too_many = path not in keep
                if too_old or too_many:
                    path.unlink(missing_ok=True)
            except Exception:
                logging.exception("autosave cleanup failed: %s", path)
        self._save_autosave_manifest(self._load_autosave_manifest())


    def _autosave_rows(self) -> list[dict]:
        manifest = self._load_autosave_manifest()
        known = {str(row.get("autosave_path")): row for row in manifest}
        for path in self._autosave_dir().glob("*_autosave.pdf"):
            key = str(path)
            if key not in known:
                try:
                    known[key] = {
                        "original_path": "",
                        "original_name": "알 수 없음",
                        "autosave_path": key,
                        "saved_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
                        "size_bytes": path.stat().st_size,
                        "version": APP_VERSION,
                    }
                except Exception:
                    continue
        rows = [row for row in known.values() if Path(str(row.get("autosave_path"))).exists()]
        rows.sort(key=lambda r: str(r.get("saved_at") or ""), reverse=True)
        return rows

    def show_autosave_recovery(self) -> None:
        rows = self._autosave_rows()
        from ...ui.theme import apply_dialog_light_palette
        dialog = QDialog(self)
        dialog.setWindowTitle("자동저장/복구 파일")
        dialog.resize(920, 520)
        apply_dialog_light_palette(dialog)
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["저장시각", "원본 문서", "자동저장 파일", "크기(MB)", "경로"])
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for row in rows:
            r = table.rowCount(); table.insertRow(r)
            autosave_path = Path(str(row.get("autosave_path") or ""))
            values = [
                str(row.get("saved_at") or ""),
                str(row.get("original_name") or Path(str(row.get("original_path") or "")).name or "-"),
                autosave_path.name,
                f"{float(row.get('size_bytes') or 0)/1024/1024:.2f}",
                str(autosave_path),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                if c == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                table.setItem(r, c, item)
        info = QLabel("자동저장 파일은 원본을 덮어쓰지 않습니다. 선택한 복구 PDF를 별도 탭으로 열어 내용을 확인한 뒤 필요한 경우 직접 저장하세요.")
        info.setProperty("dialogInfoBox", "1")
        info.setWordWrap(True)
        open_btn = QPushButton("선택 복구 열기")
        open_btn.setProperty("dialogPrimary", "1")
        delete_btn = QPushButton("선택 삭제")
        folder_btn = QPushButton("복구 폴더 열기")
        txt_btn = QPushButton("목록 TXT 저장")
        close_btn = QPushButton("닫기")

        def selected_row_data() -> dict | None:
            selected = table.selectionModel().selectedRows() if table.selectionModel() else []
            if not selected:
                return None
            item = table.item(selected[0].row(), 0)
            data = item.data(Qt.ItemDataRole.UserRole) if item else None
            return data if isinstance(data, dict) else None

        def open_selected() -> None:
            row = selected_row_data()
            if not row:
                QMessageBox.information(dialog, "자동저장 복구", "복구할 파일을 선택하세요.")
                return
            path = Path(str(row.get("autosave_path") or ""))
            if not path.exists():
                QMessageBox.warning(dialog, "자동저장 복구", "선택한 자동저장 파일이 존재하지 않습니다.")
                return
            self._open_one_pdf(path)
            if self.work_docs:
                self.set_active_document(len(self.work_docs) - 1)
            self.add_history(f"자동저장 복구 파일 열기: {path.name}")
            dialog.accept()

        def delete_selected() -> None:
            row = selected_row_data()
            if not row:
                QMessageBox.information(dialog, "자동저장 삭제", "삭제할 파일을 선택하세요.")
                return
            path = Path(str(row.get("autosave_path") or ""))
            if QMessageBox.question(dialog, "자동저장 삭제", f"선택한 자동저장 파일을 삭제할까요?\n{path.name}", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            try:
                path.unlink(missing_ok=True)
                self._save_autosave_manifest([m for m in self._load_autosave_manifest() if m.get("autosave_path") != str(path)])
                table.removeRow(table.currentRow())
                self.add_history(f"자동저장 파일 삭제: {path.name}")
            except Exception as exc:
                QMessageBox.critical(dialog, "자동저장 삭제 실패", str(exc))

        def open_folder() -> None:
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._autosave_dir().resolve())))
            except Exception as exc:
                QMessageBox.warning(dialog, "복구 폴더 열기", str(exc))

        def save_list_txt() -> None:
            report_rows = self._autosave_rows()
            lines = ["Sunrise PDF Editor 자동저장/복구 파일", f"폴더: {self._autosave_dir()}", ""]
            if not report_rows:
                lines.append("자동저장 파일이 없습니다.")
            else:
                for row in report_rows:
                    lines.append(f"- {row.get('saved_at','')} | {row.get('original_name','-')} | {row.get('autosave_path','')}")
            out, _ = QFileDialog.getSaveFileName(dialog, "자동저장 목록 TXT 저장", "Sunrise_PDF_Editor_autosave_files.txt", "텍스트 파일 (*.txt)")
            if out:
                Path(out).write_text("\n".join(lines), encoding="utf-8")

        open_btn.clicked.connect(open_selected)
        delete_btn.clicked.connect(delete_selected)
        folder_btn.clicked.connect(open_folder)
        txt_btn.clicked.connect(save_list_txt)
        close_btn.clicked.connect(dialog.accept)
        buttons = QHBoxLayout(); buttons.addWidget(open_btn); buttons.addWidget(delete_btn); buttons.addWidget(folder_btn); buttons.addWidget(txt_btn); buttons.addStretch(1); buttons.addWidget(close_btn)
        layout = QVBoxLayout(dialog); layout.addWidget(info); layout.addWidget(table, 1); layout.addLayout(buttons)
        dialog.exec()

    def cleanup_recent_files(self) -> None:
        files = self.recent_files()
        existing = [p for p in files if Path(p).exists()]
        removed = len(files) - len(existing)
        self._save_recent_files(existing)
        self.add_history(f"최근 파일 정리: 제거 {removed}건")
        QMessageBox.information(self, "최근 파일 정리", f"존재하지 않는 최근 파일 {removed}건을 정리했습니다.")

    def export_history_txt(self) -> None:
        panel = getattr(self, "history_panel", None)
        rows = panel.all_history() if panel is not None and hasattr(panel, "all_history") else []
        if not rows:
            QMessageBox.information(self, "작업이력 TXT 저장", "저장할 작업 이력이 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "작업이력 TXT 저장", "Sunrise_PDF_Editor_work_history.txt", "텍스트 파일 (*.txt)")
        if not out:
            return
        Path(out).write_text("\n".join(rows), encoding="utf-8")
        QMessageBox.information(self, "작업이력 TXT 저장", f"저장 완료:\n{out}")

    def _save_ui_state(self) -> None:
        # self-test는 사용자 settings.json을 읽거나 쓰지 않는다.
        if os.environ.get("SUNRISE_PDF_EDITOR_SELFTEST") == "1":
            return
        try:
            values: dict[str, Any] = {"ui/window_geometry": self.saveGeometry()}
            splitter = getattr(self, "main_splitter", None)
            if splitter is not None:
                values["ui/main_splitter_sizes"] = json.dumps([int(v) for v in splitter.sizes()])
            if hasattr(self, "left_tabs"):
                values["ui/left_tab_index"] = int(self.left_tabs.currentIndex())
                if hasattr(self, "open_left_panel_keys"):
                    values["ui/left_panel_keys_v285"] = json.dumps(self.open_left_panel_keys(), ensure_ascii=False)
                if hasattr(self, "current_left_panel_key"):
                    values["ui/left_panel_key_v285"] = self.current_left_panel_key()
            if hasattr(self, "right_tabs"):
                values["ui/right_tab_index"] = int(self.right_tabs.currentIndex())
                values["ui/right_panel_keys_v09"] = json.dumps(self.open_right_panel_keys(), ensure_ascii=False)
                values["ui/right_panel_key_v09"] = self.current_right_panel_key()
            if hasattr(self, "_workspace_expanded"):
                for side in ("left", "right"):
                    values[f"ui/{side}_workspace_expanded_v09"] = bool(self._workspace_expanded[side])
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(values)
            else:
                for key, value in values.items():
                    self.settings.setValue(key, value)
        except Exception:
            logging.exception("save ui state failed")

    def _restore_ui_state(self) -> None:
        # Self-test는 항상 순수 기본 레이아웃에서 검사한다.
        if os.environ.get("SUNRISE_PDF_EDITOR_SELFTEST") == "1":
            return
        try:
            geo = self.settings.value("ui/window_geometry")
            if geo:
                self.restoreGeometry(geo)
            splitter = getattr(self, "main_splitter", None)
            raw_sizes = self.settings.value("ui/main_splitter_sizes", "", str)
            if splitter is not None and raw_sizes:
                try:
                    sizes = [int(v) for v in json.loads(raw_sizes)]
                    if len(sizes) == splitter.count() and all(v >= 0 for v in sizes):
                        splitter.setSizes(sizes)
                except Exception:
                    pass
            if hasattr(self, "left_tabs"):
                restored_by_key = False
                # 과거 ui/left_panel_keys 값은 읽지 않는다.
                # 이전 값에는 북마크/주석/첨부파일 등이 기본 탭처럼 저장되어 있어
                # 과거 기본 탭 정책과 충돌할 수 있다.
                raw_panel_keys = self.settings.value("ui/left_panel_keys_v285", "", str)
                current_key = self.settings.value("ui/left_panel_key_v285", "layers", str)
                if raw_panel_keys and hasattr(self, "restore_left_panel_keys"):
                    try:
                        keys = [str(v) for v in json.loads(raw_panel_keys)]
                        self.restore_left_panel_keys(keys, current_key=current_key)
                        restored_by_key = True
                    except Exception:
                        pass
                if not restored_by_key:
                    idx = int(self.settings.value("ui/left_tab_index", 0, int))
                    if 0 <= idx < self.left_tabs.count():
                        self.left_tabs.setCurrentIndex(idx)
            if hasattr(self, "right_tabs"):
                raw_right_keys = self.settings.value("ui/right_panel_keys_v09", "", str)
                if raw_right_keys:
                    try:
                        right_keys = json.loads(raw_right_keys)
                        if isinstance(right_keys, list):
                            self.restore_right_panel_keys([str(v) for v in right_keys], str(self.settings.value("ui/right_panel_key_v09", "quick", str)))
                    except (ValueError, TypeError):
                        logging.warning("invalid saved right panel keys")
                else:
                    idx = int(self.settings.value("ui/right_tab_index", 0, int))
                    if 0 <= idx < self.right_tabs.count():
                        self.right_tabs.setCurrentIndex(idx)
            for side in ("left", "right"):
                has_tabs = bool(self.open_left_panel_keys() if side == "left" else self.open_right_panel_keys())
                expanded = self.settings.value(f"ui/{side}_workspace_expanded_v09", has_tabs, bool)
                self.set_workspace_side_expanded(side, bool(expanded and has_tabs), persist=False)
        except Exception:
            logging.exception("restore ui state failed")

    def show_runtime_diagnostics(self) -> None:
        try:
            duplicate_shortcuts: dict[str, list[str]] = {}
            for action in getattr(self, "_shortcut_actions", []):
                seq = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
                if seq:
                    duplicate_shortcuts.setdefault(seq, []).append(action.text().replace("&", ""))
            duplicate_shortcuts = {k: v for k, v in duplicate_shortcuts.items() if len(v) > 1}
            doc_lines = []
            for idx, doc in enumerate(getattr(self, "work_docs", []), 1):
                doc_lines.append(f"- {idx}. {doc.file_name} | {doc.page_count}쪽 | dirty={doc.dirty} | page={doc.current_page+1}")
            autosaves = self._autosave_rows()
            lines = [
                "Sunrise PDF Editor 자가진단 리포트",
                f"버전: {APP_VERSION}",
                f"생성 시각: {datetime.now().isoformat(timespec='seconds')}",
                f"로그 파일: {LOG_PATH}",
                f"자동저장 폴더: {self._autosave_dir()}",
                "",
                "[문서 상태]",
                f"열린 문서 수: {len(getattr(self, 'work_docs', []))}",
                f"변경 문서 수: {len([d for d in getattr(self, 'work_docs', []) if getattr(d, 'dirty', False)])}",
                *(doc_lines or ["- 열린 문서 없음"]),
                "",
                "[UI/패널 상태]",
                f"좌측 탭 수: {self.left_tabs.count() if hasattr(self, 'left_tabs') else '-'}",
                f"열린 좌측 패널: {', '.join(self.open_left_panel_keys()) if hasattr(self, 'open_left_panel_keys') else '-'}",
                f"우측 탭 수: {self.right_tabs.count() if hasattr(self, 'right_tabs') else '-'}",
                f"리본 액션 수: {len(getattr(self, '_all_actions', []))}",
                "",
                "[최근파일/자동저장]",
                f"최근 파일 수: {len(self.recent_files())}",
                f"존재하는 최근 파일 수: {len([p for p in self.recent_files() if Path(p).exists()])}",
                f"자동저장 파일 수: {len(autosaves)}",
                "",
                "[단축키 중복]",
            ]
            if duplicate_shortcuts:
                for seq, names in sorted(duplicate_shortcuts.items()):
                    lines.append(f"- {seq}: {', '.join(names)}")
            else:
                lines.append("- 중복 없음")
            try:
                health = collect_runtime_health(self)
                lines.extend(["", *format_runtime_health_report(health)])
            except Exception as health_exc:
                lines.extend(["", "[온맵/렌더링 Health]", f"수집 실패: {health_exc}"])
            lines.extend([
                "",
                "[업데이트/공지 설정]",
                "업데이트 확인: 사용 가능",
                "공지사항 확인: 사용 가능",
            ])
            self._show_text_report_dialog("자가진단 리포트", "\n".join(lines), "Sunrise_PDF_Editor_runtime_diagnostics.txt")
            self.add_history("자가진단 리포트 생성")
        except Exception as exc:
            QMessageBox.critical(self, "자가진단 리포트 실패", str(exc))

