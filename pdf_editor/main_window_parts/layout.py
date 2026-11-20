from __future__ import annotations

from ._imports import *
from .layout_sections import build_navigation_and_support_panels, build_page_navigation_panel, build_right_inspector
from .panel_rail import build_panel_rail


class MainWindowLayoutMixin:
    def _create_layout(self) -> None:
        page_panel = build_page_navigation_panel(self)
        build_navigation_and_support_panels(self, page_panel)

        self.viewer = PdfViewer()
        self.viewer.tabChanged.connect(self.on_document_tab_changed)
        self.viewer.tabCloseRequested.connect(self.close_document)
        self.viewer.zoomByWheel.connect(self.zoom)
        self.viewer.pageByWheel.connect(self.go_page_by_wheel)
        self.viewer.page_label.mousePressedOnCanvas.connect(self.on_preview_mouse_press)
        self.viewer.page_label.mouseReleasedOnCanvas.connect(self.on_preview_mouse_release)
        self.viewer.page_label.mouseDoubleClickedOnCanvas.connect(self.on_preview_mouse_double_click)
        self.viewer.page_label.insertMoveKeyPressed.connect(self.on_preview_key_press)
        self.viewer.page_label.insertMoveKeyReleased.connect(self.on_preview_key_release)
        try:
            self.viewer.page_label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.viewer.page_label.customContextMenuRequested.connect(self.show_preview_context_menu)
            self.viewer.scroll.viewport().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.viewer.scroll.viewport().customContextMenuRequested.connect(self.show_preview_context_menu)
        except Exception:
            logging.exception("preview context menu setup failed")
        self.viewer.editBeforeRequested.connect(self.undo)
        self.viewer.editAfterRequested.connect(self.redo)
        try:
            self.viewer.scroll.horizontalScrollBar().valueChanged.connect(self._on_preview_viewport_changed)
            self.viewer.scroll.verticalScrollBar().valueChanged.connect(self._on_preview_viewport_changed)
        except Exception:
            pass

        build_right_inspector(self)

        # Persistent 30px rails remain visible even when a side has no tabs.
        # The 3-widget splitter contract and existing saved sizes are retained.
        self.left_workspace = QWidget(self)
        self.left_workspace.setObjectName("leftWorkspace")
        left_workspace_layout = QHBoxLayout(self.left_workspace)
        left_workspace_layout.setContentsMargins(0, 0, 0, 0)
        left_workspace_layout.setSpacing(0)
        left_workspace_layout.addWidget(self.left_tabs, 1)
        left_workspace_layout.addWidget(build_panel_rail(self, "left"), 0)
        self.left_workspace.setMinimumWidth(30)

        self.right_workspace = QWidget(self)
        self.right_workspace.setObjectName("rightWorkspace")
        right_workspace_layout = QHBoxLayout(self.right_workspace)
        right_workspace_layout.setContentsMargins(0, 0, 0, 0)
        right_workspace_layout.setSpacing(0)
        right_workspace_layout.addWidget(build_panel_rail(self, "right"), 0)
        right_workspace_layout.addWidget(self.right_tabs, 1)
        self.right_workspace.setMinimumWidth(30)

        self._workspace_expanded = {"left": True, "right": True}
        self._workspace_last_width = {"left": 245, "right": 290}
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setObjectName("mainWorkspace")
        self.main_splitter.addWidget(self.left_workspace)
        self.main_splitter.addWidget(self.viewer)
        self.main_splitter.addWidget(self.right_workspace)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setStretchFactor(2, 0)
        for index in range(3):
            self.main_splitter.setCollapsible(index, False)
        self.main_splitter.setSizes([245, 865, 290])
        # An empty side must not reserve document width or be draggable.  The
        # restore rail stays visible and can reopen the panel when selected.
        for side, tabs, workspace in (
            ("left", self.left_tabs, self.left_workspace),
            ("right", self.right_tabs, self.right_workspace),
        ):
            if tabs.count() == 0:
                self._workspace_expanded[side] = False
                tabs.setVisible(False)
                workspace.setMaximumWidth(30)
        self._refresh_panel_toggle_buttons()

        central = QWidget()
        central.setObjectName("appCentral")
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        # Professional document command bar.  It remains visible when the
        # ribbon is collapsed and exposes the commands used most frequently in
        # real PDF editing sessions.
        self.workspace_command_bar = WorkspaceCommandBar([
            self.open_action, self.save_as_action, self.undo_action, self.redo_action,
            self.prev_page_action, self.next_page_action,
            self.zoom_out_action, self.zoom_in_action, self.fit_width_action, self.fit_page_action,
            self.search_text_action,
        ], self.toggle_ribbon_action, self)

        # Mirroring the web edition, panel management remains accessible even
        # when either side has zero tabs or the ribbon is collapsed.
        self.workspace_panel_manager_button = QToolButton(self.workspace_command_bar)
        self.workspace_panel_manager_button.setObjectName("workspacePanelManagerButton")
        self.workspace_panel_manager_button.setDefaultAction(self.panel_manager_action)
        self.workspace_panel_manager_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.workspace_panel_manager_button.setMinimumHeight(30)
        self.workspace_command_bar.layout().insertWidget(
            self.workspace_command_bar.layout().count() - 2,
            self.workspace_panel_manager_button,
        )

        self.render_status_strip = RenderStatusStrip(self)

        self.notice_bar = QFrame()
        self.notice_bar.setObjectName("noticeBar")
        notice_layout = QHBoxLayout(self.notice_bar)
        notice_layout.setContentsMargins(8, 2, 8, 2)
        notice_layout.setSpacing(6)
        self.notice_label = QLabel(f"현재버전 {APP_VERSION} / 최신버전 확인 중")
        self.notice_label.setObjectName("noticeLabel")
        self.notice_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.notice_label.setWordWrap(False)
        notice_refresh_btn = QPushButton("공지사항")
        notice_refresh_btn.setObjectName("noticeButton")
        notice_refresh_btn.setToolTip("공지사항 조회")
        notice_refresh_btn.clicked.connect(lambda: self.check_notice_async(show_dialog=True))
        update_btn = QPushButton("업데이트")
        update_btn.setObjectName("noticeButton")
        update_btn.setToolTip("업데이트 조회")
        update_btn.clicked.connect(lambda: self.check_update_async(silent=False))
        self.update_check_button = update_btn
        self.ribbon_restore_button = QPushButton("리본 열기 (Ctrl+F1)")
        self.ribbon_restore_button.setObjectName("noticeButton")
        self.ribbon_restore_button.setToolTip("숨긴 리본을 다시 표시합니다. 단축키: Ctrl+F1")
        self.ribbon_restore_button.clicked.connect(self.toggle_ribbon_visibility)
        self.ribbon_restore_button.setVisible(False)
        notice_layout.addWidget(self.notice_label, 1)
        notice_layout.addWidget(self.ribbon_restore_button, 0)
        notice_layout.addWidget(notice_refresh_btn, 0)
        notice_layout.addWidget(update_btn, 0)

        self.bottom_operational_bar = QFrame()
        self.bottom_operational_bar.setObjectName("bottomOperationalBar")
        bottom_layout = QHBoxLayout(self.bottom_operational_bar)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(0)
        bottom_layout.addWidget(self.render_status_strip, 3)
        bottom_layout.addWidget(self.notice_bar, 2)

        central_layout.addWidget(self.workspace_command_bar, 0)
        central_layout.addWidget(self.ribbon, 0)
        self.ribbon_separator = QFrame()
        self.ribbon_separator.setObjectName("ribbonSeparator")
        self.ribbon_separator.setFixedHeight(1)
        central_layout.addWidget(self.ribbon_separator, 0)
        central_layout.addWidget(self.main_splitter, 1)
        central_layout.addWidget(self.bottom_operational_bar, 0)

        self.context_tool_palette = ContextToolPalette([
            self.edit_insert_item_action,
            self.move_insert_item_action,
            self.delete_insert_item_action,
        ], central)
        self.setCentralWidget(central)
        if hasattr(self, "_sync_ribbon_visibility_controls"):
            self._sync_ribbon_visibility_controls()
