from __future__ import annotations

from ._imports import *


class PageExportUiMixin:
    def _finish_progress_dialog(self, progress, *, final_value: int | None = None) -> None:
        """Close a QProgressDialog before showing completion dialogs.

        Several synchronous export paths used to show a success QMessageBox while
        the progress dialog was still visible behind it.  Keep this helper local
        to page operations so general PDF exports do not depend on the On-Map
        async worker completion machinery.
        """
        if progress is None:
            return
        try:
            if final_value is None:
                try:
                    final_value = int(progress.maximum())
                except Exception:
                    final_value = None
            if final_value is not None:
                try:
                    progress.setValue(int(final_value))
                except Exception:
                    pass
            try:
                progress.setCancelButton(None)
            except Exception:
                pass
            try:
                progress.reset()
            except Exception:
                pass
            try:
                progress.hide()
            except Exception:
                pass
            try:
                progress.close()
            except Exception:
                pass
            try:
                progress.deleteLater()
            except Exception:
                pass
            try:
                QApplication.processEvents()
            except Exception:
                pass
        except Exception:
            logging.exception("progress dialog cleanup failed")

    def show_preview_context_menu(self, pos) -> None:
        """Show a right-click menu on the PDF preview canvas.

        The menu intentionally reuses existing QActions so shortcuts, enabled
        state, and command routing remain consistent with the ribbon.
        """
        sender = self.sender()
        try:
            global_pos = sender.mapToGlobal(pos) if sender is not None and hasattr(sender, "mapToGlobal") else self.mapToGlobal(pos)
        except Exception:
            try:
                global_pos = self.viewer.mapToGlobal(pos)
            except Exception:
                global_pos = None

        menu = QMenu("PDF 미리보기", self)
        doc = self.active_doc()
        if doc is None:
            empty = menu.addAction("열려 있는 PDF 없음")
            empty.setEnabled(False)
            if global_pos is not None:
                menu.exec(global_pos)
            return

        try:
            page_text = f"현재 페이지: {int(doc.current_page) + 1} / {int(doc.page_count)}"
        except Exception:
            page_text = "현재 페이지"
        header = menu.addAction(page_text)
        header.setEnabled(False)
        menu.addSeparator()

        nav_menu = menu.addMenu("페이지 이동")
        for action_name in ("prev_page_action", "next_page_action", "goto_page_action"):
            action = getattr(self, action_name, None)
            if action is not None:
                nav_menu.addAction(action)

        zoom_menu = menu.addMenu("보기/배율")
        for action_name in ("zoom_in_action", "zoom_out_action", "zoom_percent_action", "fit_width_action", "fit_page_action", "single_page_action"):
            action = getattr(self, action_name, None)
            if action is not None:
                zoom_menu.addAction(action)

        rotate_menu = menu.addMenu("회전")
        for action_name in ("rotate_cw_action", "rotate_ccw_action"):
            action = getattr(self, action_name, None)
            if action is not None:
                rotate_menu.addAction(action)

        export_menu = menu.addMenu("이미지/추출")
        for action_name in ("export_image_action", "export_pages_images_action", "extract_images_action"):
            action = getattr(self, action_name, None)
            if action is not None:
                export_menu.addAction(action)
        try:
            # General PDF image export and On-Map export are separate commands.
            # Heavy/layered non-OnMap PDFs must never be routed to the On-Map dialog.
            if is_onmap_document(doc):
                export_menu.addSeparator()
                for action_name in ("onmap_export_image_action", "onmap_batch_export_action"):
                    action = getattr(self, action_name, None)
                    if action is not None:
                        export_menu.addAction(action)
        except Exception:
            pass

        edit_menu = menu.addMenu("편집")
        for action_name in ("undo_action", "redo_action", "crop_page_action", "delete_page_action"):
            action = getattr(self, action_name, None)
            if action is not None:
                edit_menu.addAction(action)

        layer_menu_needed = False
        try:
            layer_menu_needed = bool(hasattr(self, "_get_layer_configs") and self._get_layer_configs(doc))
        except Exception:
            layer_menu_needed = False
        if layer_menu_needed:
            layer_menu = menu.addMenu("레이어")
            layer_actions = ["show_layer_panel_action", "layer_all_on_action", "layer_all_off_action", "onmap_preview_refresh_action"]
            if is_onmap_document(doc):
                layer_actions.append("onmap_export_image_action")
            for action_name in layer_actions:
                action = getattr(self, action_name, None)
                if action is not None:
                    layer_menu.addAction(action)

        menu.addSeparator()
        refresh_action = menu.addAction("미리보기 다시 렌더링")
        refresh_action.triggered.connect(lambda: self.render_current_page(immediate=True))

        try:
            diag_event("preview_context_menu_opened", doc=getattr(doc, "file_name", None), page=int(getattr(doc, "current_page", 0)) + 1)
        except Exception:
            pass
        if global_pos is not None:
            menu.exec(global_pos)
