DARK_THEME = """
QMainWindow, QWidget {
    background-color: #282c34;
    color: #abb2bf;
    font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
    font-size: 10pt;
}

QFrame#ToolbarFrame {
    background-color: #21252b;
    border-bottom: 1px solid #3a3f4b;
}
QFrame#ActivityBar {
    background-color: #1f2329;
    border-right: 1px solid #3a3f4b;
}
QFrame#LeftActivityBar {
    background-color: #1f2329;
    border-right: 1px solid #3a3f4b;
}
QFrame#RightActivityBar {
    background-color: #1f2329;
    border-left: 1px solid #3a3f4b;
}
QPushButton#ActivityButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #7f848e;
    font-family: 'Segoe Fluent Icons', 'Segoe MDL2 Assets', 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 15pt;
    font-weight: 700;
}
QPushButton#ActivityButton:hover {
    background-color: #2c313a;
    color: #d7dae0;
}
QPushButton#ActivityButton:checked {
    background-color: #303642;
    color: #61afef;
    border-left: 3px solid #528bff;
}
QFrame#RightActivityBar QPushButton#ActivityButton:checked {
    border-left: 1px solid transparent;
    border-right: 3px solid #528bff;
}
QFrame#ToolbarSeparator {
    color: #3a3f4b;
    background-color: #3a3f4b;
    border: none;
    max-width: 1px;
}
QTabWidget#ToolWindowTabs::pane {
    border: none;
    background-color: #21252b;
}
QTreeWidget#WatchToolWindow {
    border-left: 1px solid #3a3f4b;
}
QWidget#ToolWindowFrame {
    background-color: #21252b;
}
QFrame#ToolWindowHeader {
    background-color: #21252b;
    border-bottom: 1px solid #303642;
    min-height: 28px;
}
QFrame#ToolWindowHeader:hover {
    background-color: #262b33;
}
QFrame#FloatingWindowHeader {
    background-color: #21252b;
    border-bottom: 1px solid #303642;
    min-height: 30px;
}
QLabel#FloatingWindowTitle {
    color: #d7dae0;
    font-weight: 600;
    padding: 0;
}
QLabel#ToolWindowTitle {
    color: #abb2bf;
    font-weight: 600;
    padding: 0;
}
QLabel#ToolWindowIcon {
    color: #61afef;
}

QLabel {
    color: #abb2bf;
}
QLabel#ProjectTitle {
    color: #ffffff;
    font-size: 14px;
    font-weight: 700;
    padding: 0 4px 0 0;
}

QPushButton {
    background-color: #2f343d;
    border: 1px solid #3e4451;
    border-radius: 4px;
    padding: 5px 11px;
    color: #abb2bf;
}
QPushButton:hover {
    background-color: #353b45;
    border-color: #528bff;
}
QPushButton:pressed {
    background-color: #3e4451;
    color: #d7dae0;
}
QPushButton:disabled {
    color: #5c6370;
    background-color: #282c34;
    border-color: #343a45;
}

QPushButton#btn_flash {
    background-color: #d19a66;
    color: #1f2329;
    border: none;
    font-weight: 600;
}
QPushButton#btn_flash:hover { background-color: #e5b07f; }
QPushButton#btn_reset {
    background-color: #528bff;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_reset:hover { background-color: #6ea0ff; }
QPushButton#btn_halt {
    background-color: #c678dd;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_halt:hover { background-color: #d68ced; }
QPushButton#btn_debug {
    background-color: #2f343d;
    color: #61afef;
    border: 1px solid #3e5f9f;
    font-weight: 600;
}
QPushButton#btn_debug:hover {
    background-color: #343b48;
    border-color: #61afef;
}
QPushButton#btn_monitor {
    background-color: transparent;
    color: #e06c75;
    border: 1px solid #e06c75;
    font-weight: 600;
}
QPushButton#btn_monitor:hover { background-color: #35272d; }
QPushButton#btn_monitor_active {
    background-color: #e06c75;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_monitor_active:hover { background-color: #ef7f88; }
QFrame#DebugPanel {
    background-color: #21252b;
    border-top: 1px solid #3a3f4b;
}
QSplitter#DebugContentSplitter::handle {
    background-color: #343a45;
}
QSplitter#DebugContentSplitter::handle:hover {
    background-color: #528bff;
}
QSplitter#EditorContentSplitter::handle {
    background-color: #343a45;
}
QSplitter#EditorContentSplitter::handle:hover {
    background-color: #528bff;
}
QTabWidget#DebugTabPane::pane {
    border: 1px solid #303642;
    background-color: #21252b;
}
QTabWidget#DebugTabPane QTabBar::tab {
    padding: 5px 12px;
    min-height: 20px;
}
QLabel#DebugToolTitle {
    color: #9da5b4;
    font-weight: 600;
    padding: 0 6px 0 2px;
}
QPushButton#IconToolButton,
QPushButton#IconToolButtonWarn,
QPushButton#IconToolButtonAccent {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #abb2bf;
    font-family: 'Segoe Fluent Icons', 'Segoe MDL2 Assets', 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 12pt;
    font-weight: 600;
}
QPushButton#IconToolButton:hover {
    background-color: #2c313a;
    border-color: #3e4451;
    color: #61afef;
}
QPushButton#IconToolButtonWarn:hover {
    background-color: #35272d;
    border-color: #e06c75;
    color: #e06c75;
}
QPushButton#IconToolButtonAccent:hover {
    background-color: #26344d;
    border-color: #528bff;
    color: #80aaff;
}
QPushButton#IconToolButton:disabled,
QPushButton#IconToolButtonWarn:disabled,
QPushButton#IconToolButtonAccent:disabled {
    color: #4b5363;
    background-color: transparent;
    border-color: transparent;
}
QPushButton#TopIconButton,
QPushButton#TopIconButtonBuild,
QPushButton#TopIconButtonDownload,
QPushButton#TopIconButtonRun,
QPushButton#TopIconButtonStop {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #abb2bf;
}
QPushButton#TopIconButton:hover,
QPushButton#TopIconButtonBuild:hover,
QPushButton#TopIconButtonRun:hover {
    background-color: #2c313a;
    border-color: #3e4451;
}
QPushButton#TopIconButtonDownload {
    background-color: #2f5d43;
    border-color: #3f7655;
}
QPushButton#TopIconButtonDownload:hover {
    background-color: #3a704f;
    border-color: #67b47a;
}
QPushButton#TopIconButtonRun {
    background-color: #2f7d46;
    border-color: #3f9857;
}
QPushButton#TopIconButtonRun:hover {
    background-color: #3f9857;
    border-color: #63c174;
}
QPushButton#TopIconButtonStop {
    background-color: #c65353;
    border-color: #d96767;
}
QPushButton#TopIconButtonStop:hover {
    background-color: #d96767;
    border-color: #ef8585;
}
QPushButton#TopIconButton:pressed,
QPushButton#TopIconButtonBuild:pressed,
QPushButton#TopIconButtonDownload:pressed,
QPushButton#TopIconButtonRun:pressed,
QPushButton#TopIconButtonStop:pressed {
    background-color: #3a404c;
}
QPushButton#TopIconButton:disabled,
QPushButton#TopIconButtonBuild:disabled,
QPushButton#TopIconButtonDownload:disabled,
QPushButton#TopIconButtonRun:disabled,
QPushButton#TopIconButtonStop:disabled {
    color: #4b5363;
    background-color: transparent;
    border-color: transparent;
}

QLineEdit, QComboBox {
    background-color: #1f2329;
    border: 1px solid #3e4451;
    border-radius: 4px;
    padding: 4px 7px;
    color: #abb2bf;
    selection-background-color: #3e5f9f;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #528bff;
}
QCheckBox {
    spacing: 6px;
    color: #abb2bf;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #3e4451;
    border-radius: 3px;
    background-color: #1f2329;
}
QCheckBox::indicator:checked {
    background-color: #528bff;
    border-color: #528bff;
}
QFrame#FindBar {
    background-color: #21252b;
    border-top: 1px solid #3a3f4b;
}
QLineEdit#FindInput {
    background-color: #1f2329;
    border-color: #3e4451;
    min-width: 170px;
}
QLabel#FindStatusLabel,
QLabel#SearchStatusLabel,
QLabel#SearchScopeLabel {
    color: #8b93a1;
}
QPushButton#SearchReplaceButton {
    background-color: #528bff;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QTableWidget#SearchResultsTable {
    background-color: #21252b;
    alternate-background-color: #252a32;
    border: 1px solid #3a3f4b;
    color: #abb2bf;
    gridline-color: #333946;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #21252b;
    border: 1px solid #3e4451;
    selection-background-color: #2c313a;
    selection-color: #d7dae0;
}

QTabWidget::pane {
    border: 1px solid #3a3f4b;
    background-color: #282c34;
    top: -1px;
}
QTabBar::tab {
    background-color: #21252b;
    color: #7f848e;
    padding: 7px 14px;
    border: none;
    border-right: 1px solid #303642;
    min-height: 22px;
}
QTabBar::tab:hover {
    background-color: #262b33;
    color: #abb2bf;
}
QTabBar::tab:selected {
    background-color: #2b303a;
    color: #d7dae0;
    border-bottom: 3px solid #528bff;
}

QTreeWidget, QTreeView, QTableWidget {
    background-color: #21252b;
    alternate-background-color: #252a32;
    border: 1px solid #3a3f4b;
    color: #abb2bf;
    gridline-color: #333946;
    outline: none;
    selection-background-color: #323844;
    selection-color: #d7dae0;
}
QTreeWidget::item, QTreeView::item {
    min-height: 24px;
    padding: 2px 4px;
}
QTreeWidget::item:hover, QTreeView::item:hover {
    background-color: #2c313a;
}
QTreeWidget::item:selected, QTreeView::item:selected {
    background-color: #353b45;
    color: #d7dae0;
}
QWidget#TerminalPanel {
    background-color: #1f2329;
}
QPlainTextEdit#TerminalOutput {
    background-color: #1b1f25;
    color: #d7dae0;
    border: 1px solid #303642;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    selection-background-color: #3e5f9f;
    padding: 6px 8px;
}
QLabel#TerminalCwdLabel {
    color: #7f848e;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 9pt;
}
QHeaderView::section {
    background-color: #252a32;
    color: #9da5b4;
    border: none;
    border-right: 1px solid #3a3f4b;
    border-bottom: 1px solid #3a3f4b;
    padding: 5px 7px;
    font-weight: 600;
}
QFrame#ScopePlotPane {
    background-color: #181a1f;
    border: 1px solid #2c313a;
}
QFrame#ScopeSidebar {
    background-color: #1f2329;
    border: 1px solid #2c313a;
}
QFrame#ScopeInspector {
    background-color: #21252b;
    border: 1px solid #3a3f4b;
    border-radius: 6px;
}
QLabel#ScopeInspectorTitle {
    color: #9da5b4;
    font-weight: 600;
    letter-spacing: 0;
}
QLabel#ScopeInspectorValue {
    color: #d7dae0;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 11pt;
    font-weight: 600;
}
QLabel#ScopeInspectorSecondary {
    color: #8b93a1;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 9pt;
}
QTableWidget#ScopeSignalsTable {
    background-color: #21252b;
    alternate-background-color: #252a32;
    border: 1px solid #3a3f4b;
    color: #abb2bf;
    gridline-color: #333946;
}
QTableWidget#ScopeSignalsTable::item {
    padding: 3px 6px;
}
QTableWidget#ScopeSignalsTable::item:selected {
    background-color: #353b45;
    color: #d7dae0;
}
QTableWidget#ScopeSignalsTable QHeaderView::section {
    background-color: #20242a;
    color: #9da5b4;
    border: none;
    border-right: 1px solid #3a3f4b;
    border-bottom: 1px solid #3a3f4b;
    padding: 4px 6px;
    font-weight: 600;
}
QSplitter#ScopeSplitter::handle {
    background-color: #343a45;
}
QSplitter#ScopeSplitter::handle:horizontal {
    width: 8px;
}
QSplitter#ScopeSplitter::handle:hover {
    background-color: #528bff;
}
QLabel#ScopeSectionLabel {
    color: #d7dae0;
    font-weight: 600;
    padding: 2px 0;
}
QPushButton#ScopeRemoveButton {
    color: #e06c75;
    background-color: transparent;
    border: 1px solid #5a3038;
    padding: 3px 8px;
}
QPushButton#ScopeRemoveButton:hover {
    color: #ffffff;
    background-color: #5a3038;
    border-color: #e06c75;
}
QWidget#SvdPanel {
    background-color: #282c34;
}
QTreeWidget#SvdTree, QTableWidget#SvdFieldsTable {
    background-color: #21252b;
    alternate-background-color: #252a32;
    border: 1px solid #3a3f4b;
    color: #abb2bf;
    gridline-color: #333946;
    selection-background-color: #353b45;
}
QFrame#SvdInspector {
    background-color: #21252b;
    border: 1px solid #3a3f4b;
    border-radius: 4px;
}
QLabel#SvdStatusLabel,
QLabel#SvdHintLabel {
    color: #8b93a1;
}
QLabel#SvdInspectorTitle {
    color: #d7dae0;
    font-weight: 600;
}
QLabel#SvdInspectorValue {
    color: #abb2bf;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
}
QSplitter#SvdSplitter::handle {
    background-color: #343a45;
}
QSplitter#SvdSplitter::handle:hover {
    background-color: #528bff;
}

QPlainTextEdit {
    background-color: #282c34;
    color: #abb2bf;
    border: 1px solid #3a3f4b;
    selection-background-color: #3e5f9f;
    selection-color: #ffffff;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
}
QPlainTextEdit#CodeEditor {
    background-color: #282c34;
    border: none;
    padding: 0;
    color: #abb2bf;
}
QWidget#LineNumberArea {
    background-color: #1f2329;
    border-right: 1px solid #3a3f4b;
}

QSplitter::handle {
    background-color: #3a3f4b;
}
QSplitter::handle:horizontal {
    width: 6px;
}
QSplitter::handle:vertical {
    height: 6px;
}
QSplitter::handle:hover {
    background-color: #528bff;
}

QMenu {
    background-color: #21252b;
    border: 1px solid #3e4451;
    color: #abb2bf;
    padding: 4px;
}
QMenu::item {
    padding: 5px 24px 5px 10px;
}
QMenu::item:selected {
    background-color: #353b45;
    color: #d7dae0;
}
QListView#CodeCompletionPopup {
    background-color: #20252d;
    color: #d7dae0;
    border: 1px solid #3b4350;
    border-radius: 6px;
    padding: 4px 2px;
    outline: none;
}
QListView#CodeCompletionPopup::item {
    min-height: 28px;
    padding: 0;
}
QListView#CodeCompletionPopup::item:selected {
    background-color: transparent;
}

QStatusBar {
    background-color: #1f2329;
    color: #9da5b4;
    border-top: 1px solid #3a3f4b;
}

QScrollBar:vertical {
    background-color: #252a32;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background-color: #4b5363;
    min-height: 26px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background-color: #5c6678;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background-color: #252a32;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background-color: #4b5363;
    min-width: 26px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #5c6678;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
"""

