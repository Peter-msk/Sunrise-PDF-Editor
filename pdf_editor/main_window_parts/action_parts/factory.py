from __future__ import annotations

from .._imports import *


class MainWindowActionFactoryMixin:
    def _new_action(self, text: str, shortcut: str | None, slot, icon_name: str | None = None) -> QAction:
        action = QAction(text, self)
        action_id = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:12]
        action.setProperty("actionId", action_id)
        action.setProperty("defaultShortcut", shortcut or "")
        action._sunrise_icon_name = icon_name or ""
        # Optional local SVG icon hook.
        if icon_name:
            icon = make_qtawesome_icon(icon_name)
            if not icon.isNull():
                action.setIcon(icon)
        stored_shortcut = self.settings.value(f"shortcuts/{action_id}", shortcut or "", str)
        if stored_shortcut:
            action.setShortcut(QKeySequence(stored_shortcut))
            action.setShortcutVisibleInContextMenu(True)
            action.setToolTip(f"{text} ({stored_shortcut})")
        else:
            action.setToolTip(text)
        action.triggered.connect(slot)
        self._all_actions.append(action)
        if shortcut is not None:
            self._shortcut_actions.append(action)
        return action
