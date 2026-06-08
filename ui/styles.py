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

QLabel {
    color: #abb2bf;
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
    font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 13pt;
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
    font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
    font-size: 13pt;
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
"""
