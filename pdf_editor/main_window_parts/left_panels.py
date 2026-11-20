from __future__ import annotations

from ._imports import *
from PySide6.QtWidgets import QDialogButtonBox, QGroupBox


class MainWindowLeftPanelsMixin:
    def _add_left_panel_tab(self, key: str, make_current: bool = True) -> int:
        registry = getattr(self, "_left_panel_registry", {})
        if key not in registry:
            return -1
        widget, title = registry[key]
        existing = self.left_tabs.indexOf(widget)
        if existing >= 0:
            if make_current:
                self.left_tabs.setCurrentIndex(existing)
                self.set_workspace_side_expanded("left", True)
            return existing
        index = self.left_tabs.addTab(widget, title)
        widget.setProperty("leftPanelKey", key)
        self.left_tabs.tabBar().setTabData(index, key)
        if make_current:
            self.left_tabs.setCurrentIndex(index)
            self.set_workspace_side_expanded("left", True)
        return index

    def show_left_panel(self, key: str) -> None:
        if key not in getattr(self, "_left_panel_registry", {}) and key in getattr(self, "_right_panel_registry", {}):
            self.show_right_panel(key)
            return
        index = self._add_left_panel_tab(key, make_current=True)
        if index < 0:
            QMessageBox.warning(self, "탐색 패널", f"알 수 없는 패널입니다: {key}")
        else:
            self._remember_workspace_panels()

    def close_left_panel_tab(self, index: int) -> None:
        if index < 0 or index >= self.left_tabs.count():
            return
        key = self.left_tabs.tabBar().tabData(index) or self.left_tabs.widget(index).property("leftPanelKey")
        self.left_tabs.removeTab(index)
        if self.left_tabs.count() == 0:
            self.set_workspace_side_expanded("left", False)
        self._remember_workspace_panels()
        try:
            self.statusBar().showMessage(f"좌측 패널 닫음: {key}. 가운데 + 버튼에서 다시 열 수 있습니다.", 2500)
        except Exception:
            pass

    def current_left_panel_key(self) -> str:
        if not hasattr(self, "left_tabs") or self.left_tabs.currentIndex() < 0:
            return ""
        widget = self.left_tabs.currentWidget()
        return str(widget.property("leftPanelKey") or self.left_tabs.tabBar().tabData(self.left_tabs.currentIndex()) or "layers")

    def open_left_panel_keys(self) -> list[str]:
        if not hasattr(self, "left_tabs"):
            return []
        keys: list[str] = []
        for idx in range(self.left_tabs.count()):
            widget = self.left_tabs.widget(idx)
            key = str(widget.property("leftPanelKey") or self.left_tabs.tabBar().tabData(idx) or "")
            if key:
                keys.append(key)
        return keys

    def restore_left_panel_keys(self, keys: list[str], current_key: str | None = None) -> None:
        for idx in reversed(range(self.left_tabs.count())):
            self.left_tabs.removeTab(idx)
        for key in keys:
            if key in getattr(self, "_left_panel_registry", {}):
                self._add_left_panel_tab(key, make_current=False)
        if current_key and current_key in keys and self.left_tabs.count() > 0:
            self._add_left_panel_tab(current_key, make_current=True)
        elif self.left_tabs.count() > 0:
            self.left_tabs.setCurrentIndex(0)
        if self.left_tabs.count() == 0 and hasattr(self, "main_splitter"):
            self.set_workspace_side_expanded("left", False, persist=False)

    # --- right panel tabs share the same close/reopen semantics as left ---
    def _add_right_panel_tab(self, key: str, make_current: bool = True) -> int:
        widget, title = self._right_panel_registry[key]
        existing = self.right_tabs.indexOf(widget)
        index = existing if existing >= 0 else self.right_tabs.addTab(widget, title)
        widget.setProperty("rightPanelKey", key)
        if make_current:
            self.right_tabs.setCurrentIndex(index)
            self.set_workspace_side_expanded("right", True)
        return index

    def show_right_panel(self, key: str) -> None:
        if key not in getattr(self, "_right_panel_registry", {}):
            QMessageBox.warning(self, "작업 패널", f"알 수 없는 패널입니다: {key}")
            return
        self._add_right_panel_tab(key)
        self._remember_workspace_panels()

    def close_right_panel_tab(self, index: int) -> None:
        if index < 0 or index >= self.right_tabs.count():
            return
        self.right_tabs.removeTab(index)
        if self.right_tabs.count() == 0:
            self.set_workspace_side_expanded("right", False)
        self._remember_workspace_panels()

    def open_right_panel_keys(self) -> list[str]:
        if not hasattr(self, "right_tabs"):
            return []
        keys = []
        for index in range(self.right_tabs.count()):
            widget = self.right_tabs.widget(index)
            key = str(widget.property("rightPanelKey") or "")
            if not key:
                for candidate, (item, _title) in self._right_panel_registry.items():
                    if item is widget:
                        key = candidate
                        break
            if key:
                keys.append(key)
        return keys

    def restore_right_panel_keys(self, keys: list[str], current_key: str = "quick") -> None:
        for index in reversed(range(self.right_tabs.count())):
            self.right_tabs.removeTab(index)
        for key in dict.fromkeys(keys):
            if key in self._right_panel_registry:
                self._add_right_panel_tab(key, make_current=False)
        if current_key in keys and current_key in self._right_panel_registry:
            self.right_tabs.setCurrentWidget(self._right_panel_registry[current_key][0])
        elif self.right_tabs.count():
            self.right_tabs.setCurrentIndex(0)
        if self.right_tabs.count() == 0 and hasattr(self, "main_splitter"):
            self.set_workspace_side_expanded("right", False, persist=False)

    def current_right_panel_key(self) -> str:
        widget = self.right_tabs.currentWidget() if hasattr(self, "right_tabs") else None
        for key, (item, _title) in getattr(self, "_right_panel_registry", {}).items():
            if item is widget:
                return key
        return ""

    def populate_panel_menu(self, side: str, menu: QMenu) -> None:
        menu.clear()
        registry = self._left_panel_registry if side == "left" else self._right_panel_registry
        opened = set(self.open_left_panel_keys() if side == "left" else self.open_right_panel_keys())
        for key, (_widget, title) in registry.items():
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(key in opened)
            action.triggered.connect(
                lambda checked, side=side, key=key: self.set_panel_enabled(side, key, checked)
            )
        menu.addSeparator()
        restore = menu.addAction("기본 패널 복원")
        restore.triggered.connect(lambda _checked=False, side=side: self.restore_default_workspace_side(side))

    def open_workspace_panel_manager(self) -> None:
        """Web-style integrated left/right panel picker. No file I/O."""
        dlg = QDialog(self)
        dlg.setWindowTitle("좌우 패널 추가 및 삭제")
        dlg.setObjectName("workspacePanelManager")
        dlg.setMinimumWidth(520)
        layout = QVBoxLayout(dlg)
        hint = QLabel("필요한 패널만 선택하세요. 탭의 ×로 닫고, 가운데 +로 다시 추가할 수도 있습니다.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        columns = QHBoxLayout()
        checks = {}
        for side, title, registry, opened in (
            ("left", "좌측 탐색 패널", self._left_panel_registry, self.open_left_panel_keys()),
            ("right", "우측 작업 패널", self._right_panel_registry, self.open_right_panel_keys()),
        ):
            group = QGroupBox(title, dlg)
            group_layout = QVBoxLayout(group)
            for key, (_widget, label) in registry.items():
                cb = QCheckBox(label, group)
                cb.setChecked(key in opened)
                cb.setAccessibleName(f"{title}: {label}")
                checks[(side, key)] = cb
                group_layout.addWidget(cb)
            group_layout.addStretch(1)
            columns.addWidget(group, 1)
        layout.addLayout(columns)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=dlg,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("적용")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        reset = QPushButton("기본 패널 복원", dlg)
        buttons.addButton(reset, QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(lambda: self._set_workspace_panel_defaults_in_dialog(checks))
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        # Apply the two sides as a single layout transaction; this also permits
        # an empty selection without making the restore rails disappear.
        for side in ("left", "right"):
            registry = self._left_panel_registry if side == "left" else self._right_panel_registry
            opened = self.open_left_panel_keys() if side == "left" else self.open_right_panel_keys()
            selected = self._selected_panel_keys_in_display_order(registry, opened, checks, side)
            current = self.current_left_panel_key() if side == "left" else self.current_right_panel_key()
            if side == "left":
                self.restore_left_panel_keys(selected, current_key=current if current in selected else None)
            else:
                self.restore_right_panel_keys(selected, current_key=current if current in selected else (selected[0] if selected else ""))
            self.set_workspace_side_expanded(side, bool(selected), persist=False)
        self._remember_workspace_panels()

    @staticmethod
    def _selected_panel_keys_in_display_order(registry, opened, checks, side: str) -> list[str]:
        """Preserve user's movable tab order when merely applying checkbox edits."""
        checked = {key for key in registry if checks[(side, key)].isChecked()}
        kept = [key for key in opened if key in checked]
        return kept + [key for key in registry if key in checked and key not in kept]

    @staticmethod
    def _set_workspace_panel_defaults_in_dialog(checks) -> None:
        for (side, key), cb in checks.items():
            cb.setChecked(key == ("layers" if side == "left" else "quick"))

    def set_panel_enabled(self, side: str, key: str, enabled: bool) -> None:
        if side == "left":
            if key not in self._left_panel_registry:
                return
            widget = self._left_panel_registry[key][0]
            index = self.left_tabs.indexOf(widget)
            if enabled:
                self._add_left_panel_tab(key)
            elif index >= 0:
                self.close_left_panel_tab(index)
            self._remember_workspace_panels()
        elif side == "right":
            if key not in self._right_panel_registry:
                return
            widget = self._right_panel_registry[key][0]
            index = self.right_tabs.indexOf(widget)
            if enabled:
                self.show_right_panel(key)
            elif index >= 0:
                self.close_right_panel_tab(index)
        else:
            raise ValueError(f"Invalid side: {side}")

    def restore_default_workspace_side(self, side: str) -> None:
        if side == "left":
            default = "layers" if "layers" in self._left_panel_registry else "pages"
            self.restore_left_panel_keys([default], current_key=default)
        elif side == "right":
            defaults = ["quick"] if "quick" in self._right_panel_registry else ["layers", "properties", "history"]
            self.restore_right_panel_keys(defaults, current_key=defaults[0])
        else:
            raise ValueError(f"Invalid side: {side}")
        self.set_workspace_side_expanded(side, True)
        self._remember_workspace_panels()

    def toggle_workspace_side(self, side: str) -> None:
        expanded = bool(self._workspace_expanded[side])
        if not expanded:
            keys = self.open_left_panel_keys() if side == "left" else self.open_right_panel_keys()
            if not keys:
                self.restore_default_workspace_side(side)
                return
        self.set_workspace_side_expanded(side, not expanded)

    def set_workspace_side_expanded(self, side: str, expanded: bool, *, persist: bool = True) -> None:
        if side not in {"left", "right"}:
            raise ValueError(f"Invalid side: {side}")
        if not hasattr(self, "main_splitter"):
            return
        tabs = self.left_tabs if side == "left" else self.right_tabs
        if expanded and tabs.count() == 0:
            expanded = False
        old = bool(self._workspace_expanded[side])
        index = 0 if side == "left" else 2
        sizes = list(self.main_splitter.sizes())
        if len(sizes) != 3:
            return
        if old and not expanded and sizes[index] > 75:
            self._workspace_last_width[side] = sizes[index]
        self._workspace_expanded[side] = expanded
        tabs.setVisible(expanded)
        # R27: a closed/empty panel is only a 30px control rail. Without a
        # maximum width, QSplitter still permits dragging that empty QWidget
        # into a large blank surface (especially after restoring saved sizes).
        workspace = getattr(self, f"{side}_workspace", None)
        if workspace is not None:
            workspace.setMaximumWidth(16777215 if expanded else 30)
        if expanded != old:
            desired = max(190, int(self._workspace_last_width.get(side, 245 if side == "left" else 290))) if expanded else 30
            difference = desired - sizes[index]
            sizes[index] = desired
            sizes[1] = max(200, sizes[1] - difference)
            self.main_splitter.setSizes(sizes)
        self._refresh_panel_toggle_buttons()
        if persist:
            self._remember_workspace_panels()

    def _refresh_panel_toggle_buttons(self) -> None:
        for side in ("left", "right"):
            button = getattr(self, f"{side}_panel_toggle", None)
            if button is None:
                continue
            expanded = self._workspace_expanded[side]
            # Arrows point toward the edge when closing, toward the viewer when opening.
            icon = ("◀" if expanded else "▶") if side == "left" else ("▶" if expanded else "◀")
            button.setText(icon)
            button.setToolTip(f"{'왼쪽' if side == 'left' else '오른쪽'} 패널 {'접기' if expanded else '펼치기'}")

    def _remember_workspace_panels(self) -> None:
        if os.environ.get("SUNRISE_PDF_EDITOR_SELFTEST") == "1":
            return
        if not hasattr(self, "main_splitter"):
            return
        self.settings.setValues({
            "ui/left_panel_keys_v285": json.dumps(self.open_left_panel_keys(), ensure_ascii=False),
            "ui/right_panel_keys_v09": json.dumps(self.open_right_panel_keys(), ensure_ascii=False),
            "ui/left_workspace_expanded_v09": bool(self._workspace_expanded["left"]),
            "ui/right_workspace_expanded_v09": bool(self._workspace_expanded["right"]),
        })

    def _install_statusbar(self) -> None:
        self.tech_label = QLabel(TECH_ADVISORY)
        self.tech_label.setObjectName("techAdvisoryLabel")
        self.statusBar().addPermanentWidget(self.tech_label)
