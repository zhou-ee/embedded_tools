from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QSplitter, QLineEdit, QAbstractItemView, QComboBox, QLabel,
    QFrame, QTabWidget, QSizePolicy, QPlainTextEdit, QTreeView, QCheckBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut, QFileSystemModel

from ui.watch_tree import WatchTreeWidget
from ui.svd_registers import SvdRegisterPanel
from ui.components import AutoTableWidget
from ui.project_tree import ProjectFileIconProvider
from ui.terminal_panel import TerminalPanel
from ui.code_editor import create_code_font

class SourceUiMixin:
    def create_find_bar(self):
        self.find_bar = QFrame()
        self.find_bar.setObjectName("FindBar")
        self.find_bar.setVisible(False)

        layout = QHBoxLayout(self.find_bar)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(6)

        layout.addWidget(QLabel("Find"))
        self.le_find = QLineEdit()
        self.le_find.setObjectName("FindInput")
        self.le_find.setPlaceholderText("Search in current file")
        self.le_find.textChanged.connect(lambda *_: self.update_find_results())
        layout.addWidget(self.le_find, 1)

        self.lbl_find_status = QLabel("0/0")
        self.lbl_find_status.setObjectName("FindStatusLabel")
        layout.addWidget(self.lbl_find_status)

        self.btn_find_prev = QPushButton("Prev")
        self.btn_find_prev.setToolTip("Previous match (Shift+Enter)")
        self.btn_find_prev.clicked.connect(self.find_previous_match)
        layout.addWidget(self.btn_find_prev)

        self.btn_find_next = QPushButton("Next")
        self.btn_find_next.setToolTip("Next match (Enter)")
        self.btn_find_next.clicked.connect(self.find_next_match)
        layout.addWidget(self.btn_find_next)

        self.chk_find_case = QCheckBox("Aa")
        self.chk_find_case.setToolTip("Match case")
        self.chk_find_case.stateChanged.connect(lambda *_: self.update_find_results())
        layout.addWidget(self.chk_find_case)

        self.lbl_replace = QLabel("Replace")
        self.le_replace = QLineEdit()
        self.le_replace.setObjectName("FindInput")
        self.le_replace.setPlaceholderText("Replacement")
        self.btn_replace_current = QPushButton("Replace")
        self.btn_replace_current.clicked.connect(self.replace_current_match)
        self.btn_replace_all_current = QPushButton("All")
        self.btn_replace_all_current.setToolTip("Replace all in current file")
        self.btn_replace_all_current.clicked.connect(self.replace_all_in_current_file)
        self.find_replace_widgets = [
            self.lbl_replace,
            self.le_replace,
            self.btn_replace_current,
            self.btn_replace_all_current,
        ]
        for widget in self.find_replace_widgets:
            layout.addWidget(widget)
            widget.setVisible(False)

        self.btn_find_close = self._make_icon_button("", "Close search (Esc)", self.hide_find_bar, size=24, icon_kind="close", warn=True)
        layout.addWidget(self.btn_find_close)

        shortcut_next = QShortcut(QKeySequence("Return"), self.find_bar)
        shortcut_next.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_next.activated.connect(self.find_next_match)
        shortcut_enter_next = QShortcut(QKeySequence("Enter"), self.find_bar)
        shortcut_enter_next.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_enter_next.activated.connect(self.find_next_match)
        shortcut_prev = QShortcut(QKeySequence("Shift+Return"), self.find_bar)
        shortcut_prev.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_prev.activated.connect(self.find_previous_match)
        shortcut_enter_prev = QShortcut(QKeySequence("Shift+Enter"), self.find_bar)
        shortcut_enter_prev.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_enter_prev.activated.connect(self.find_previous_match)
        shortcut_close = QShortcut(QKeySequence("Esc"), self.find_bar)
        shortcut_close.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_close.activated.connect(self.hide_find_bar)

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ================= 1. 顶部控制工具栏 =================
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("ToolbarFrame")
        toolbar_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        toolbar_layout = QVBoxLayout(toolbar_frame)
        toolbar_layout.setContentsMargins(10, 6, 10, 6)
        toolbar_layout.setSpacing(6)

        # -- Toolbar Row 1: 项目与构建操作 --
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.lbl_title = QLabel("Embedded Tool")
        self.lbl_title.setObjectName("ProjectTitle")
        row1.addWidget(self.lbl_title)

        btn_select_proj = QPushButton("Open")
        btn_select_proj.setToolTip("Open Project")
        btn_select_proj.clicked.connect(self.select_project_folder)
        row1.addWidget(btn_select_proj)

        self.btn_save = QPushButton("Save")
        self.btn_save.setToolTip("Save Current File (Ctrl+S)")
        self.btn_save.clicked.connect(self.save_current_file)
        row1.addWidget(self.btn_save)

        self.btn_format = self._make_top_icon_button(
            "format", "Format Current File (Ctrl+Alt+L)", self.format_current_file
        )
        row1.addWidget(self.btn_format)

        row1.addSpacing(8)
        row1.addWidget(QLabel("Backend:"))
        self.cb_backend = QComboBox()
        self.cb_backend.addItems(["PyOCD", "OpenOCD"])
        self.cb_backend.currentTextChanged.connect(self.on_backend_changed)
        row1.addWidget(self.cb_backend)

        self.btn_target = QPushButton("Target: Auto")
        self.btn_target.clicked.connect(self.select_target)
        row1.addWidget(self.btn_target)

        row1.addStretch()

        self.cb_build_type = QComboBox()
        self.cb_build_type.addItems(["Debug", "Release", "MinSizeRel"])
        self.cb_build_type.currentTextChanged.connect(self.save_project_settings)
        row1.addWidget(self.cb_build_type)

        self.btn_build = self._make_top_icon_button(
            "build", "Build Project (Ctrl+B)", self.start_build,
            object_name="TopIconButtonBuild"
        )
        row1.addWidget(self.btn_build)

        self.btn_flash = self._make_top_icon_button(
            "flash", "Flash Target", self.start_flash,
            object_name="TopIconButtonDownload", icon_color="#ffffff"
        )
        row1.addWidget(self.btn_flash)

        self.btn_monitor = self._make_top_icon_button(
            "start", "Start/Stop Monitor", self.toggle_monitor,
            object_name="TopIconButtonRun", icon_color="#ffffff"
        )
        row1.addWidget(self.btn_monitor)

        self.btn_scope = self._make_top_icon_button("scope", "Open Oscilloscope", self.open_scope)
        row1.addWidget(self.btn_scope)

        self.btn_settings = self._make_top_icon_button("settings", "Settings (Ctrl+Alt+S)", self.open_preferences_dialog)
        row1.addWidget(self.btn_settings)

        self.btn_theme = self._make_top_icon_button("light", "Toggle Theme", self.toggle_theme)
        row1.addWidget(self.btn_theme)

        toolbar_layout.addLayout(row1)

        # -- Toolbar Row 2: 调试与环境高级选项 --
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("CMake Options:"))
        self.le_cmake_opts = QLineEdit()
        self.le_cmake_opts.setPlaceholderText("e.g. -DROBOT_ID=1")
        self.le_cmake_opts.setMinimumWidth(90)
        self.le_cmake_opts.textChanged.connect(self.save_project_settings)
        row2.addWidget(self.le_cmake_opts, stretch=3)

        row2.addSpacing(8)
        row2.addWidget(QLabel("Flash:"))
        self.cb_flash_mode = QComboBox()
        self.cb_flash_mode.addItems(["Run", "Program", "Erase"])
        self.cb_flash_mode.currentTextChanged.connect(self.save_project_settings)
        row2.addWidget(self.cb_flash_mode)

        self.lbl_cfg = QLabel("OpenOCD Config:")
        row2.addWidget(self.lbl_cfg)
        self.cb_cfg_file = QComboBox()
        self.cb_cfg_file.setMinimumWidth(120)
        self.cb_cfg_file.currentIndexChanged.connect(self.save_project_settings)
        row2.addWidget(self.cb_cfg_file, stretch=2)

        self.btn_browse_cfg = QPushButton("...")
        self.btn_browse_cfg.setToolTip("Browse OpenOCD Config")
        self.btn_browse_cfg.clicked.connect(self.browse_cfg)
        row2.addWidget(self.btn_browse_cfg)

        toolbar_layout.addLayout(row2)
        main_layout.addWidget(toolbar_frame, stretch=0)

        # ================= 2. 主分割视窗 (左右结构) =================
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_splitter(self.main_splitter)
        main_layout.addWidget(self.main_splitter, stretch=1)

        self.left_activity_bar = QFrame()
        self.left_activity_bar.setObjectName("LeftActivityBar")
        self.left_activity_bar.setFixedWidth(44)
        self.activity_bar = self.left_activity_bar
        left_activity_layout = QVBoxLayout(self.left_activity_bar)
        left_activity_layout.setContentsMargins(4, 6, 4, 6)
        left_activity_layout.setSpacing(6)

        self.btn_activity_project = self._make_activity_button("", "Project", self.toggle_project_tool_window, "project")
        self.btn_activity_project.setProperty("toolWindowId", "project")
        left_activity_layout.addWidget(self.btn_activity_project)
        self.btn_activity_symbols = self._make_activity_button("", "Symbols", self.toggle_symbols_tool_window, "symbols")
        self.btn_activity_symbols.setProperty("toolWindowId", "symbols")
        left_activity_layout.addWidget(self.btn_activity_symbols)
        left_activity_layout.addStretch()
        self.btn_activity_debug = self._make_activity_button("", "Debug", self.toggle_debug_tool_window, "debug")
        left_activity_layout.addWidget(self.btn_activity_debug)

        self.main_splitter.addWidget(self.left_activity_bar)

        # -- Left Column Tabs (File Tree & Symbol List) --
        self.left_tabs = QTabWidget()
        self.left_tabs.setObjectName("ToolWindowTabs")
        self.left_tabs.setMinimumWidth(120)
        self.left_tabs.currentChanged.connect(lambda *_: self.update_activity_buttons())
        self.left_tabs.tabBar().hide()
        
        # Tab 1: File System Tree
        self.file_model = QFileSystemModel()
        self.project_icon_provider = ProjectFileIconProvider(self)
        self.file_model.setIconProvider(self.project_icon_provider)
        self.file_model.setRootPath("")
        self.tree_files = QTreeView()
        self.tree_files.setModel(self.file_model)
        self.tree_files.setHeaderHidden(True)
        self.tree_files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_files.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree_files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_files.customContextMenuRequested.connect(self.show_project_tree_menu)
        self.tree_files.viewport().installEventFilter(self)
        self.tree_files.collapsed.connect(self.handle_project_tree_collapsed)
        for i in range(1, 4): self.tree_files.hideColumn(i) # 仅显示文件名
        self.tree_files.doubleClicked.connect(self.on_file_double_clicked)
        shortcut_tree_copy = QShortcut(QKeySequence("Ctrl+C"), self.tree_files)
        shortcut_tree_copy.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_copy.activated.connect(self.copy_project_selection)
        shortcut_tree_cut = QShortcut(QKeySequence("Ctrl+X"), self.tree_files)
        shortcut_tree_cut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_cut.activated.connect(self.cut_project_selection)
        shortcut_tree_paste = QShortcut(QKeySequence("Ctrl+V"), self.tree_files)
        shortcut_tree_paste.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_paste.activated.connect(self.paste_project_clipboard)
        shortcut_tree_rename = QShortcut(QKeySequence("F2"), self.tree_files)
        shortcut_tree_rename.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_rename.activated.connect(self.rename_project_selection)
        shortcut_tree_delete = QShortcut(QKeySequence("Delete"), self.tree_files)
        shortcut_tree_delete.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_delete.activated.connect(self.delete_project_selection)
        shortcut_tree_undo = QShortcut(QKeySequence("Ctrl+Z"), self.tree_files)
        shortcut_tree_undo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_tree_undo.activated.connect(self.undo_project_file_operation)
        self.project_tool_frame = self.register_tool_window("project", "Project", self.tree_files, "project", "left")

        # Tab 2: Symbols List
        self.symbol_widget = QWidget()
        sym_layout = QVBoxLayout(self.symbol_widget)
        sym_layout.setContentsMargins(5, 5, 5, 5)
        self.search_symbols = QLineEdit()
        self.search_symbols.setPlaceholderText("Filter symbols...")
        self.search_symbols.textChanged.connect(self.filter_symbols)
        sym_layout.addWidget(self.search_symbols)

        self.tbl_syms = AutoTableWidget(0, 3, [0.45, 0.30, 0.25])
        self.tbl_syms.setHorizontalHeaderLabels(["Name", "Type", "Addr"])
        self.tbl_syms.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_syms.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_syms.doubleClicked.connect(self.add_watch_from_table)
        # 右键菜单用于设置断点
        self.tbl_syms.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl_syms.customContextMenuRequested.connect(self.on_symbol_context_menu)
        sym_layout.addWidget(self.tbl_syms)
        self.symbols_tool_frame = self.register_tool_window("symbols", "Symbols", self.symbol_widget, "symbols", "left")

        self.main_splitter.addWidget(self.left_tabs)

        # ================= 3. 居中与右侧面板分割 (编辑器/调试面板与监视器) =================
        self.right_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_splitter(self.right_splitter)
        self.main_splitter.addWidget(self.right_splitter)

        self.right_activity_bar = QFrame()
        self.right_activity_bar.setObjectName("RightActivityBar")
        self.right_activity_bar.setFixedWidth(44)
        right_activity_layout = QVBoxLayout(self.right_activity_bar)
        right_activity_layout.setContentsMargins(4, 6, 4, 6)
        right_activity_layout.setSpacing(6)
        self.btn_activity_watch = self._make_activity_button("", "Watch", self.toggle_watch_tool_window, "watch")
        self.btn_activity_watch.setProperty("toolWindowId", "watch")
        right_activity_layout.addWidget(self.btn_activity_watch)
        self.btn_activity_svd = self._make_activity_button("", "Peripheral Registers", self.toggle_svd_tool_window, "peripheral")
        self.btn_activity_svd.setProperty("toolWindowId", "svd")
        right_activity_layout.addWidget(self.btn_activity_svd)
        right_activity_layout.addStretch()
        self.main_splitter.addWidget(self.right_activity_bar)

        # -- Middle Panel (Editor & Debug Panel) --
        self.middle_splitter = QSplitter(Qt.Orientation.Vertical)
        self._configure_splitter(self.middle_splitter)
        self.middle_splitter.setMinimumWidth(260)
        self.right_splitter.addWidget(self.middle_splitter)

        # TabWidget 1: Editor Tabs
        self.editor_container = QWidget()
        editor_container_layout = QVBoxLayout(self.editor_container)
        editor_container_layout.setContentsMargins(0, 0, 0, 0)
        editor_container_layout.setSpacing(0)

        self.editor_root_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_editor_splitter(self.editor_root_splitter)
        self.tab_widget = self._create_editor_tab_pane()
        self.editor_root_splitter.addWidget(self.tab_widget)
        editor_container_layout.addWidget(self.editor_root_splitter, 1)

        self.create_find_bar()
        editor_container_layout.addWidget(self.find_bar)
        self.middle_splitter.addWidget(self.editor_container)

        # Debug tool window: compact controls + debug tabs
        self.debug_panel = QFrame()
        self.debug_panel.setObjectName("DebugPanel")
        self.debug_panel.setMinimumHeight(34)
        self.debug_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        debug_panel_layout = QVBoxLayout(self.debug_panel)
        debug_panel_layout.setContentsMargins(0, 0, 0, 0)
        debug_panel_layout.setSpacing(0)

        debug_toolbar = QHBoxLayout()
        debug_toolbar.setContentsMargins(6, 4, 6, 4)
        debug_toolbar.setSpacing(5)
        lbl_debug = QLabel("Debug")
        lbl_debug.setObjectName("DebugToolTitle")
        debug_toolbar.addWidget(lbl_debug)

        self.btn_continue = self._make_icon_button("", "Continue (F5)", self.toggle_continue_halt, icon_kind="continue", accent=True)
        debug_toolbar.addWidget(self.btn_continue)

        self.btn_halt = None

        self.btn_step_over = self._make_icon_button("", "Step Over (F10)", self.step_over, icon_kind="step_over")
        debug_toolbar.addWidget(self.btn_step_over)

        self.btn_step_into = self._make_icon_button("", "Step Into (F11)", self.step_into, icon_kind="step_into")
        debug_toolbar.addWidget(self.btn_step_into)

        self.btn_step_out = self._make_icon_button("", "Step Out (Shift+F11)", self.step_out, icon_kind="step_out")
        debug_toolbar.addWidget(self.btn_step_out)

        self.btn_reset = self._make_icon_button("", "Reset Target", self.on_reset_click, "IconToolButtonAccent", icon_kind="reset", accent=True)
        debug_toolbar.addWidget(self.btn_reset)

        debug_toolbar.addWidget(self._make_toolbar_separator())
        debug_toolbar.addStretch()
        self.btn_debug_split_right = self._make_icon_button("", "Split current debug view right", self.split_debug_tab_right, size=26, icon_kind="split_right")
        debug_toolbar.addWidget(self.btn_debug_split_right)
        self.btn_debug_split_down = self._make_icon_button("", "Split current debug view down", self.split_debug_tab_down, size=26, icon_kind="split_down")
        debug_toolbar.addWidget(self.btn_debug_split_down)
        self.btn_debug_float = self._make_icon_button("", "Pop out current debug view", self.float_current_debug_tab, size=26, icon_kind="float")
        debug_toolbar.addWidget(self.btn_debug_float)
        self.btn_debug_restore = self._make_icon_button("", "Restore closed debug view", self.show_restore_debug_menu, size=26, icon_kind="restore")
        debug_toolbar.addWidget(self.btn_debug_restore)
        debug_toolbar.addWidget(self._make_toolbar_separator())
        self.btn_debug_min = self._make_icon_button("", "Minimize debug window", self.minimize_debug_tool_window, size=26, icon_kind="minimize")
        debug_toolbar.addWidget(self.btn_debug_min)
        self.btn_debug_max = self._make_icon_button("", "Maximize debug window", self.maximize_debug_tool_window, size=26, icon_kind="maximize")
        debug_toolbar.addWidget(self.btn_debug_max)
        self.btn_debug_close = self._make_icon_button("", "Hide debug window", self.hide_debug_tool_window, "IconToolButtonWarn", size=26, icon_kind="close", warn=True)
        debug_toolbar.addWidget(self.btn_debug_close)
        debug_panel_layout.addLayout(debug_toolbar)

        self.debug_root_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_debug_splitter(self.debug_root_splitter)
        self.debug_tabs = self._create_debug_tab_pane()
        self.debug_root_splitter.addWidget(self.debug_tabs)
        debug_panel_layout.addWidget(self.debug_root_splitter, 1)
        self.middle_splitter.addWidget(self.debug_panel)
        self.update_editor_container_minimum_height()

        # Console Tab
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setFont(create_code_font(10))
        self.add_debug_tab(self.txt_log, "Console")

        self.terminal_panel = TerminalPanel(self)
        self.add_debug_tab(self.terminal_panel, "Terminal")

        # Breakpoints Tab
        bp_widget = QWidget()
        bp_layout = QVBoxLayout(bp_widget)
        bp_layout.setContentsMargins(5, 5, 5, 5)
        
        bp_add_layout = QHBoxLayout()
        self.le_bp_addr = QLineEdit()
        self.le_bp_addr.setPlaceholderText("Address/function, optional condition: main if r0 == 3")
        btn_add_bp = QPushButton("Add Breakpoint")
        btn_add_bp.clicked.connect(self.add_breakpoint_manually)
        bp_add_layout.addWidget(self.le_bp_addr)
        bp_add_layout.addWidget(btn_add_bp)
        bp_layout.addLayout(bp_add_layout)
        
        self.tbl_breakpoints = AutoTableWidget(0, 6, [0.10, 0.18, 0.26, 0.26, 0.10, 0.10])
        self.tbl_breakpoints.setHorizontalHeaderLabels(["On", "Address", "Symbol", "Condition", "Hits", "Action"])
        self.tbl_breakpoints.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_breakpoints.itemChanged.connect(self.on_breakpoint_item_changed)
        bp_layout.addWidget(self.tbl_breakpoints)
        self.add_debug_tab(bp_widget, "Breakpoints")

        # Call Stack & Registers Tab
        stack_widget = QWidget()
        stack_layout = QHBoxLayout(stack_widget)
        stack_layout.setContentsMargins(5, 5, 5, 5)
        
        stack_left = QWidget()
        stack_left_layout = QVBoxLayout(stack_left)
        stack_left_layout.setContentsMargins(0, 0, 0, 0)
        
        stack_btn_layout = QHBoxLayout()
        btn_refresh_stack = QPushButton("Refresh")
        btn_refresh_stack.setToolTip("Refresh Call Stack and Registers")
        btn_refresh_stack.clicked.connect(self.request_regs_and_stack)
        stack_btn_layout.addWidget(btn_refresh_stack)
        stack_btn_layout.addStretch()
        stack_left_layout.addLayout(stack_btn_layout)

        self.tbl_stack = AutoTableWidget(0, 5, [0.10, 0.30, 0.35, 0.10, 0.15])
        self.tbl_stack.setHorizontalHeaderLabels(["Frame", "Function", "Source File", "Line", "PC"])
        self.tbl_stack.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_stack.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_stack.doubleClicked.connect(self.on_stack_frame_double_clicked)
        stack_left_layout.addWidget(self.tbl_stack)
        stack_layout.addWidget(stack_left, stretch=3)

        # Core Registers Sidebar
        reg_widget = QWidget()
        reg_layout = QVBoxLayout(reg_widget)
        reg_layout.setContentsMargins(0, 0, 0, 0)
        reg_layout.addWidget(QLabel("Core Registers (Halted):"))
        self.tbl_regs = AutoTableWidget(0, 3, [0.35, 0.35, 0.30])
        self.tbl_regs.setHorizontalHeaderLabels(["Register", "Hex", "Decimal"])
        self.tbl_regs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_regs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        reg_layout.addWidget(self.tbl_regs)
        stack_layout.addWidget(reg_widget, stretch=1)

        self.add_debug_tab(stack_widget, "Threads & Registers")

        self.svd_panel = SvdRegisterPanel()
        self.svd_panel.sig_load_requested.connect(self.select_svd_file)
        self.svd_panel.sig_reload_requested.connect(self.reload_svd_file)
        self.svd_panel.sig_refresh_requested.connect(self.request_svd_registers)
        self.right_tool_tabs = QTabWidget()
        self.right_tool_tabs.setObjectName("ToolWindowTabs")
        self.right_tool_tabs.setMinimumWidth(180)
        self.right_tool_tabs.currentChanged.connect(lambda *_: self.update_activity_buttons())
        self.right_tool_tabs.tabBar().hide()

        # -- Right Panel (Watch Tree) --
        self.watch_widget = QWidget()
        watch_layout = QVBoxLayout(self.watch_widget)
        watch_layout.setContentsMargins(0, 0, 0, 0)
        watch_layout.setSpacing(0)

        watch_expr_bar = QHBoxLayout()
        watch_expr_bar.setContentsMargins(6, 5, 6, 5)
        watch_expr_bar.setSpacing(5)
        self.le_watch_expr = QLineEdit()
        self.le_watch_expr.setObjectName("WatchExpressionInput")
        self.le_watch_expr.setPlaceholderText("Watch: variable, namespace::name, 0x20000000, float@0x20000000")
        self.le_watch_expr.setToolTip(
            "Add a variable, C/C++ expression, or typed address, e.g. "
            "namespace::name, 0x20000000, float@0x20000000, *(uint32_t*)0x20000000."
        )
        self.le_watch_expr.returnPressed.connect(self.add_watch_expression_from_input)
        watch_expr_bar.addWidget(self.le_watch_expr, 1)

        self.btn_add_watch_expr = QPushButton("Add")
        self.btn_add_watch_expr.setToolTip("Add variable, expression, or address to Watch")
        self.btn_add_watch_expr.clicked.connect(self.add_watch_expression_from_input)
        watch_expr_bar.addWidget(self.btn_add_watch_expr)
        watch_layout.addLayout(watch_expr_bar)

        self.tree_watch = WatchTreeWidget()
        self.tree_watch.setObjectName("WatchToolWindow")
        self.tree_watch.setMinimumWidth(150)
        self.tree_watch.setAlternatingRowColors(True)
        self.tree_watch.sig_targets_changed.connect(self.sync_engine_targets)
        self.tree_watch.sig_memory_write_req.connect(self.on_memory_write)
        self.tree_watch.sig_add_to_scope.connect(self.add_to_scope_from_tree)
        self.tree_watch.sig_expression_add_requested.connect(self.add_watch_expression)
        watch_layout.addWidget(self.tree_watch, 1)
        self.watch_tool_frame = self.register_tool_window("watch", "Watch", self.watch_widget, "watch", "right")
        self.svd_tool_frame = self.register_tool_window("svd", "Peripheral Registers", self.svd_panel, "peripheral", "right")
        self.right_splitter.addWidget(self.right_tool_tabs)

        # 设置分割窗口尺寸比例
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setStretchFactor(2, 1)
        self.main_splitter.setStretchFactor(3, 0)
        self.right_splitter.setStretchFactor(0, 1)
        self.right_splitter.setStretchFactor(1, 0)
        self.middle_splitter.setStretchFactor(0, 1)
        self.middle_splitter.setStretchFactor(1, 0)
        self.main_splitter.setSizes([44, 250, 1150, 44])
        self.right_splitter.setSizes([850, 300])
        self.middle_splitter.setSizes([500, 300])
        self.update_activity_buttons()

        self.statusBar().showMessage("Ready")

