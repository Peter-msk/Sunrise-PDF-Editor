from __future__ import annotations

from ...common import *
from ...dialogs import *
from ...ui.theme import apply_dialog_light_palette
from ...widgets import *


class WorkspaceRecoverySettingsMixin:
    """Workspace workflow responsibility: recovery_settings."""

    def _setup_autosave_recovery(self) -> None:
        try:
            super()._setup_autosave_recovery()
        except Exception:
            logging.exception("base autosave setup failed")
        try:
            interval_min = max(1, min(120, int(self.settings.value("workflow/autosave_interval_min", 3, int))))
            if hasattr(self, "_autosave_timer"):
                self._autosave_timer.setInterval(interval_min * 60 * 1000)
            self.mark_running_session()
            QTimer.singleShot(900, self.check_abnormal_shutdown)
        except Exception:
            logging.exception("v300 autosave setup failed")

    def _running_flag_path(self) -> Path:
        return app_data_dir() / "Sunrise_PDF_Editor_running_flag.json"

    def mark_running_session(self) -> None:
        payload = {"started_at": datetime.now().isoformat(timespec="seconds"), "version": APP_VERSION}
        self._running_flag_path().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def mark_clean_shutdown(self) -> None:
        try:
            self._running_flag_path().unlink(missing_ok=True)
        except Exception:
            pass

    def check_abnormal_shutdown(self) -> None:
        flag = self._running_flag_path()
        if not flag.exists():
            return
        try:
            data = json.loads(flag.read_text(encoding="utf-8"))
            started = str(data.get("started_at") or "")
        except Exception:
            started = ""
        rows = self._autosave_rows() if hasattr(self, "_autosave_rows") else []
        if rows:
            result = QMessageBox.question(self, "비정상 종료 감지", f"이전 실행이 정상 종료되지 않았을 수 있습니다. 자동저장/복구 파일 {len(rows)}개를 확인할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if result == QMessageBox.StandardButton.Yes:
                self.show_autosave_recovery()

    def autosave_settings_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("자동저장 설정")
        dialog.resize(440, 260)
        apply_dialog_light_palette(dialog)
        title_lbl = QLabel("자동저장 주기 및 보관 정책을 설정합니다.")
        title_lbl.setProperty("dialogTitle", "1")
        interval = QSpinBox()
        interval.setRange(1, 120)
        interval.setSuffix(" 분")
        interval.setValue(int(self.settings.value("workflow/autosave_interval_min", 3, int)))
        max_files = QSpinBox()
        max_files.setRange(5, 500)
        max_files.setSuffix(" 개")
        max_files.setValue(int(self.settings.value("workflow/autosave_max_files", 80, int)))
        recent_max = QSpinBox()
        recent_max.setRange(5, 200)
        recent_max.setSuffix(" 개")
        recent_max.setValue(self._recent_max_count())
        ok_btn = QPushButton("저장")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(QLabel("자동저장 주기(분)"), 0, 0)
        grid.addWidget(interval, 0, 1)
        grid.addWidget(QLabel("자동저장 최대 파일 수"), 1, 0)
        grid.addWidget(max_files, 1, 1)
        grid.addWidget(QLabel("최근파일 최대 개수"), 2, 0)
        grid.addWidget(recent_max, 2, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(title_lbl)
        layout.addLayout(grid)
        layout.addStretch(1)
        layout.addLayout(btns)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = {
            "workflow/autosave_interval_min": int(interval.value()),
            "workflow/autosave_max_files": int(max_files.value()),
            "workflow/recent_max_count": int(recent_max.value()),
        }
        if hasattr(self.settings, "setValues"):
            self.settings.setValues(values)
        else:
            for key, value in values.items():
                self.settings.setValue(key, value)
        if hasattr(self, "_autosave_timer"):
            self._autosave_timer.setInterval(int(interval.value()) * 60 * 1000)
        try:
            self._cleanup_old_autosaves(max_files=int(max_files.value()), max_age_days=21)
        except Exception:
            pass
        self.add_history("자동저장/최근파일 설정 변경")
        QMessageBox.information(self, "자동저장 설정", "설정을 저장했습니다.")

    def compare_recovery_file(self) -> None:
        rows = self._autosave_rows() if hasattr(self, "_autosave_rows") else []
        if not rows:
            QMessageBox.information(self, "복구 파일 비교 열기", "자동저장 복구 파일이 없습니다.")
            return
        labels = [f"{r.get('saved_at','')} | {r.get('original_name','-')} | {Path(str(r.get('autosave_path',''))).name}" for r in rows]
        choice, ok = QInputDialog.getItem(self, "복구 파일 비교 열기", "비교할 복구 파일", labels, 0, False)
        if not ok:
            return
        row = rows[labels.index(choice)]
        original = Path(str(row.get("original_path") or ""))
        autosave = Path(str(row.get("autosave_path") or ""))
        lines = ["Sunrise PDF Editor 복구 파일 비교", f"원본: {original}", f"복구: {autosave}", ""]
        try:
            with fitz.open(autosave) as a:
                lines.append(f"복구 파일 페이지 수: {a.page_count}")
            if original.exists():
                with fitz.open(original) as o:
                    lines.append(f"원본 파일 페이지 수: {o.page_count}")
                lines.append("상태: 원본과 복구 파일을 각각 열어 육안 확인할 수 있습니다.")
                self._open_one_pdf(original)
            else:
                lines.append("원본 파일이 현재 위치에 없습니다.")
            if autosave.exists():
                self._open_one_pdf(autosave)
                if self.work_docs:
                    self.set_active_document(len(self.work_docs) - 1)
        except Exception as exc:
            lines.append(f"비교 준비 실패: {exc}")
        self._show_text_report_dialog("복구 파일 비교", "\n".join(lines), "recovery_compare.txt")

    def show_recovery_origin_info(self) -> None:
        rows = self._autosave_rows() if hasattr(self, "_autosave_rows") else []
        lines = ["Sunrise PDF Editor 복구 파일 원본 위치 안내", ""]
        for row in rows:
            lines.append(f"복구: {row.get('autosave_path','')}")
            lines.append(f"원본: {row.get('original_path','') or '기록 없음'}")
            lines.append(f"저장시각: {row.get('saved_at','')}")
            lines.append("")
        self._show_text_report_dialog("복구 파일 원본 위치 안내", "\n".join(lines if len(lines) > 2 else lines + ["복구 파일이 없습니다."]), "recovery_origin_info.txt")

    def apply_shortcut_preset(self) -> None:
        choices = ["Sunrise 기본값", "검토작업 친화형", "문서편집 친화형", "마우스 중심 최소 단축키", "전문가 고속 작업형"]
        choice, ok = QInputDialog.getItem(self, "단축키 프리셋", "적용할 프리셋", choices, 0, False)
        if not ok:
            return
        try:
            overrides = {}
            if choice == "검토작업 친화형":
                overrides = {"문서 검색": "Ctrl+F", "고급 검색": "Ctrl+Shift+F", "검색어 일괄 검색": "Ctrl+Shift+F", "검토 의견표 자동 생성": "Ctrl+Alt+J", "개인정보 점검": "Ctrl+Alt+Q", "문서 보안 검사": "Ctrl+Alt+K"}
            elif choice == "문서편집 친화형":
                overrides = {"PDF 열기": "Ctrl+O", "다른 이름으로 저장": "Ctrl+Shift+S", "페이지 번호 삽입": "Ctrl+Alt+1", "머리말/꼬리말": "Ctrl+Alt+2", "워터마크": "Ctrl+Alt+W"}
            elif choice == "마우스 중심 최소 단축키":
                overrides = {"PDF 열기": "Ctrl+O", "다른 이름으로 저장": "Ctrl+S", "문서 검색": "Ctrl+F", "실행 취소": "Ctrl+Z"}
            elif choice == "전문가 고속 작업형":
                overrides = {"PDF 열기": "Ctrl+O", "다른 이름으로 저장": "Ctrl+S", "고급 검색": "Ctrl+Shift+F", "검색 결과 하이라이트": "Ctrl+Shift+H", "검토 의견표 자동 생성": "Ctrl+Alt+J", "배포 전 클린업": "Ctrl+Alt+Shift+C"}
            pending: dict[str, str] = {}
            for action in self._shortcut_actions:
                aid = str(action.property("actionId") or "")
                text = action.text().replace("&", "")
                seq = str(action.property("defaultShortcut") or "") if choice == "Sunrise 기본값" else overrides.get(text, "")
                if choice != "Sunrise 기본값" and text not in overrides:
                    continue
                pending[f"shortcuts/{aid}"] = seq
                action.setShortcut(QKeySequence(seq) if seq else QKeySequence())
                action.setToolTip(f"{action.text()} ({seq})" if seq else action.text())
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(pending)
            else:
                for key, value in pending.items():
                    self.settings.setValue(key, value)
            self.resolve_duplicate_shortcuts(silent=True)
            QMessageBox.information(self, "단축키 프리셋", f"'{choice}' 프리셋을 적용했습니다.")
            self.add_history(f"단축키 프리셋 적용: {choice}")
        except Exception as exc:
            QMessageBox.critical(self, "단축키 프리셋 실패", str(exc))

    def shortcut_search_dialog(self) -> None:
        term, ok = QInputDialog.getText(self, "단축키 검색", "기능명 또는 단축키 검색어")
        if not ok:
            return
        term_l = term.strip().lower()
        lines = ["Sunrise PDF Editor 단축키 검색", ""]
        for action in getattr(self, "_shortcut_actions", []):
            name = action.text().replace("&", "")
            seq = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
            if not term_l or term_l in name.lower() or term_l in seq.lower():
                lines.append(f"- {name}: {seq or '-'}")
        self._show_text_report_dialog("단축키 검색", "\n".join(lines), "shortcut_search.txt")

    def resolve_duplicate_shortcuts(self, silent: bool = False) -> None:
        seen: dict[str, QAction] = {}
        cleared: list[str] = []
        for action in getattr(self, "_shortcut_actions", []):
            seq = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
            if not seq:
                continue
            if seq in seen:
                aid = str(action.property("actionId") or "")
                self.settings.setValue(f"shortcuts/{aid}", "")
                action.setShortcut(QKeySequence())
                action.setToolTip(action.text())
                cleared.append(action.text().replace("&", ""))
            else:
                seen[seq] = action
        if not silent:
            QMessageBox.information(self, "단축키 충돌 자동 해결", "해제된 중복 단축키:\n" + ("\n".join(cleared) if cleared else "중복 없음"))
        self.add_history(f"단축키 충돌 자동 해결: {len(cleared)}건")

    def backup_user_settings(self) -> None:
        self.export_settings()

    def reset_user_settings(self) -> None:
        if QMessageBox.question(self, "사용자 설정 초기화", "단축키, UI 배치, 최근파일 등 사용자 설정을 초기화할까요?\n프로그램 재시작 후 완전히 반영됩니다.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.settings.clear()
        self.settings.sync()
        QMessageBox.information(self, "사용자 설정 초기화", "사용자 설정을 초기화했습니다. 프로그램을 다시 시작하세요.")

    def reset_ui_layout(self) -> None:
        for key in list(self.settings.allKeys()):
            if str(key).startswith("ui/"):
                self.settings.remove(key)
        self.resize(1440, 900)
        if hasattr(self, "main_splitter"):
            self.main_splitter.setSizes([245, 865, 290])
        self.reset_left_panels(silent=True)
        if hasattr(self, "restore_default_workspace_side"):
            self.restore_default_workspace_side("right")
        if hasattr(self, "ribbon"):
            self.ribbon.setVisible(True)
            self.settings.setValue("ui/ribbon_visible", True)
        self._sync_ribbon_visibility_controls()
        self.add_history("UI 레이아웃 초기화")
        QMessageBox.information(self, "UI 레이아웃 초기화", "창 크기, 패널 폭, 좌측 레이어(OCG)·우측 빠른 작업 구성을 초기화했습니다.")

    def reset_left_panels(self, silent: bool = False) -> None:
        """Restore the R10+ default left OCG panel without altering the right side.

        Reset is an explicit user action: persist the resulting state so the
        previous selection does not reappear on the next program start.
        """
        if not hasattr(self, "left_tabs"):
            return
        default = "layers" if "layers" in getattr(self, "_left_panel_registry", {}) else "pages"
        if hasattr(self, "restore_left_panel_keys"):
            self.restore_left_panel_keys([default], current_key=default)
        else:
            for index in reversed(range(self.left_tabs.count())):
                widget = self.left_tabs.widget(index)
                key = str(widget.property("leftPanelKey") or self.left_tabs.tabBar().tabData(index) or "")
                if key != default:
                    self.left_tabs.removeTab(index)
            self._add_left_panel_tab(default, make_current=True)
        if hasattr(self, "set_workspace_side_expanded"):
            self.set_workspace_side_expanded("left", True, persist=False)
        if hasattr(self, "_remember_workspace_panels"):
            self._remember_workspace_panels()
        if not silent:
            QMessageBox.information(self, "탐색 패널 초기화", "좌측 탐색 패널을 기본 레이어(OCG) 구성으로 복원했습니다. 우측 패널은 유지됩니다.")

    def _sync_ribbon_visibility_controls(self) -> None:
        ribbon = getattr(self, "ribbon", None)
        if ribbon is None:
            return
        visible = not bool(ribbon.isHidden())
        separator = getattr(self, "ribbon_separator", None)
        if separator is not None:
            separator.setVisible(visible)
        restore_button = getattr(self, "ribbon_restore_button", None)
        if restore_button is not None:
            restore_button.setVisible(not visible)
        control_bar = getattr(self, "workspace_command_bar", None)
        if control_bar is not None:
            control_bar.setVisible(True)
        action = getattr(self, "toggle_ribbon_action", None)
        if action is not None:
            action.setText("리본 숨기기" if visible else "리본 표시")
            action.setToolTip(("리본 숨기기" if visible else "리본 표시") + " (Ctrl+F1)")

    def toggle_ribbon_visibility(self) -> None:
        ribbon = getattr(self, "ribbon", None)
        if ribbon is None:
            return
        new_visible = bool(ribbon.isHidden())
        ribbon.setVisible(new_visible)
        self.settings.setValue("ui/ribbon_visible", new_visible)
        self._sync_ribbon_visibility_controls()
        self.add_history(f"리본 표시 변경: {new_visible}")

    def apply_beginner_expert_mode(self) -> None:
        choices = ["초보자 모드", "전문가 모드"]
        choice, ok = QInputDialog.getItem(self, "초보자/전문가 모드", "사용 모드", choices, 1, False)
        if not ok:
            return
        beginner = choice == "초보자 모드"
        self.settings.setValue("ui/beginner_mode", beginner)
        self._apply_beginner_mode(beginner)
        QMessageBox.information(self, "모드 변경", f"{choice}를 적용했습니다.")

    def _apply_beginner_mode(self, beginner: bool | None = None) -> None:
        ribbon = getattr(self, "ribbon", None)
        if ribbon is None:
            return
        if beginner is None:
            beginner = bool(self.settings.value("ui/beginner_mode", False, bool))
        hide_titles = {"검토·보안", "온맵"} if beginner else set()
        for idx in range(ribbon.count()):
            title = ribbon.tabText(idx)
            ribbon.setTabVisible(idx, title not in hide_titles)
