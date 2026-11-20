from __future__ import annotations

from ._imports import *


def build_page_navigation_panel(self) -> QWidget:
    """Build only the page-panel surface and its controls.

    The page panel owns its layout and keyboard-focus surface independently so
    changes here do not resize/re-style the inspector, ribbon, or viewer.
    """
    self.page_list = ResponsivePageList()
    self.page_list.setObjectName("pageThumbnailList")
    self.page_list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    self.page_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    self.page_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    self.page_list.customContextMenuRequested.connect(self.show_page_context_menu)
    self.page_list.currentRowChanged.connect(self.on_thumbnail_clicked)

    self.page_status = QLabel("현재 페이지: - / 전체 페이지: -")
    self.page_status.setObjectName("pageStatusBanner")
    self.page_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.page_jump_spin = QSpinBox()
    self.page_jump_spin.setRange(1, 1)
    self.page_jump_spin.setEnabled(False)
    self.page_jump_button = QPushButton("이동")
    self.page_jump_button.setToolTip("입력한 페이지 번호로 즉시 이동합니다")
    self.page_jump_button.setEnabled(False)
    self.page_jump_button.clicked.connect(self.go_to_page_from_left_panel)
    self.zoom_percent_spin = QDoubleSpinBox()
    self.zoom_percent_spin.setRange(float(PDF_MIN_ZOOM_PERCENT), float(PDF_MAX_ZOOM_PERCENT))
    self.zoom_percent_spin.setDecimals(1)
    self.zoom_percent_spin.setSingleStep(5.0)
    self.zoom_percent_spin.setSuffix(" %")
    self.zoom_percent_spin.setEnabled(False)
    self.zoom_percent_spin.setToolTip("확대율을 직접 입력합니다. 예: 75, 125, 175.5, 300")
    self.zoom_percent_button = QPushButton("적용")
    self.zoom_percent_button.setToolTip("입력한 배율을 현재 문서에 적용합니다")
    self.zoom_percent_button.setEnabled(False)
    self.zoom_percent_button.clicked.connect(self.set_zoom_percent_from_left_panel)
    self.zoom_percent_spin.editingFinished.connect(self.set_zoom_percent_from_left_panel)

    panel = QWidget()
    panel.setObjectName("pageNavigationPanel")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(4, 4, 4, 4)
    layout.setSpacing(4)
    layout.addWidget(self.page_list, 1)

    control_card = QFrame(panel)
    control_card.setObjectName("pageNavControlCard")
    card_layout = QVBoxLayout(control_card)
    card_layout.setContentsMargins(7, 5, 7, 5)
    card_layout.setSpacing(4)
    card_layout.addWidget(self.page_status)

    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(6)
    grid.setVerticalSpacing(5)
    grid.addWidget(QLabel("쪽 이동"), 0, 0)
    grid.addWidget(self.page_jump_spin, 0, 1)
    grid.addWidget(self.page_jump_button, 0, 2)
    grid.addWidget(QLabel("배율"), 1, 0)
    grid.addWidget(self.zoom_percent_spin, 1, 1)
    grid.addWidget(self.zoom_percent_button, 1, 2)
    grid.setColumnStretch(1, 1)
    card_layout.addLayout(grid)
    layout.addWidget(control_card, 0)
    return panel


