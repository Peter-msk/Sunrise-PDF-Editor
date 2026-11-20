from __future__ import annotations

import os

from ._imports import *


class MainWindowSettingsDialogMixin:
    def apply_ui_theme_mode(self, mode: str, *, persist: bool = True, announce: bool = True) -> str:
        normalized = "dark" if str(mode or "").strip().lower() == "dark" else "light"
        app = QApplication.instance()
        applied = apply_theme_mode(app, normalized, window=self)
        if persist and hasattr(self, "settings"):
            self.settings.setValue("ui/theme_mode", applied)
        bar = getattr(self, "workspace_command_bar", None)
        if bar is not None and hasattr(bar, "refresh_theme"):
            bar.refresh_theme(applied)
        ribbon = getattr(self, "ribbon", None)
        if ribbon is not None and hasattr(ribbon, "refresh_theme"):
            ribbon.refresh_theme(applied)
        if announce and hasattr(self, "statusBar") and callable(self.statusBar):
            mode_label = "다크 모드" if applied == "dark" else "라이트 모드"
            self.statusBar().showMessage(f"화면 테마를 '{mode_label}'로 전환했습니다.", 3000)
        return applied

    def toggle_theme_mode(self) -> str:
        next_mode = "dark" if get_current_theme_mode() == "light" else "light"
        return self.apply_ui_theme_mode(next_mode, persist=True, announce=True)

    def _show_shortcut_settings_dialog(self) -> None:
        dialog = ShortcutSettingsDialog(self._shortcut_actions, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        used: dict[str, str] = {}
        pending_settings: dict[str, str] = {}
        for action, seq_text in dialog.shortcut_values().items():
            action_id = str(action.property("actionId") or "")
            seq_text = seq_text.strip()
            if seq_text:
                normalized = QKeySequence(seq_text).toString(QKeySequence.SequenceFormat.PortableText)
                if not normalized:
                    QMessageBox.warning(self, "단축키 설정", f"잘못된 단축키입니다: {seq_text}")
                    return
                if normalized in used:
                    QMessageBox.warning(
                        self,
                        "단축키 설정",
                        f"단축키가 중복되었습니다: {normalized}\n{used[normalized]} / {action.text()}",
                    )
                    return
                used[normalized] = action.text()
            else:
                normalized = ""
            pending_settings[f"shortcuts/{action_id}"] = normalized
            action.setShortcut(QKeySequence(normalized) if normalized else QKeySequence())
            action.setToolTip(f"{action.text()} ({normalized})" if normalized else action.text())
        if hasattr(self.settings, "setValues"):
            self.settings.setValues(pending_settings)
        else:
            for key, value in pending_settings.items():
                self.settings.setValue(key, value)
        QMessageBox.information(self, "단축키 설정", "단축키 설정을 저장했습니다.")

    def show_settings_dialog(self) -> None:
        current = {
            "theme_mode": str(self.settings.value("ui/theme_mode", get_current_theme_mode()) or "light"),
            "ui_mode": "beginner" if self.settings.value("ui/beginner_mode", False, bool) else "expert",
            "ribbon_visible": self.settings.value("ui/ribbon_visible", True, bool),
            "restore_layout": self.settings.value("ui/restore_layout", True, bool),
            "native_backend": str(self.settings.value("render/native_backend", "auto") or "auto"),
            "secure_prefer_inprocess": self.settings.value("render/secure_prefer_inprocess", True, bool),
        }
        dialog = ProfessionalSettingsDialog(current, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.open_shortcuts_requested:
            self._show_shortcut_settings_dialog()
            return

        values = dialog.values()
        beginner = values["ui_mode"] == "beginner"
        theme_mode = str(values.get("theme_mode") or "light")
        pending = {
            "ui/theme_mode": theme_mode,
            "ui/beginner_mode": beginner,
            "ui/ribbon_visible": bool(values["ribbon_visible"]),
            "ui/restore_layout": bool(values["restore_layout"]),
            "render/native_backend": str(values["native_backend"]),
            "render/secure_prefer_inprocess": bool(values["secure_prefer_inprocess"]),
        }
        if hasattr(self.settings, "setValues"):
            self.settings.setValues(pending)
        else:
            for key, value in pending.items():
                self.settings.setValue(key, value)

        # Policy reads these values for every request, so the next On-Map tile
        # uses the new backend without restarting the application.
        os.environ["SPE_ONMAP_NATIVE_BACKEND"] = str(values["native_backend"])
        os.environ["SPE_SECURE_PREFER_INPROCESS"] = "1" if values["secure_prefer_inprocess"] else "0"

        try:
            self.apply_ui_theme_mode(theme_mode, persist=False, announce=False)
        except Exception:
            pass
        try:
            self._apply_beginner_mode(beginner)
        except Exception:
            pass
        try:
            self.ribbon.setVisible(bool(values["ribbon_visible"]))
            if hasattr(self, "_sync_ribbon_visibility_controls"):
                self._sync_ribbon_visibility_controls()
        except Exception:
            pass
        worker = getattr(self, "_onmap_render_worker", None)
        if worker is not None:
            try:
                worker.clear()
            except Exception:
                pass
        self.statusBar().showMessage("설정을 저장했습니다. 테마 및 렌더 백엔드 정책이 즉시 반영되었습니다.", 4000)
