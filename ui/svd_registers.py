import os
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontDatabase, QBrush, QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget, QTreeWidgetItem,
    QLabel, QPushButton, QLineEdit, QFrame, QAbstractItemView,
    QTableWidgetItem, QMenu
)

from ui.components import AutoTableWidget, ProportionalColumnController


def create_code_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    family = next((name for name in preferred_families if name in available_families), "monospace")
    font = QFont(family, point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPointSize(int(point_size))
    return font


class SvdRegisterPanel(QWidget):
    sig_load_requested = pyqtSignal()
    sig_reload_requested = pyqtSignal()
    sig_refresh_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SvdPanel")

        self._device = None
        self._source_path = ""
        self._register_items = {}
        self._selected_node = None
        self._current_values = {}
        self._is_filtering = False

        self._build_ui()
        self.set_empty_state()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(5)

        self.btn_load = self._make_toolbar_button("load_svd", "Load SVD")
        self.btn_load.clicked.connect(self.sig_load_requested.emit)
        top.addWidget(self.btn_load)

        self.btn_reload = self._make_toolbar_button("reload", "Reload SVD")
        self.btn_reload.clicked.connect(self.sig_reload_requested.emit)
        top.addWidget(self.btn_reload)

        self.btn_refresh = self._make_toolbar_button("refresh", "Refresh visible registers")
        self.btn_refresh.clicked.connect(self.sig_refresh_requested.emit)
        top.addWidget(self.btn_refresh)

        self.le_filter = QLineEdit()
        self.le_filter.setPlaceholderText("Filter peripherals / registers")
        self.le_filter.textChanged.connect(self._apply_filter)
        top.addWidget(self.le_filter, 1)

        root.addLayout(top)

        self.lbl_source = QLabel("No SVD loaded")
        self.lbl_source.setObjectName("SvdStatusLabel")
        root.addWidget(self.lbl_source)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("SvdSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        root.addWidget(self.splitter, 1)

        tree_host = QFrame()
        tree_layout = QVBoxLayout(tree_host)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.setSpacing(0)

        self.tree = QTreeWidget()
        self.tree.setObjectName("SvdTree")
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Name", "Address", "Value", "Reset"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setUniformRowHeights(True)
        self.tree.itemSelectionChanged.connect(self._sync_selection)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_tree_visibility_changed)
        self.tree.itemCollapsed.connect(self._on_tree_visibility_changed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self._tree_columns = ProportionalColumnController(
            self.tree,
            [0.40, 0.24, 0.18, 0.18],
            min_width=64,
        )
        self.tree.setFont(create_code_font(10))
        tree_layout.addWidget(self.tree)
        self.splitter.addWidget(tree_host)

        detail_host = QFrame()
        detail_layout = QVBoxLayout(detail_host)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(6)

        info = QFrame()
        info.setObjectName("SvdInspector")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(8, 8, 8, 8)
        info_layout.setSpacing(5)

        self.lbl_name = QLabel("Select a register")
        self.lbl_name.setObjectName("SvdInspectorTitle")
        self.lbl_name.setWordWrap(True)
        info_layout.addWidget(self.lbl_name)

        self.lbl_addr = QLabel("Address: -")
        self.lbl_value = QLabel("Value: -")
        self.lbl_reset = QLabel("Reset: -")
        self.lbl_access = QLabel("Access: -")
        for lbl in (self.lbl_addr, self.lbl_value, self.lbl_reset, self.lbl_access):
            lbl.setObjectName("SvdInspectorValue")
            lbl.setFont(create_code_font(10))
            info_layout.addWidget(lbl)

        detail_layout.addWidget(info)

        self.tbl_fields = AutoTableWidget(0, 4, [0.36, 0.16, 0.18, 0.30])
        self.tbl_fields.setObjectName("SvdFieldsTable")
        self.tbl_fields.setHorizontalHeaderLabels(["Field", "Bits", "Value", "Description"])
        self.tbl_fields.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_fields.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_fields.setAlternatingRowColors(True)
        self.tbl_fields.verticalHeader().setVisible(False)
        detail_layout.addWidget(self.tbl_fields, 1)

        self.lbl_hint = QLabel("Load an SVD file to populate the register tree.")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setObjectName("SvdHintLabel")
        detail_layout.addWidget(self.lbl_hint)

        self.splitter.addWidget(detail_host)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([520, 520])

    def _make_toolbar_button(self, icon_kind, tooltip):
        btn = QPushButton("")
        btn.setObjectName("IconToolButton")
        btn.setToolTip(tooltip)
        btn.setFixedSize(30, 30)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setProperty("iconKind", icon_kind)
        btn.setProperty("iconLogicalSize", 18)
        return btn

    def set_empty_state(self, message="Load an SVD file to populate the register tree."):
        self._device = None
        self._source_path = ""
        self._register_items.clear()
        self._current_values.clear()
        self.tree.setRowCount(0) if hasattr(self.tree, "setRowCount") else None
        self.tree.clear()
        self.tbl_fields.setRowCount(0)
        self.lbl_source.setText("No SVD loaded")
        self.lbl_hint.setText(message)
        self.lbl_name.setText("Select a register")
        self.lbl_addr.setText("Address: -")
        self.lbl_value.setText("Value: -")
        self.lbl_reset.setText("Reset: -")
        self.lbl_access.setText("Access: -")
        self.btn_refresh.setEnabled(False)

    def set_device(self, device, source_path=""):
        self._device = device
        self._source_path = str(source_path or "")
        self._register_items.clear()
        self._current_values.clear()
        self.tree.clear()
        self.tbl_fields.setRowCount(0)

        if not device:
            self.set_empty_state()
            return

        title = device.name or "SVD"
        suffix = f"  ({os.path.basename(self._source_path)})" if self._source_path else ""
        self.lbl_source.setText(f"{title}{suffix}")
        self.lbl_hint.setText("Refresh on halt or breakpoint stop.")
        self.btn_refresh.setEnabled(True)

        for peripheral in getattr(device, "peripherals", []):
            p_item = self._make_node_item(peripheral, is_peripheral=True)
            self.tree.addTopLevelItem(p_item)
            self._populate_children(p_item, peripheral.children)

        self.tree.collapseAll()
        self._apply_filter(self.le_filter.text())
        if self.tree.topLevelItemCount() > 0:
            first_item = self.tree.topLevelItem(0)
            first_item.setExpanded(True)
            self.tree.setCurrentItem(first_item)
        else:
            self._sync_selection()

    def set_running_state(self, running=True):
        if running:
            self.lbl_hint.setText("Target is running. Values are hidden until halt or breakpoint stop.")
            self.clear_values()
        else:
            self.lbl_hint.setText("Target is halted.")

    def clear_values(self):
        self._current_values.clear()
        for items in self._register_items.values():
            for item in items:
                item.setText(2, "-")
        self._sync_selection()

    def build_refresh_plan(self, gap_threshold=0):
        if not self._device:
            return []

        registers = self._collect_visible_registers()
        if not registers and self._selected_node and getattr(self._selected_node, "is_register", False):
            registers = [self._selected_node]

        registers = [reg for reg in registers if getattr(reg, "absolute_address", 0) > 0]
        registers.sort(key=lambda reg: reg.absolute_address)
        if not registers:
            return []

        plan = []
        group = {
            "start": registers[0].absolute_address,
            "end": registers[0].absolute_address + max(1, int(registers[0].size or 4)),
            "registers": [registers[0]],
        }
        for reg in registers[1:]:
            reg_size = max(1, int(reg.size or 4))
            if reg.absolute_address - group["end"] <= gap_threshold:
                group["end"] = max(group["end"], reg.absolute_address + reg_size)
                group["registers"].append(reg)
            else:
                plan.append(group)
                group = {
                    "start": reg.absolute_address,
                    "end": reg.absolute_address + reg_size,
                    "registers": [reg],
                }
        plan.append(group)
        return plan

    def _collect_visible_registers(self):
        registers = []
        for i in range(self.tree.topLevelItemCount()):
            registers.extend(self._collect_visible_registers_from_item(self.tree.topLevelItem(i)))
        return registers

    def _collect_visible_registers_from_item(self, item):
        if item is None or item.isHidden():
            return []

        node = item.data(0, Qt.ItemDataRole.UserRole)
        registers = []
        if getattr(node, "is_register", False):
            registers.append(node)

        if item.isExpanded():
            for i in range(item.childCount()):
                registers.extend(self._collect_visible_registers_from_item(item.child(i)))
        return registers

    def apply_refresh_result(self, values, halted=True, message=""):
        if not self._device:
            return

        if not halted:
            self.set_running_state(True)
            if message:
                self.lbl_hint.setText(message)
            return

        self._current_values = dict(values or {})
        for addr, items in self._register_items.items():
            raw = self._current_values.get(int(addr))
            for item in items:
                node = item.data(0, Qt.ItemDataRole.UserRole)
                item.setText(2, self._format_register_value(raw, node))
        self.set_running_state(False)
        self._sync_selection()

    def expand_all(self):
        self.tree.expandAll()

    def collapse_all(self):
        self.tree.collapseAll()

    def _make_node_item(self, node, is_peripheral=False):
        name = getattr(node, "name", "") or "-"
        address = getattr(node, "absolute_address", 0)
        desc = getattr(node, "description", "") or ""
        reset_value = getattr(node, "reset_value", None)
        item = QTreeWidgetItem([
            name,
            f"0x{address:08X}" if address else "",
            "-" if not getattr(node, "is_register", False) else "-",
            self._format_reset_value(reset_value, getattr(node, "size", 4)),
        ])
        if desc:
            item.setToolTip(0, desc)
            item.setToolTip(3, desc)
        item.setData(0, Qt.ItemDataRole.UserRole, node)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, "peripheral" if is_peripheral else getattr(node, "kind", ""))
        item.setData(0, Qt.ItemDataRole.UserRole + 2, int(address or 0))
        item.setData(0, Qt.ItemDataRole.UserRole + 3, int(getattr(node, "size", 4) or 4))
        if getattr(node, "is_register", False):
            self._register_items.setdefault(int(address), []).append(item)
        for col in range(4):
            item.setTextAlignment(col, Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignLeft if col == 0 else Qt.AlignmentFlag.AlignRight))
        return item

    def _populate_children(self, parent_item, children):
        for child in children or []:
            child_item = self._make_node_item(child, is_peripheral=False)
            parent_item.addChild(child_item)
            if getattr(child, "children", None):
                self._populate_children(child_item, child.children)

    def _collect_registers(self, node):
        regs = []
        if getattr(node, "is_register", False):
            regs.append(node)
        for child in getattr(node, "children", []) or []:
            regs.extend(self._collect_registers(child))
        return regs

    def _format_reset_value(self, value, size):
        if value is None:
            return ""
        size = max(1, int(size or 4))
        width = max(2, size * 2)
        return f"0x{int(value) & ((1 << (size * 8)) - 1):0{width}X}"

    def _format_register_value(self, raw, node):
        if raw is None:
            return "-"
        if isinstance(raw, bytes):
            size = max(1, int(getattr(node, "size", len(raw)) or len(raw) or 4))
            chunk = raw[:size].ljust(size, b"\x00")
            value = int.from_bytes(chunk, "little", signed=False)
            width = max(2, size * 2)
            return f"0x{value:0{width}X}"
        if isinstance(raw, int):
            size = max(1, int(getattr(node, "size", 4) or 4))
            width = max(2, size * 2)
            return f"0x{raw & ((1 << (size * 8)) - 1):0{width}X}"
        return str(raw)

    def _selected_item(self):
        items = self.tree.selectedItems()
        return items[0] if items else None

    def _sync_selection(self):
        item = self._selected_item()
        node = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        self._selected_node = node
        self.tbl_fields.setRowCount(0)

        if not node:
            self.lbl_name.setText("Select a register")
            self.lbl_addr.setText("Address: -")
            self.lbl_value.setText("Value: -")
            self.lbl_reset.setText("Reset: -")
            self.lbl_access.setText("Access: -")
            return

        address = int(item.data(0, Qt.ItemDataRole.UserRole + 2) or 0)
        size = int(item.data(0, Qt.ItemDataRole.UserRole + 3) or 4)
        raw = self._current_values.get(address)
        value_text = self._format_register_value(raw, node) if getattr(node, "is_register", False) else "-"
        self.lbl_name.setText(getattr(node, "path", getattr(node, "name", "Select a register")))
        self.lbl_addr.setText(f"Address: 0x{address:08X}" if address else "Address: -")
        self.lbl_value.setText(f"Value: {value_text}")
        self.lbl_reset.setText(f"Reset: {self._format_reset_value(getattr(node, 'reset_value', None), size) or '-'}")
        self.lbl_access.setText(f"Access: {getattr(node, 'access', '') or '-'}")

        if not getattr(node, "is_register", False):
            return

        reg_value = None
        if isinstance(raw, bytes):
            chunk = raw[:size].ljust(size, b"\x00")
            reg_value = int.from_bytes(chunk, "little", signed=False)
        elif isinstance(raw, int):
            reg_value = int(raw)

        fields = list(getattr(node, "fields", []) or [])
        self.tbl_fields.setRowCount(len(fields))
        for row, field in enumerate(fields):
            field_name = field.name or "-"
            bits = getattr(field, "bits_text", "")
            field_desc = getattr(field, "description", "") or ""
            value_text = "-"
            if reg_value is not None:
                mask = (1 << int(field.bit_width or 1)) - 1
                field_val = (reg_value >> int(field.bit_offset or 0)) & mask
                enum_map = getattr(field, "enumerated_values", {}) or {}
                if field_val in enum_map:
                    value_text = f"{enum_map[field_val]} ({field_val})"
                else:
                    width = max(1, (int(field.bit_width or 1) + 3) // 4)
                    value_text = f"0x{field_val:0{width}X}"
            self.tbl_fields.setItem(row, 0, QTableWidgetItem(field_name))
            self.tbl_fields.setItem(row, 1, QTableWidgetItem(bits))
            self.tbl_fields.setItem(row, 2, QTableWidgetItem(value_text))
            self.tbl_fields.setItem(row, 3, QTableWidgetItem(field_desc))

    def _apply_filter(self, text):
        query = (text or "").strip().lower()
        self._is_filtering = True
        try:
            for i in range(self.tree.topLevelItemCount()):
                self._filter_item(self.tree.topLevelItem(i), query)
        finally:
            self._is_filtering = False

    def _filter_item(self, item, query):
        matched = not query
        if query and item is not None:
            haystack = " ".join(item.text(col) for col in range(self.tree.columnCount())).lower()
            matched = query in haystack

        child_match = False
        for i in range(item.childCount()):
            child = item.child(i)
            if self._filter_item(child, query):
                child_match = True

        visible = matched or child_match
        item.setHidden(not visible)
        if child_match:
            item.setExpanded(True)
        return visible

    def _on_item_double_clicked(self, item, column):
        if not item:
            return
        node = item.data(0, Qt.ItemDataRole.UserRole)
        if not node:
            return
        if getattr(node, "is_register", False):
            return
        item.setExpanded(not item.isExpanded())

    def _on_tree_visibility_changed(self, *_):
        if not self._is_filtering:
            self.sig_refresh_requested.emit()

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item:
            menu.addAction("Expand", lambda: item.setExpanded(True))
            menu.addAction("Collapse", lambda: item.setExpanded(False))
            menu.addSeparator()
            menu.addAction("Copy Address", lambda: self._copy_item_text(item, 1))
            menu.addAction("Copy Value", lambda: self._copy_item_text(item, 2))
        else:
            menu.addAction("Expand All", self.expand_all)
            menu.addAction("Collapse All", self.collapse_all)
        if not menu.isEmpty():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_item_text(self, item, column):
        text = item.text(column) if item else ""
        if text:
            from PyQt6.QtWidgets import QApplication
            QApplication.clipboard().setText(text)
