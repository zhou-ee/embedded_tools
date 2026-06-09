from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QDialogButtonBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ui.components import AutoTableWidget


class GlobalSearchDialog(QDialog):
    def __init__(self, owner, replace_mode=False, query=""):
        super().__init__(owner)
        self.owner = owner
        self.replace_mode = bool(replace_mode)
        self.results = []

        self.setWindowTitle("Replace in Files" if self.replace_mode else "Find in Files")
        self.resize(960, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        scope_text = owner.project_dir or "No project opened"
        self.lbl_scope = QLabel(f"Scope: {scope_text}")
        self.lbl_scope.setObjectName("SearchScopeLabel")
        layout.addWidget(self.lbl_scope)

        query_row = QHBoxLayout()
        query_row.setSpacing(6)
        query_row.addWidget(QLabel("Find:"))
        self.le_query = QLineEdit()
        self.le_query.setPlaceholderText("Text to find")
        self.le_query.setText(query or "")
        query_row.addWidget(self.le_query, 1)
        self.chk_case = QCheckBox("Match case")
        query_row.addWidget(self.chk_case)
        self.btn_search = QPushButton("Search")
        self.btn_search.setToolTip("Find in Files (Ctrl+Shift+F)")
        self.btn_search.clicked.connect(self.run_search)
        query_row.addWidget(self.btn_search)
        layout.addLayout(query_row)

        self.replace_row = QWidget()
        replace_layout = QHBoxLayout(self.replace_row)
        replace_layout.setContentsMargins(0, 0, 0, 0)
        replace_layout.setSpacing(6)
        replace_layout.addWidget(QLabel("Replace:"))
        self.le_replace = QLineEdit()
        self.le_replace.setPlaceholderText("Replacement text")
        replace_layout.addWidget(self.le_replace, 1)
        self.btn_replace_all = QPushButton("Replace All")
        self.btn_replace_all.setObjectName("SearchReplaceButton")
        self.btn_replace_all.clicked.connect(self.replace_all)
        replace_layout.addWidget(self.btn_replace_all)
        layout.addWidget(self.replace_row)
        self.replace_row.setVisible(self.replace_mode)

        self.lbl_status = QLabel("Ready")
        self.lbl_status.setObjectName("SearchStatusLabel")
        layout.addWidget(self.lbl_status)

        self.tbl_results = AutoTableWidget(0, 3, [0.26, 0.10, 0.64])
        self.tbl_results.setObjectName("SearchResultsTable")
        self.tbl_results.setHorizontalHeaderLabels(["File", "Line", "Preview"])
        self.tbl_results.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl_results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_results.doubleClicked.connect(self.open_selected_result)
        self.tbl_results.setAlternatingRowColors(True)
        layout.addWidget(self.tbl_results, 1)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        self.le_query.returnPressed.connect(self.run_search)
        shortcut_close = QShortcut(QKeySequence("Esc"), self)
        shortcut_close.activated.connect(self.reject)
        shortcut_open = QShortcut(QKeySequence("Return"), self.tbl_results)
        shortcut_open.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut_open.activated.connect(self.open_selected_result)

        self.le_query.setFocus()
        self.le_query.selectAll()
        if query:
            QTimer.singleShot(0, self.run_search)

    def run_search(self):
        query = self.le_query.text()
        if not query:
            self.results = []
            self.tbl_results.setRowCount(0)
            self.lbl_status.setText("Enter text to search.")
            return
        if not self.owner.project_dir:
            QMessageBox.warning(self, "Find in Files", "Open a project before searching in files.")
            return

        self.btn_search.setEnabled(False)
        self.lbl_status.setText("Searching...")
        QApplication.processEvents()
        try:
            self.results = self.owner.search_project_text(
                query,
                case_sensitive=self.chk_case.isChecked()
            )
        finally:
            self.btn_search.setEnabled(True)
        self.populate_results()

    def populate_results(self):
        self.tbl_results.setUpdatesEnabled(False)
        self.tbl_results.blockSignals(True)
        try:
            self.tbl_results.setRowCount(len(self.results))
            for row, result in enumerate(self.results):
                file_item = QTableWidgetItem(result.get("rel_path", result.get("path", "")))
                file_item.setData(Qt.ItemDataRole.UserRole, result)
                line_item = QTableWidgetItem(str(result.get("line", "")))
                preview_item = QTableWidgetItem(result.get("preview", ""))
                for item in (file_item, line_item, preview_item):
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.tbl_results.setItem(row, 0, file_item)
                self.tbl_results.setItem(row, 1, line_item)
                self.tbl_results.setItem(row, 2, preview_item)
            if self.results:
                self.tbl_results.selectRow(0)
        finally:
            self.tbl_results.blockSignals(False)
            self.tbl_results.setUpdatesEnabled(True)
            self.tbl_results.viewport().update()

        files = {item.get("path") for item in self.results}
        truncated = " (limited)" if len(self.results) >= self.owner.search_result_limit else ""
        self.lbl_status.setText(
            f"{len(self.results)} matches in {len(files)} files{truncated}."
        )

    def selected_result(self):
        row = self.tbl_results.currentRow()
        if row < 0:
            return None
        item = self.tbl_results.item(row, 0)
        if not item:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def open_selected_result(self):
        result = self.selected_result()
        if not result:
            return
        self.owner.open_search_result(result)

    def replace_all(self):
        query = self.le_query.text()
        if not query:
            self.lbl_status.setText("Enter text to replace.")
            return
        if not self.owner.project_dir:
            QMessageBox.warning(self, "Replace in Files", "Open a project before replacing in files.")
            return

        matches = self.owner.search_project_text(
            query,
            case_sensitive=self.chk_case.isChecked()
        )
        if not matches:
            self.results = []
            self.populate_results()
            return

        files = {item.get("path") for item in matches}
        reply = QMessageBox.question(
            self,
            "Replace in Files",
            f"Replace {len(matches)} matches in {len(files)} files?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        stats = self.owner.replace_project_text(
            query,
            self.le_replace.text(),
            case_sensitive=self.chk_case.isChecked()
        )
        dirty_note = ""
        if stats.get("dirty_open_files"):
            dirty_note = f" {stats['dirty_open_files']} open modified file(s) remain unsaved."
        self.lbl_status.setText(
            f"Replaced {stats.get('matches', 0)} matches in {stats.get('files', 0)} files.{dirty_note}"
        )
        self.run_search()


