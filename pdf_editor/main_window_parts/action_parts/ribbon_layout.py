from __future__ import annotations

from .._imports import *


class MainWindowActionRibbonLayoutMixin:
    def _create_menu_and_toolbar(self) -> None:
        self.menuBar().setVisible(False)
        # v4.6.3: Streamlined 7-tab PDF Editor workflow ribbon.
        # Rarely used / duplicate actions are removed from the ribbon surface so
        # every tab fits within the default 1440px window without a horizontal scrollbar:
        # 1. 홈 (문서 + 보기 및 맞춤) — 9 buttons
        # 2. 페이지 (생성/삽입 + 페이지 클립보드 + 추출/분할/삭제 + 배치/회전) — 12 buttons
        # 3. 편집·주석 (콘텐츠 삽입 + 주석 작성 + 선택 항목) — 11 buttons
        # 4. 도구·추출 (검색 + 변환/추출 + 북마크 생성) — 10 buttons
        # 5. 검토·보안 (검토 진단 + 문서 보안 + 첨부파일) — 9 buttons
        # 6. 온맵 (레이어 + 자동 OFF 프리셋 + 추출) — 7 buttons
        # 7. 화면·설정 (탐색 패널 + 작업 패널 + 화면/환경) — 11 buttons
        self.ribbon = RibbonBar([
            RibbonTabSpec("홈", [
                RibbonGroup("문서", [
                    self.open_action, self.new_blank_action, self.save_as_action, self.merge_action,
                    self.compress_action, self.practical_tools_action, self.print_action, self.close_action,
                ]),
                RibbonGroup("보기 및 맞춤", [
                    self.goto_page_action, self.zoom_percent_action,
                    self.fit_width_action, self.fit_page_action,
                ]),
            ]),
            RibbonTabSpec("페이지", [
                RibbonGroup("생성/삽입", [
                    self.insert_blank_page_action, self.insert_pages_from_pdf_action,
                    self.duplicate_pages_action,
                ]),
                RibbonGroup("페이지 클립보드", [
                    self.copy_pages_action, self.cut_pages_action,
                    self.paste_pages_choose_action,
                ]),
                RibbonGroup("추출/분할/삭제", [
                    self.extract_pages_action, self.split_pages_action,
                    self.delete_selected_pages_action,
                ]),
                RibbonGroup("배치/회전", [
                    self.reorder_pages_action, self.rotate_cw_action,
                    self.rotate_ccw_action,
                ]),
            ]),
            RibbonTabSpec("편집·주석", [
                RibbonGroup("콘텐츠 삽입", [
                    self.insert_text_action, self.insert_table_action,
                    self.page_number_action, self.header_footer_action,
                ]),
                RibbonGroup("주석 작성", [
                    self.note_action, self.highlight_action, self.stamp_action,
                    self.watermark_action,
                ]),
                RibbonGroup("선택 항목", [
                    self.edit_insert_item_action, self.move_insert_item_action,
                    self.delete_insert_item_action,
                ]),
            ]),
            RibbonTabSpec("도구·추출", [
                RibbonGroup("검색", [
                    self.search_text_action, self.advanced_search_action,
                ]),
                RibbonGroup("변환/추출", [
                    self.image_to_pdf_action, self.extract_text_action,
                    self.export_image_action, self.export_pages_images_action,
                    self.extract_images_action,
                ]),
                RibbonGroup("북마크 생성", [
                    self.add_bookmark_action, self.auto_bookmarks_action,
                    self.toc_page_bookmarks_action,
                ]),
            ]),
            RibbonTabSpec("검토·보안", [
                RibbonGroup("검토 진단", [
                    self.compare_pdf_action, self.visual_compare_action,
                    self.review_opinion_table_action,
                ]),
                RibbonGroup("문서 보안", [
                    self.save_encrypted_action, self.redact_action,
                    self.metadata_action,
                ]),
                RibbonGroup("첨부파일", [
                    self.add_attachment_action, self.save_all_attachments_action,
                    self.attachments_list_csv_action,
                ]),
            ]),
            RibbonTabSpec("온맵", [
                RibbonGroup("레이어", [
                    self.layer_all_on_action, self.layer_all_off_action,
                    self.onmap_preview_refresh_action,
                ]),
                RibbonGroup("자동 OFF 프리셋", [
                    self.onmap_config_preset_action, self.onmap_apply_preset_action,
                ]),
                RibbonGroup("추출", [
                    self.onmap_export_image_action, self.onmap_batch_export_action,
                ]),
            ]),
            RibbonTabSpec("화면·설정", [
                RibbonGroup("탐색 패널", [
                    self.show_pages_panel_action, self.show_bookmark_panel_action,
                    self.show_comments_panel_action, self.show_search_panel_action,
                    self.show_recent_panel_action,
                ]),
                RibbonGroup("작업 패널", [
                    self.show_layer_panel_action, self.show_history_panel_action,
                    self.panel_manager_action,
                ]),
                RibbonGroup("화면/환경", [
                    self.theme_toggle_action, self.toggle_ribbon_action,
                    self.settings_action, self.about_action,
                ]),
            ]),
        ], self)
        try:
            self._apply_beginner_mode()
            visible = self.settings.value("ui/ribbon_visible", True, bool)
            self.ribbon.setVisible(bool(visible))
        except Exception:
            pass
