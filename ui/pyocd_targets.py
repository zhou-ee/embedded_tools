from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QLineEdit, QTableWidgetItem,
    QVBoxLayout,
)

from ui.components import AutoTableWidget


_PYOCD_TARGET_CATALOG = None


def _join_text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(v) for v in value if v is not None and str(v).strip())
    return str(value).strip()


def load_pyocd_target_catalog():
    global _PYOCD_TARGET_CATALOG
    if _PYOCD_TARGET_CATALOG is not None:
        return _PYOCD_TARGET_CATALOG

    catalog = []
    try:
        from pyocd.tools.lists import ListGenerator
        from pyocd.board.board_ids import BOARD_ID_TO_INFO
    except Exception:
        _PYOCD_TARGET_CATALOG = []
        return _PYOCD_TARGET_CATALOG

    entries_by_name = {}
    try:
        data = ListGenerator.list_targets()
        for entry in data.get("targets", []):
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            families = _join_text(entry.get("part_families", ""))
            part_number = str(entry.get("part_number", name)).strip()
            vendor = str(entry.get("vendor", "")).strip()
            source = str(entry.get("source", "builtin")).strip() or "builtin"
            entries_by_name[name] = {
                "name": name,
                "part_number": part_number,
                "vendor": vendor,
                "families": families,
                "source": source,
                "board_names": [],
                "search_text": "",
            }
    except Exception:
        entries_by_name = {}

    try:
        for board_id, info in BOARD_ID_TO_INFO.items():
            board_name = str(getattr(info, "name", "") or "").strip()
            target_name = str(getattr(info, "target", "") or "").strip()
            if not target_name:
                continue
            board_label = board_name or board_id
            entry = entries_by_name.get(target_name)
            if entry is None:
                entry = {
                    "name": target_name,
                    "part_number": target_name,
                    "vendor": "board",
                    "families": "",
                    "source": f"board:{board_label}",
                    "board_names": [],
                    "search_text": "",
                }
                entries_by_name[target_name] = entry
            if board_label:
                alias = f"{board_label} ({board_id})" if board_name else board_id
                if alias not in entry["board_names"]:
                    entry["board_names"].append(alias)
            if entry["source"] == "builtin" and board_label:
                entry["source"] = f"board:{board_label}"
    except Exception:
        pass

    for entry in entries_by_name.values():
        search_bits = [
            entry.get("name", ""),
            entry.get("part_number", ""),
            entry.get("vendor", ""),
            entry.get("families", ""),
            entry.get("source", ""),
            " ".join(entry.get("board_names", [])),
        ]
        entry["search_text"] = " ".join(bit for bit in search_bits if bit).lower()
        entry["board_display"] = ", ".join(entry.get("board_names", []))

    catalog = [
        {
            "name": "",
            "part_number": "",
            "vendor": "",
            "families": "",
            "source": "auto",
            "board_names": [],
            "board_display": "Auto",
            "search_text": "auto",
        }
    ]
    catalog.extend(sorted(entries_by_name.values(), key=lambda item: item["name"].lower()))
    _PYOCD_TARGET_CATALOG = catalog
    return _PYOCD_TARGET_CATALOG


class PyOCDTargetDialog(QDialog):
    def __init__(self, current_target="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("PyOCD Target")
        self.resize(900, 560)
        self._resolved_target = ""
        self._entries = load_pyocd_target_catalog()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.le_search = QLineEdit()
        self.le_search.setPlaceholderText("Search")
        self.le_search.setText(current_target or "")
        layout.addWidget(self.le_search)

        self.table = AutoTableWidget(0, 4, [0.38, 0.32, 0.15, 0.15])
        self.table.setHorizontalHeaderLabels(["Target", "Board / Source", "Vendor", "Families"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(lambda *_: self.accept())
        layout.addWidget(self.table, 1)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        self._populate()
        self.le_search.textChanged.connect(self._filter_rows)
        self.le_search.returnPressed.connect(self.accept)
        self._filter_rows(self.le_search.text())

    def _populate(self):
        self.table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            target = entry.get("name", "")
            board_text = entry.get("board_display", "") or entry.get("source", "")
            vendor = entry.get("vendor", "")
            families = entry.get("families", "")
            if not families:
                families = entry.get("part_number", "")

            name_item = QTableWidgetItem(target if target else "Auto")
            name_item.setData(Qt.ItemDataRole.UserRole, target)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            if not target:
                name_item.setForeground(QColor("#61afef"))
            self.table.setItem(row, 0, name_item)

            source_item = QTableWidgetItem(board_text if board_text else "Auto")
            source_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 1, source_item)

            vendor_item = QTableWidgetItem(vendor)
            vendor_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 2, vendor_item)

            family_item = QTableWidgetItem(families)
            family_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 3, family_item)

        self.table.resizeRowsToContents()

    def _filter_rows(self, text):
        query = (text or "").strip().lower()
        first_visible = -1
        for row, entry in enumerate(self._entries):
            visible = (not query) or (query in entry.get("search_text", ""))
            self.table.setRowHidden(row, not visible)
            if visible and first_visible < 0:
                first_visible = row

        if first_visible >= 0:
            current_row = self.table.currentRow()
            if current_row < 0 or self.table.isRowHidden(current_row):
                self.table.selectRow(first_visible)
        else:
            self.table.clearSelection()

    def _resolve_text_target(self, text):
        query = (text or "").strip()
        if not query:
            return ""
        lowered = query.lower()
        for entry in self._entries:
            if not entry.get("name"):
                continue
            candidates = {
                entry.get("name", ""),
                entry.get("part_number", ""),
                entry.get("board_display", ""),
                entry.get("source", ""),
            }
            candidates.update(entry.get("board_names", []))
            for candidate in candidates:
                if candidate and lowered == str(candidate).strip().lower():
                    return entry["name"]
        return query

    def accept(self):
        row = self.table.currentRow()
        if row >= 0 and not self.table.isRowHidden(row):
            target = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self._resolved_target = str(target or "").strip()
        else:
            self._resolved_target = self._resolve_text_target(self.le_search.text())
        super().accept()

    def selected_target(self):
        return self._resolved_target


# ----------------- C/C++ 语法高亮类 -----------------
