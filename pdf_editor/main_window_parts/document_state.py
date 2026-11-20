from __future__ import annotations

from ._imports import *

class MainWindowDocumentStateMixin:
    def active_doc(self) -> Optional[PdfWorkDocument]:
        if 0 <= self.active_index < len(self.work_docs):
            return self.work_docs[self.active_index]
        return None

    def _document_actions(self) -> list[QAction]:
        cached = getattr(self, "_document_action_cache", None)
        if cached is not None:
            return cached
        actions = [
            self.close_action, self.save_as_action, self.prev_page_action, self.next_page_action,
            self.goto_page_action, self.zoom_in_action, self.zoom_out_action, self.zoom_percent_action, self.fit_width_action, self.fit_page_action,
            self.single_page_action,
            self.rotate_cw_action, self.rotate_ccw_action, self.delete_page_action,
            self.extract_pages_action, self.extract_odd_even_action, self.insert_blank_page_action, self.duplicate_pages_action,
            self.cut_pages_action, self.insert_pages_from_pdf_action, self.delete_blank_pages_action, self.normalize_page_size_action,
            self.extract_selected_direct_action, self.export_selected_images_action,
            self.delete_selected_pages_action,
            self.copy_pages_action, self.paste_pages_choose_action, self.paste_pages_start_action, self.paste_pages_before_action, self.paste_pages_after_action, self.paste_pages_end_action,
            self.split_pages_action, self.reorder_pages_action,
            self.crop_page_action, self.export_image_action, self.export_pages_images_action,
            self.extract_images_action, self.insert_text_action, self.note_action, self.stamp_action,
            self.watermark_action, self.insert_table_action, self.move_insert_item_action, self.delete_insert_item_action, self.edit_insert_item_action,
            self.highlight_action, self.redact_action, self.extract_text_action, self.search_text_action,
            self.normalize_action, self.compress_action, self.sanitize_action, self.metadata_action, self.security_report_action,
            self.compare_pdf_action, self.save_encrypted_action, self.print_action, self.undo_action, self.redo_action,
            self.add_bookmark_action, self.export_comments_action, self.comment_summary_action, self.comment_summary_csv_action, self.comments_xlsx_action,
            self.batch_search_action, self.distribution_cleanup_action, self.privacy_scan_action,
            self.export_links_action, self.delete_link_action,
            self.auto_bookmarks_action, self.bookmark_up_action, self.bookmark_down_action, self.bookmark_indent_action, self.bookmark_outdent_action,
            self.add_attachment_action, self.save_all_attachments_action, self.delete_attachment_action,
            self.visual_compare_action, self.page_number_action, self.header_footer_action,
            self.preflight_checklist_action,
            self.review_package_action, self.review_package_zip_action,
            self.bookmarks_csv_action, self.attachments_list_csv_action,
            self.review_opinion_table_action, self.toc_page_bookmarks_action, self.advanced_search_action,
            self.search_highlight_results_action, self.export_search_csv_action, self.export_search_xlsx_action,
            self.layer_all_on_action, self.layer_all_off_action,
            self.onmap_apply_preset_action, self.onmap_config_preset_action, self.onmap_preview_refresh_action,
            self.onmap_export_image_action, self.onmap_batch_export_action,
        ]
        self._document_action_cache = actions
        return actions

    def _update_actions(self) -> None:
        doc = self.active_doc()
        has_doc = doc is not None
        for action in self._document_actions():
            action.setEnabled(has_doc)
        # On-Map image export is an explicit On-Map-only command.  Heavy or
        # layered ordinary PDFs continue to use the general image export path.
        try:
            active_is_onmap = bool(has_doc and is_onmap_document(doc))
            any_onmap = any(is_onmap_document(item) for item in list(getattr(self, "work_docs", []) or []))
            self.onmap_export_image_action.setEnabled(active_is_onmap)
            self.onmap_batch_export_action.setEnabled(bool(any_onmap))
        except Exception:
            self.onmap_export_image_action.setEnabled(False)
            self.onmap_batch_export_action.setEnabled(False)
        has_page_clipboard = bool(getattr(getattr(self, "_page_clipboard", None), "pdf_bytes", b""))
        for action_name in ("paste_pages_choose_action", "paste_pages_start_action", "paste_pages_before_action", "paste_pages_after_action", "paste_pages_end_action"):
            try:
                getattr(self, action_name).setEnabled(bool(has_doc and has_page_clipboard))
            except Exception:
                pass
        can_undo = bool(has_doc and doc.undo_stack)
        can_redo = bool(has_doc and getattr(doc, "redo_stack", []))
        if has_doc:
            self.undo_action.setEnabled(can_undo)
            self.redo_action.setEnabled(can_redo)
        try:
            self.viewer.set_history_nav_enabled(can_undo, can_redo)
        except Exception:
            pass
        try:
            self.history_panel.set_nav_enabled(can_undo, can_redo)
        except Exception:
            pass

    def _refresh_tabs(self) -> None:
        self.viewer.tabs.blockSignals(True)
        try:
            while self.viewer.tabs.count() > 0:
                self.viewer.tabs.removeTab(self.viewer.tabs.count() - 1)
            for doc in self.work_docs:
                self.viewer.tabs.addTab(doc.display_title())
                self.viewer.tabs.setTabToolTip(self.viewer.tabs.count() - 1, str(doc.path))
            if self.work_docs and 0 <= self.active_index < len(self.work_docs):
                self.viewer.tabs.setCurrentIndex(self.active_index)
            else:
                self.viewer.tabs.setCurrentIndex(-1)
        finally:
            self.viewer.tabs.blockSignals(False)

    def _refresh_active_tab_title(self) -> None:
        doc = self.active_doc()
        tabs = getattr(getattr(self, "viewer", None), "tabs", None)
        if doc is None or tabs is None or not (0 <= self.active_index < tabs.count()):
            return
        tabs.setTabText(self.active_index, doc.display_title())
        tabs.setTabToolTip(self.active_index, str(doc.path))

    def _set_dirty(self, value: bool = True) -> None:
        doc = self.active_doc()
        if doc is not None:
            doc.dirty = value
            if value:
                try:
                    doc.render_generation += 1
                    doc.render_cache.clear()
                    doc.render_cache_order.clear()
                except Exception:
                    pass
            self._refresh_active_tab_title()