LIGHT_THEME = """
QMainWindow, QWidget {
    background-color: #f4f6fa;
    color: #2b2f36;
    font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
    font-size: 10pt;
}
QFrame#ToolbarFrame {
    background-color: #eef1f6;
    border-bottom: 1px solid #d8dde8;
}
QFrame#ActivityBar {
    background-color: #eef1f6;
    border-right: 1px solid #d8dde8;
}
QFrame#LeftActivityBar {
    background-color: #eef1f6;
    border-right: 1px solid #d8dde8;
}
QFrame#RightActivityBar {
    background-color: #eef1f6;
    border-left: 1px solid #d8dde8;
}
QPushButton#ActivityButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #6b7280;
    font-family: 'Segoe Fluent Icons', 'Segoe MDL2 Assets', 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 15pt;
    font-weight: 700;
}
QPushButton#ActivityButton:hover {
    background-color: #e3ecff;
    color: #111827;
}
QPushButton#ActivityButton:checked {
    background-color: #dbe8ff;
    color: #2563eb;
    border-left: 3px solid #477be8;
}
QFrame#RightActivityBar QPushButton#ActivityButton:checked {
    border-left: 1px solid transparent;
    border-right: 3px solid #477be8;
}
QFrame#ToolbarSeparator {
    color: #d8dde8;
    background-color: #d8dde8;
    border: none;
    max-width: 1px;
}
QTabWidget#ToolWindowTabs::pane {
    border: none;
    background-color: #ffffff;
}
QTreeWidget#WatchToolWindow {
    border-left: 1px solid #d8dde8;
}
QWidget#ToolWindowFrame {
    background-color: #ffffff;
}
QFrame#ToolWindowHeader {
    background-color: #ffffff;
    border-bottom: 1px solid #d8dde8;
    min-height: 28px;
}
QFrame#ToolWindowHeader:hover {
    background-color: #f3f6fb;
}
QFrame#FloatingWindowHeader {
    background-color: #ffffff;
    border-bottom: 1px solid #d8dde8;
    min-height: 30px;
}
QLabel#FloatingWindowTitle {
    color: #334155;
    font-weight: 600;
    padding: 0;
}
QLabel#ToolWindowTitle {
    color: #334155;
    font-weight: 600;
    padding: 0;
}
QLabel#ToolWindowIcon {
    color: #2563eb;
}
QPushButton {
    background-color: #ffffff;
    border: 1px solid #cbd2df;
    border-radius: 4px;
    padding: 5px 11px;
    color: #2b2f36;
}
QPushButton:hover { background-color: #eef4ff; border-color: #477be8; }
QPushButton:pressed { background-color: #477be8; color: white; }
QLineEdit, QComboBox {
    background-color: #ffffff;
    border: 1px solid #cbd2df;
    border-radius: 4px;
    padding: 4px 7px;
    color: #2b2f36;
}
QLineEdit:focus, QComboBox:focus { border-color: #477be8; }
QCheckBox {
    spacing: 6px;
    color: #2b2f36;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #cbd2df;
    border-radius: 3px;
    background-color: #ffffff;
}
QCheckBox::indicator:checked {
    background-color: #477be8;
    border-color: #477be8;
}
QFrame#FindBar {
    background-color: #ffffff;
    border-top: 1px solid #d8dde8;
}
QLineEdit#FindInput {
    background-color: #ffffff;
    border-color: #cbd2df;
    min-width: 170px;
}
QLabel#FindStatusLabel,
QLabel#SearchStatusLabel,
QLabel#SearchScopeLabel {
    color: #6b7280;
}
QPushButton#SearchReplaceButton {
    background-color: #477be8;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QTableWidget#SearchResultsTable {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    border: 1px solid #d8dde8;
    color: #2b2f36;
    gridline-color: #e5e9f0;
}
QTreeWidget, QTreeView, QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    border: 1px solid #d8dde8;
    gridline-color: #e5e9f0;
    color: #2b2f36;
    outline: none;
    selection-background-color: #dbe8ff;
}
QWidget#TerminalPanel {
    background-color: #eef1f6;
}
QPlainTextEdit#TerminalOutput {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d8dde8;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    selection-background-color: #c7dbff;
    padding: 6px 8px;
}
QLabel#TerminalCwdLabel {
    color: #6b7280;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 9pt;
}
QHeaderView::section {
    background-color: #eef1f6;
    color: #4b5565;
    border: none;
    border-right: 1px solid #d8dde8;
    border-bottom: 1px solid #d8dde8;
    padding: 5px 7px;
    font-weight: 600;
}
QFrame#ScopePlotPane {
    background-color: #f7f8fb;
    border: 1px solid #d8dde8;
}
QFrame#ScopeSidebar {
    background-color: #eef1f6;
    border: 1px solid #d8dde8;
}
QFrame#ScopeInspector {
    background-color: #ffffff;
    border: 1px solid #d8dde8;
    border-radius: 6px;
}
QLabel#ScopeInspectorTitle {
    color: #6b7280;
    font-weight: 600;
}
QLabel#ScopeInspectorValue {
    color: #111827;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 11pt;
    font-weight: 600;
}
QLabel#ScopeInspectorSecondary {
    color: #6b7280;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
    font-size: 9pt;
}
QTableWidget#ScopeSignalsTable {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    border: 1px solid #d8dde8;
    color: #2b2f36;
    gridline-color: #e5e9f0;
}
QTableWidget#ScopeSignalsTable::item {
    padding: 3px 6px;
}
QTableWidget#ScopeSignalsTable::item:selected {
    background-color: #dbe8ff;
    color: #2b2f36;
}
QTableWidget#ScopeSignalsTable QHeaderView::section {
    background-color: #eef1f6;
    color: #4b5565;
    border: none;
    border-right: 1px solid #d8dde8;
    border-bottom: 1px solid #d8dde8;
    padding: 4px 6px;
    font-weight: 600;
}
QSplitter#ScopeSplitter::handle {
    background-color: #d8dde8;
}
QSplitter#ScopeSplitter::handle:horizontal {
    width: 8px;
}
QSplitter#ScopeSplitter::handle:hover {
    background-color: #477be8;
}
QLabel#ScopeSectionLabel {
    color: #111827;
    font-weight: 600;
    padding: 2px 0;
}
QPushButton#ScopeRemoveButton {
    color: #dc2626;
    background-color: #fff7f7;
    border: 1px solid #fecaca;
    padding: 3px 8px;
}
QPushButton#ScopeRemoveButton:hover {
    color: #ffffff;
    background-color: #dc2626;
    border-color: #dc2626;
}
QWidget#SvdPanel {
    background-color: #f4f6fa;
}
QTreeWidget#SvdTree, QTableWidget#SvdFieldsTable {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    border: 1px solid #d8dde8;
    color: #2b2f36;
    gridline-color: #e5e9f0;
    selection-background-color: #dbe8ff;
}
QFrame#SvdInspector {
    background-color: #ffffff;
    border: 1px solid #d8dde8;
    border-radius: 4px;
}
QLabel#SvdStatusLabel,
QLabel#SvdHintLabel {
    color: #6b7280;
}
QLabel#SvdInspectorTitle {
    color: #111827;
    font-weight: 600;
}
QLabel#SvdInspectorValue {
    color: #2b2f36;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
}
QSplitter#SvdSplitter::handle {
    background-color: #d8dde8;
}
QSplitter#SvdSplitter::handle:hover {
    background-color: #477be8;
}
QPlainTextEdit {
    background-color: #ffffff;
    color: #2b2f36;
    border: 1px solid #d8dde8;
    selection-background-color: #b8d5ff;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
}
QPlainTextEdit#CodeEditor { border: none; }
QWidget#LineNumberArea {
    background-color: #eef1f6;
    border-right: 1px solid #d8dde8;
}
QSplitter::handle { background-color: #d8dde8; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QStatusBar {
    background-color: #eef1f6;
    color: #4b5565;
    border-top: 1px solid #d8dde8;
}
QTabWidget::pane { border: 1px solid #d8dde8; background-color: #ffffff; top: -1px; }
QTabBar::tab {
    background-color: #eef1f6;
    color: #6b7280;
    padding: 7px 14px;
    border: none;
    border-right: 1px solid #d8dde8;
    min-height: 22px;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #111827;
    border-bottom: 3px solid #477be8;
}
QPushButton#btn_flash { background-color: #d97706; color: white; border: none; font-weight: 600; }
QPushButton#btn_reset { background-color: #477be8; color: white; border: none; font-weight: 600; }
QPushButton#btn_halt { background-color: #8b5cf6; color: white; border: none; font-weight: 600; }
QPushButton#btn_debug { background-color: #eef4ff; color: #2563eb; border: 1px solid #bfdbfe; font-weight: 600; }
QPushButton#btn_monitor { background-color: transparent; color: #dc2626; border: 1px solid #dc2626; font-weight: 600; }
QPushButton#btn_monitor_active { background-color: #dc2626; color: white; border: none; font-weight: 600; }
QFrame#DebugPanel {
    background-color: #ffffff;
    border-top: 1px solid #d8dde8;
}
QSplitter#DebugContentSplitter::handle {
    background-color: #d8dde8;
}
QSplitter#DebugContentSplitter::handle:hover {
    background-color: #477be8;
}
QSplitter#EditorContentSplitter::handle {
    background-color: #d8dde8;
}
QSplitter#EditorContentSplitter::handle:hover {
    background-color: #477be8;
}
QTabWidget#DebugTabPane::pane {
    border: 1px solid #d8dde8;
    background-color: #ffffff;
}
QTabWidget#DebugTabPane QTabBar::tab {
    padding: 5px 12px;
    min-height: 20px;
}
QLabel#DebugToolTitle {
    color: #4b5565;
    font-weight: 600;
    padding: 0 6px 0 2px;
}
QPushButton#IconToolButton,
QPushButton#IconToolButtonWarn,
QPushButton#IconToolButtonAccent {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #4b5565;
    font-family: 'Segoe Fluent Icons', 'Segoe MDL2 Assets', 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 12pt;
    font-weight: 600;
}
QPushButton#IconToolButton:hover {
    background-color: #eef4ff;
    border-color: #bfdbfe;
    color: #2563eb;
}
QPushButton#IconToolButtonWarn:hover {
    background-color: #fff7f7;
    border-color: #fecaca;
    color: #dc2626;
}
QPushButton#IconToolButtonAccent:hover {
    background-color: #eef4ff;
    border-color: #bfdbfe;
    color: #2563eb;
}
QPushButton#IconToolButton:disabled,
QPushButton#IconToolButtonWarn:disabled,
QPushButton#IconToolButtonAccent:disabled {
    color: #c2c8d1;
    background-color: transparent;
    border-color: transparent;
}
QPushButton#TopIconButton,
QPushButton#TopIconButtonBuild,
QPushButton#TopIconButtonDownload,
QPushButton#TopIconButtonRun,
QPushButton#TopIconButtonStop {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #4b5565;
}
QPushButton#TopIconButton:hover,
QPushButton#TopIconButtonBuild:hover,
QPushButton#TopIconButtonRun:hover {
    background-color: #eef4ff;
    border-color: #bfdbfe;
}
QPushButton#TopIconButtonDownload {
    background-color: #16a34a;
    border-color: #15803d;
}
QPushButton#TopIconButtonDownload:hover {
    background-color: #15803d;
    border-color: #166534;
}
QPushButton#TopIconButtonRun {
    background-color: #16a34a;
    border-color: #15803d;
}
QPushButton#TopIconButtonRun:hover {
    background-color: #15803d;
    border-color: #166534;
}
QPushButton#TopIconButtonStop {
    background-color: #dc2626;
    border-color: #b91c1c;
}
QPushButton#TopIconButtonStop:hover {
    background-color: #b91c1c;
    border-color: #991b1b;
}
QPushButton#TopIconButton:pressed,
QPushButton#TopIconButtonBuild:pressed,
QPushButton#TopIconButtonDownload:pressed,
QPushButton#TopIconButtonRun:pressed,
QPushButton#TopIconButtonStop:pressed {
    background-color: #dbe8ff;
}
QPushButton#TopIconButton:disabled,
QPushButton#TopIconButtonBuild:disabled,
QPushButton#TopIconButtonDownload:disabled,
QPushButton#TopIconButtonRun:disabled,
QPushButton#TopIconButtonStop:disabled {
    color: #c2c8d1;
    background-color: transparent;
    border-color: transparent;
}

QMainWindow, QWidget {
    background-color: #fafafa;
    color: #383a42;
    font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
    font-size: 10pt;
}
QLabel {
    color: #383a42;
}
QLabel#ProjectTitle {
    color: #383a42;
    font-size: 14px;
    font-weight: 700;
    padding: 0 4px 0 0;
}
QFrame#ToolbarFrame {
    background-color: #f4f4f4;
    border-bottom: 1px solid #d7dae0;
}
QFrame#ToolbarSeparator {
    color: #d7dae0;
    background-color: #d7dae0;
    border: none;
    max-width: 1px;
}
QFrame#ActivityBar,
QFrame#LeftActivityBar,
QFrame#RightActivityBar {
    background-color: #f4f4f4;
}
QFrame#ActivityBar,
QFrame#LeftActivityBar {
    border-right: 1px solid #d7dae0;
}
QFrame#RightActivityBar {
    border-left: 1px solid #d7dae0;
}
QPushButton#ActivityButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #4b5263;
}
QPushButton#ActivityButton:hover {
    background-color: #e8f0fe;
    color: #4078f2;
}
QPushButton#ActivityButton:checked {
    background-color: #e5efff;
    color: #4078f2;
    border-left: 3px solid #4078f2;
}
QFrame#RightActivityBar QPushButton#ActivityButton:checked {
    border-left: 1px solid transparent;
    border-right: 3px solid #4078f2;
}
QWidget#ToolWindowFrame,
QFrame#ToolWindowHeader,
QTabWidget#ToolWindowTabs::pane {
    background-color: #ffffff;
}
QFrame#ToolWindowHeader {
    border-bottom: 1px solid #d7dae0;
}
QFrame#ToolWindowHeader:hover {
    background-color: #f0f2f5;
}
QFrame#FloatingWindowHeader {
    background-color: #ffffff;
    border-bottom: 1px solid #d7dae0;
    min-height: 30px;
}
QLabel#FloatingWindowTitle {
    color: #383a42;
    font-weight: 600;
    padding: 0;
}
QLabel#ToolWindowTitle {
    color: #383a42;
    font-weight: 600;
}
QLabel#ToolWindowIcon {
    color: #4078f2;
}
QPushButton {
    background-color: #ffffff;
    border: 1px solid #c8ccd6;
    border-radius: 4px;
    padding: 5px 11px;
    color: #383a42;
}
QPushButton:hover {
    background-color: #f0f5ff;
    border-color: #8fb1ff;
    color: #20232a;
}
QPushButton:pressed {
    background-color: #d7e7ff;
    color: #20232a;
}
QPushButton:disabled {
    color: #a0a1a7;
    background-color: #f4f4f4;
    border-color: #d7dae0;
}
QLineEdit, QComboBox {
    background-color: #ffffff;
    border: 1px solid #c8ccd6;
    border-radius: 4px;
    padding: 4px 7px;
    color: #383a42;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #4078f2;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    border: 1px solid #c8ccd6;
    color: #383a42;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QCheckBox {
    spacing: 6px;
    color: #383a42;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #c8ccd6;
    border-radius: 3px;
    background-color: #ffffff;
}
QCheckBox::indicator:hover {
    border-color: #4078f2;
}
QCheckBox::indicator:checked {
    background-color: #4078f2;
    border-color: #4078f2;
}
QTreeWidget, QTreeView, QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f6f8fa;
    border: 1px solid #d7dae0;
    color: #383a42;
    gridline-color: #e5e8ef;
    outline: none;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QTreeWidget::item, QTreeView::item {
    min-height: 24px;
    padding: 2px 4px;
}
QTreeWidget::item:hover, QTreeView::item:hover {
    background-color: #f0f2f5;
}
QTreeWidget::item:selected, QTreeView::item:selected,
QTableWidget::item:selected {
    background-color: #d7e7ff;
    color: #383a42;
}
QHeaderView::section {
    background-color: #f0f0f0;
    color: #4b5263;
    border: none;
    border-right: 1px solid #d7dae0;
    border-bottom: 1px solid #d7dae0;
    padding: 5px 7px;
    font-weight: 600;
}
QTabWidget::pane {
    border: 1px solid #d7dae0;
    background-color: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background-color: #f0f0f0;
    color: #696c77;
    padding: 7px 14px;
    border: none;
    border-right: 1px solid #d7dae0;
    min-height: 22px;
}
QTabBar::tab:hover {
    background-color: #f6f8fa;
    color: #383a42;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #20232a;
    border-bottom: 3px solid #4078f2;
}
QPlainTextEdit {
    background-color: #ffffff;
    color: #383a42;
    border: 1px solid #d7dae0;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
    font-family: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace;
}
QPlainTextEdit#CodeEditor {
    background-color: #fafafa;
    color: #383a42;
    border: none;
    padding: 0;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QWidget#LineNumberArea {
    background-color: #f4f4f4;
    border-right: 1px solid #d7dae0;
}
QFrame#FindBar {
    background-color: #ffffff;
    border-top: 1px solid #d7dae0;
}
QLabel#FindStatusLabel,
QLabel#SearchStatusLabel,
QLabel#SearchScopeLabel {
    color: #696c77;
}
QPushButton#SearchReplaceButton,
QPushButton#btn_reset {
    background-color: #4078f2;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_flash {
    background-color: #c18401;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_halt {
    background-color: #a626a4;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QPushButton#btn_debug {
    background-color: #eef4ff;
    color: #4078f2;
    border: 1px solid #b7ccff;
    font-weight: 600;
}
QPushButton#btn_monitor {
    background-color: transparent;
    color: #e45649;
    border: 1px solid #e45649;
    font-weight: 600;
}
QPushButton#btn_monitor_active {
    background-color: #e45649;
    color: #ffffff;
    border: none;
    font-weight: 600;
}
QFrame#DebugPanel {
    background-color: #ffffff;
    border-top: 1px solid #d7dae0;
}
QSplitter::handle,
QSplitter#DebugContentSplitter::handle,
QSplitter#EditorContentSplitter::handle,
QSplitter#ScopeSplitter::handle,
QSplitter#SvdSplitter::handle {
    background-color: #d7dae0;
}
QSplitter::handle:horizontal {
    width: 6px;
}
QSplitter::handle:vertical {
    height: 6px;
}
QSplitter::handle:hover,
QSplitter#DebugContentSplitter::handle:hover,
QSplitter#EditorContentSplitter::handle:hover,
QSplitter#ScopeSplitter::handle:hover,
QSplitter#SvdSplitter::handle:hover {
    background-color: #4078f2;
}
QTabWidget#DebugTabPane::pane {
    border: 1px solid #d7dae0;
    background-color: #ffffff;
}
QLabel#DebugToolTitle {
    color: #4b5263;
    font-weight: 600;
}
QPushButton#IconToolButton,
QPushButton#IconToolButtonWarn,
QPushButton#IconToolButtonAccent {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #4b5263;
}
QPushButton#IconToolButton:hover {
    background-color: #e8f0fe;
    border-color: #c7d7f5;
    color: #4078f2;
}
QPushButton#IconToolButtonWarn:hover {
    background-color: #fff1f0;
    border-color: #f1b3af;
    color: #e45649;
}
QPushButton#IconToolButtonAccent:hover {
    background-color: #e8f0fe;
    border-color: #c7d7f5;
    color: #4078f2;
}
QPushButton#IconToolButton:disabled,
QPushButton#IconToolButtonWarn:disabled,
QPushButton#IconToolButtonAccent:disabled {
    color: #a0a1a7;
    background-color: transparent;
    border-color: transparent;
}
QPushButton#TopIconButton,
QPushButton#TopIconButtonBuild,
QPushButton#TopIconButtonDownload,
QPushButton#TopIconButtonRun,
QPushButton#TopIconButtonStop {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    color: #4b5263;
}
QPushButton#TopIconButton:hover,
QPushButton#TopIconButtonBuild:hover {
    background-color: #e8f0fe;
    border-color: #c7d7f5;
    color: #4078f2;
}
QPushButton#TopIconButtonDownload,
QPushButton#TopIconButtonRun {
    background-color: #50a14f;
    border-color: #3f8f3f;
    color: #ffffff;
}
QPushButton#TopIconButtonDownload:hover,
QPushButton#TopIconButtonRun:hover {
    background-color: #448b43;
    border-color: #357a35;
    color: #ffffff;
}
QPushButton#TopIconButtonStop {
    background-color: #e45649;
    border-color: #ca3f36;
    color: #ffffff;
}
QPushButton#TopIconButtonStop:hover {
    background-color: #ca3f36;
    border-color: #b7352e;
    color: #ffffff;
}
QPushButton#TopIconButton:pressed,
QPushButton#TopIconButtonBuild:pressed,
QPushButton#TopIconButtonDownload:pressed,
QPushButton#TopIconButtonRun:pressed,
QPushButton#TopIconButtonStop:pressed {
    background-color: #d7e7ff;
}
QPushButton#TopIconButton:disabled,
QPushButton#TopIconButtonBuild:disabled,
QPushButton#TopIconButtonDownload:disabled,
QPushButton#TopIconButtonRun:disabled,
QPushButton#TopIconButtonStop:disabled {
    color: #a0a1a7;
    background-color: transparent;
    border-color: transparent;
}
QWidget#TerminalPanel {
    background-color: #f4f4f4;
}
QPlainTextEdit#TerminalOutput {
    background-color: #ffffff;
    color: #383a42;
    border: 1px solid #d7dae0;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QLabel#TerminalCwdLabel {
    color: #696c77;
}
QFrame#ScopePlotPane {
    background-color: #fafafa;
    border: 1px solid #d7dae0;
}
QFrame#ScopeSidebar {
    background-color: #f4f4f4;
    border: 1px solid #d7dae0;
}
QFrame#ScopeInspector {
    background-color: #ffffff;
    border: 1px solid #d7dae0;
    border-radius: 6px;
}
QLabel#ScopeInspectorTitle,
QLabel#ScopeInspectorSecondary {
    color: #696c77;
}
QLabel#ScopeInspectorValue,
QLabel#ScopeSectionLabel {
    color: #383a42;
}
QTableWidget#ScopeSignalsTable {
    background-color: #ffffff;
    alternate-background-color: #f6f8fa;
    border: 1px solid #d7dae0;
    color: #383a42;
    gridline-color: #e5e8ef;
}
QTableWidget#ScopeSignalsTable::item:selected {
    background-color: #d7e7ff;
    color: #383a42;
}
QTableWidget#ScopeSignalsTable QHeaderView::section {
    background-color: #f0f0f0;
    color: #4b5263;
    border: none;
    border-right: 1px solid #d7dae0;
    border-bottom: 1px solid #d7dae0;
}
QPushButton#ScopeRemoveButton {
    color: #e45649;
    background-color: #fff7f7;
    border: 1px solid #f1b3af;
}
QPushButton#ScopeRemoveButton:hover {
    color: #ffffff;
    background-color: #e45649;
    border-color: #e45649;
}
QWidget#SvdPanel {
    background-color: #fafafa;
}
QTreeWidget#SvdTree,
QTableWidget#SvdFieldsTable {
    background-color: #ffffff;
    alternate-background-color: #f6f8fa;
    border: 1px solid #d7dae0;
    color: #383a42;
    gridline-color: #e5e8ef;
    selection-background-color: #d7e7ff;
    selection-color: #383a42;
}
QFrame#SvdInspector {
    background-color: #ffffff;
    border: 1px solid #d7dae0;
    border-radius: 4px;
}
QLabel#SvdStatusLabel,
QLabel#SvdHintLabel {
    color: #696c77;
}
QLabel#SvdInspectorTitle {
    color: #383a42;
    font-weight: 600;
}
QLabel#SvdInspectorValue {
    color: #383a42;
}
QMenu {
    background-color: #ffffff;
    border: 1px solid #c8ccd6;
    color: #383a42;
    padding: 4px;
}
QMenu::item {
    padding: 5px 24px 5px 10px;
}
QMenu::item:selected {
    background-color: #d7e7ff;
    color: #383a42;
}
QListView#CodeCompletionPopup {
    background-color: #ffffff;
    color: #383a42;
    border: 1px solid #c8ccd6;
    border-radius: 6px;
    padding: 4px 2px;
    outline: none;
}
QListView#CodeCompletionPopup::item {
    min-height: 28px;
    padding: 0;
}
QListView#CodeCompletionPopup::item:selected {
    background-color: transparent;
}
QStatusBar {
    background-color: #f4f4f4;
    color: #696c77;
    border-top: 1px solid #d7dae0;
}
QScrollBar:vertical {
    background-color: #f0f0f0;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background-color: #c2c7d0;
    min-height: 26px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background-color: #a8afbc;
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background-color: #f0f0f0;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background-color: #c2c7d0;
    min-width: 26px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #a8afbc;
}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {
    width: 0;
}
"""