def build_navigation_and_support_panels(self, page_panel: QWidget) -> QTabWidget:
    """Build left navigation panels plus reusable support panels.

    Layer/history are instantiated here only because the right inspector reuses
    the same functional widgets; their visual selfship remains with the right
    inspector style module.
    """
    self.bookmark_panel = BookmarksPanel()
    self.bookmark_panel.bookmarkActivated.connect(self.goto_panel_page)
    self.bookmark_panel.refreshRequested.connect(lambda: self.refresh_navigation_panels(force=True, key="bookmarks"))
    self.bookmark_panel.addRequested.connect(self.add_current_bookmark)
    self.bookmark_panel.renameRequested.connect(self.rename_selected_bookmark)
    self.bookmark_panel.deleteRequested.connect(self.delete_selected_bookmark)

    self.comments_panel = CommentsPanel()
    self.comments_panel.commentActivated.connect(self.goto_panel_page)
    self.comments_panel.refreshRequested.connect(lambda: self.refresh_navigation_panels(force=True, key="comments"))
    self.comments_panel.exportRequested.connect(self.export_comments_csv)
    self.comments_panel.deleteRequested.connect(self.delete_selected_comment)

    self.attachments_panel = AttachmentsPanel()
    self.attachments_panel.refreshRequested.connect(lambda: self.refresh_navigation_panels(force=True, key="attachments"))
    self.attachments_panel.saveRequested.connect(self.save_selected_attachment)

    self.search_results_panel = SearchResultsPanel()
    self.search_results_panel.resultActivated.connect(self.goto_panel_page)
    try:
        self.search_results_panel.resultDataActivated.connect(self.goto_search_result_detail)
    except Exception:
        pass

    self.link_panel = LinkPanel()
    self.link_panel.linkActivated.connect(self.goto_panel_page)
    self.link_panel.refreshRequested.connect(lambda: self.refresh_navigation_panels(force=True, key="links"))
    self.link_panel.exportRequested.connect(self.export_links_csv)
    self.link_panel.deleteRequested.connect(self.delete_selected_link)

    self.recent_files_panel = RecentFilesPanel()
    self.recent_files_panel.openRequested.connect(self.open_recent_file_path)
    self.recent_files_panel.clearRequested.connect(self.clear_recent_files)
    self.recent_files_panel.pinRequested.connect(self.toggle_pin_recent_file)
    self.recent_files_panel.folderRequested.connect(self.open_recent_folder)
    self.recent_files_panel.previewRequested.connect(self.preview_recent_file)

    self.history_panel = HistoryPanel()
    self.history_panel.clearRequested.connect(self.history_panel.clear_history)
    self.history_panel.exportRequested.connect(self.export_history_txt)
    self.history_panel.undoRequested.connect(self.undo)
    self.history_panel.redoRequested.connect(self.redo)
    self.history_panel.restoreRequested.connect(self.restore_history_state)

    self.layer_panel = LayerPanel()
    self.layer_panel.layerToggled.connect(self.set_pdf_layer_visibility)
    self.layer_panel.allOnRequested.connect(lambda: self.set_all_pdf_layers(True))
    self.layer_panel.allOffRequested.connect(lambda: self.set_all_pdf_layers(False))
    self.layer_panel.refreshRequested.connect(lambda: self.refresh_layer_panel(force=True))
    self.layer_panel.presetSaveRequested.connect(self.save_onmap_preset_dialog)
    self.layer_panel.presetApplyRequested.connect(self.apply_onmap_preset_dialog)
    self.layer_panel.previewRefreshRequested.connect(self.refresh_onmap_preview)
    self.layer_panel.onmapExportRequested.connect(self.export_onmap_current_view_image)
    self.layer_panel.onmapBatchRequested.connect(self.batch_apply_onmap_preset_export)

    # The web workspace defaults to OCG on the left. Keep the existing native
    # right OCG panel independently available so choosing it on either side
    # never moves a QWidget from one QTabWidget to another.
    self.left_layer_panel = LayerPanel()
    self.left_layer_panel.layerToggled.connect(self.set_pdf_layer_visibility)
    self.left_layer_panel.allOnRequested.connect(lambda: self.set_all_pdf_layers(True))
    self.left_layer_panel.allOffRequested.connect(lambda: self.set_all_pdf_layers(False))
    self.left_layer_panel.refreshRequested.connect(lambda: self.refresh_layer_panel(force=True))
    self.left_layer_panel.presetSaveRequested.connect(self.save_onmap_preset_dialog)
    self.left_layer_panel.presetApplyRequested.connect(self.apply_onmap_preset_dialog)
    self.left_layer_panel.previewRefreshRequested.connect(self.refresh_onmap_preview)
    self.left_layer_panel.onmapExportRequested.connect(self.export_onmap_current_view_image)
    self.left_layer_panel.onmapBatchRequested.connect(self.batch_apply_onmap_preset_export)

    self.left_tabs = QTabWidget()
    self.left_tabs.setObjectName("leftNavigationTabs")
    self.left_tabs.setMovable(True)
    self.left_tabs.setTabsClosable(True)
    self.left_tabs.tabCloseRequested.connect(self.close_left_panel_tab)
    self.left_tabs.setDocumentMode(True)
    self.left_tabs.currentChanged.connect(self.on_left_panel_tab_changed)

    self._left_panel_defaults = {"layers"}
    self._left_panel_registry = {
        "layers": (self.left_layer_panel, "레이어 (OCG)"),
        "pages": (page_panel, "페이지"),
        "bookmarks": (self.bookmark_panel, "북마크"),
        "comments": (self.comments_panel, "주석"),
        "attachments": (self.attachments_panel, "첨부파일"),
        "links": (self.link_panel, "링크"),
        "search": (self.search_results_panel, "검색결과"),
        "recent": (self.recent_files_panel, "최근파일"),
    }
    self._add_left_panel_tab("layers", make_current=False)
    self.left_tabs.setCurrentIndex(0)
    self.refresh_recent_files_panel()
    return self.left_tabs


def build_right_inspector(self) -> QTabWidget:
    self.quick_tools_panel = QuickToolsPanel([
        ("삽입", [self.insert_text_action, self.insert_table_action, self.note_action, self.watermark_action, self.stamp_action]),
        ("선택 항목", [self.edit_insert_item_action, self.move_insert_item_action, self.delete_insert_item_action]),
        ("검토", [self.highlight_action, self.search_text_action, self.compare_pdf_action]),
    ])

    self.info_panel = QPlainTextEdit()
    self.info_panel.setObjectName("documentProperties")
    self.info_panel.setReadOnly(True)
    self.info_panel.setPlainText("열려 있는 PDF가 없습니다.")

    self.right_tabs = QTabWidget()
    self.right_tabs.setObjectName("rightInspectorTabs")
    self.right_tabs.setDocumentMode(True)
    self.right_tabs.setMovable(True)
    self.right_tabs.setTabsClosable(True)
    self.right_tabs.tabCloseRequested.connect(self.close_right_panel_tab)
    self.right_tabs.addTab(self.quick_tools_panel, "빠른 작업")
    self._right_panel_registry = {
        "layers": (self.layer_panel, "레이어 (OCG)"),
        "history": (self.history_panel, "작업 이력"),
        "properties": (self.info_panel, "속성"),
        "quick": (self.quick_tools_panel, "빠른 작업"),
    }
    for key, (widget, _title) in self._right_panel_registry.items():
        widget.setProperty("rightPanelKey", key)
    return self.right_tabs


__all__ = ["build_page_navigation_panel", "build_navigation_and_support_panels", "build_right_inspector"]
