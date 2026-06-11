import re
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QMenu, \
    QInputDialog, QApplication, \
    QMessageBox, QTreeWidgetItemIterator
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QBrush
from core.types import SymbolInfo, SymbolMember
from core.decoder import DataDecoder
from core.watch_expressions import validate_watch_expression
from ui.components import ProportionalColumnController


class WatchTreeWidget(QTreeWidget):
    sig_targets_changed = pyqtSignal()
    sig_memory_write_req = pyqtSignal(int, bytes)
    AUTO_REFRESH_ROLE = Qt.ItemDataRole.UserRole + 10
    sig_expression_add_requested = pyqtSignal(str)
    sig_add_to_scope = pyqtSignal(object)  # 传递 (abs_addr, node_info) 元组

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["Name", "Type", "Value", "Hex"])
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._ctx_menu)  # type: ignore
        self.watch_symbols = []
        self.global_types = {}
        self._updating_auto_refresh = False
        self.itemExpanded.connect(
            lambda item: self.sig_targets_changed.emit())  # type: ignore
        self.itemCollapsed.connect(
            lambda item: self.sig_targets_changed.emit())  # type: ignore
        self.itemDoubleClicked.connect(
            self._on_item_double_clicked)  # type: ignore
        self.itemChanged.connect(self._on_item_changed)  # type: ignore

        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._column_controller = ProportionalColumnController(
            self,
            [0.35, 0.30, 0.20, 0.15],
            min_width=52,
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._column_controller.resize_to_viewport()
        self._column_controller.schedule_resize_to_viewport()

    def showEvent(self, event):
        super().showEvent(event)
        self._column_controller.resize_to_viewport()
        self._column_controller.schedule_resize_to_viewport()

    def _is_expression_symbol(self, sym):
        return str(getattr(sym, "watch_kind", "") or "") == "expression"

    def _expression_key(self, sym):
        expr = str(getattr(sym, "expression", "") or getattr(sym, "name", "") or "").strip()
        return f"expr:{expr}"

    def _format_addr(self, addr):
        try:
            return f"0x{int(addr):08X}"
        except (TypeError, ValueError):
            return ""

    def _symbol_tooltip(self, sym):
        if not sym:
            return ""
        lines = []
        name = str(getattr(sym, "name", "") or "")
        type_name = str(getattr(sym, "type_name", "") or "")
        addr = self._format_addr(getattr(sym, "addr", 0))
        size = int(getattr(sym, "size", 0) or 0)
        source = str(getattr(sym, "watch_address_source", "") or "")
        source_file = str(getattr(sym, "source_file", "") or "")
        source_line = int(getattr(sym, "source_line", 0) or 0)

        if name:
            lines.append(name)
        if type_name:
            lines.append(f"Type: {type_name}")
        if addr:
            size_text = f", size {size} bytes" if size > 0 else ""
            lines.append(f"Address: {addr}{size_text}")
        if source:
            lines.append(f"Inferred from: {source}")
        if source_file:
            location = f"{source_file}:{source_line}" if source_line > 0 else source_file
            lines.append(f"Source: {location}")
        return "\n".join(lines)

    def _get_color(self, role):
        app = QApplication.instance()
        is_dark = True
        if isinstance(app, QApplication):
            prop = app.property("is_dark_mode")
            is_dark = prop if prop is not None else True

        if role == "pointer":
            return QBrush(QColor("#569cd6" if is_dark else "#0000ff"))
        elif role == "stl_tag":
            return QBrush(QColor("#c586c0" if is_dark else "#d81b60"))
        elif role == "stl_val":
            return QBrush(QColor("#b5cea8" if is_dark else "#2e7d32"))
        elif role == "gray_tag":
            return QBrush(QColor("#808080" if is_dark else "#888888"))
        elif role == "default_text":
            return QBrush(QColor("#d4d4d4" if is_dark else "#333333"))
        return None

    def _on_item_double_clicked(self, item, col):
        if col != 2: return
        node_info = item.data(0, Qt.ItemDataRole.UserRole)
        if not node_info: return

        if getattr(node_info, 'members',
                   []) or item.childCount() > 0 or item.text(2).startswith("{"):
            return

        abs_addr = item.data(0, Qt.ItemDataRole.UserRole + 3)
        if abs_addr is None: return

        old_val = item.text(2).split(' (')[0].strip()
        new_val, ok = QInputDialog.getText(self, "Write Memory",
                                           f"Edit Value (Base 10 or 0x Hex):\n{item.text(0)}",
                                           text=old_val)

        if ok and new_val:
            encoded_bytes = DataDecoder.encode_val(new_val, node_info)
            if encoded_bytes is not None:
                self.sig_memory_write_req.emit(abs_addr, encoded_bytes)
            else:
                QMessageBox.warning(self, "Invalid Input",
                                    f"Could not encode '{new_val}' for type '{node_info.type_name}'.")

    def _clean_type_name(self, t_name):
        if not t_name: return ""
        t = re.sub(r'^(class|struct|union|enum)\s+', '', t_name).strip()
        t = t.replace('const ', '').replace(' volatile', '').strip()
        while t.endswith('*') or t.endswith('&'):
            t = t[:-1].strip()
        return t

    def _get_core_name(self, name):
        if not name: return ""
        n = self._clean_type_name(name)
        n = n.split('<')[0]
        n = n.split('::')[-1]
        return re.sub(r'^_+|_+$|_t$|_s$', '', n.lower())

    def _is_stl_type(self, type_name):
        if not type_name: return False
        t = type_name.lower()
        return "vector<" in t or "map<" in t or "list<" in t or "basic_string<" in t or t == "string"

    def _top_level_item(self, item):
        while item and item.parent():
            item = item.parent()
        return item

    def _is_auto_refresh_enabled(self, item):
        root = self._top_level_item(item)
        if not root:
            return False
        return bool(root.data(0, self.AUTO_REFRESH_ROLE))

    def _set_auto_refresh(self, item, enabled, emit=True):
        root = self._top_level_item(item)
        if not root:
            return

        enabled = bool(enabled)
        sym = root.data(0, Qt.ItemDataRole.UserRole)
        is_expression = self._is_expression_symbol(sym)
        if is_expression:
            enabled = False
        if sym:
            setattr(sym, "auto_refresh", enabled)

        self._updating_auto_refresh = True
        try:
            root.setData(0, self.AUTO_REFRESH_ROLE, enabled)
            if is_expression:
                root.setToolTip(0, "GDB expression. Addressable scalar expressions refresh live after validation.")
                root.setData(0, Qt.ItemDataRole.CheckStateRole, None)
            else:
                base_tip = self._symbol_tooltip(sym)
                refresh_tip = (
                    "Auto refreshes at 5 Hz while the target is running."
                    if enabled else
                    "Refreshes when the target is halted by a breakpoint or Halt."
                )
                tooltip = "\n".join(part for part in (base_tip, refresh_tip) if part)
                root.setToolTip(
                    0,
                    tooltip,
                )
                for col in range(1, self.columnCount()):
                    root.setToolTip(col, base_tip)
                root.setCheckState(
                    0,
                    Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
                )
        finally:
            self._updating_auto_refresh = False

        if emit:
            self.sig_targets_changed.emit()  # type: ignore

    def _on_item_changed(self, item, column):
        if self._updating_auto_refresh or column != 0 or item.parent():
            return
        if self._is_expression_symbol(item.data(0, Qt.ItemDataRole.UserRole)):
            self._set_auto_refresh(item, False, emit=True)
            return
        self._set_auto_refresh(
            item,
            item.checkState(0) == Qt.CheckState.Checked,
            emit=True
        )

    def load_global_types(self, raw_structs):
        self.global_types = {}
        for k, v in raw_structs.items():
            self.global_types[k] = v
            core_k = self._get_core_name(k)
            if core_k: self.global_types[core_k] = v

    def get_watch_symbols(self):
        targets = []
        for sym in self.watch_symbols:
            if not hasattr(sym, "auto_refresh"):
                setattr(sym, "auto_refresh", False)
            targets.append(sym)

        iterator = QTreeWidgetItemIterator(self)
        while iterator.value():
            item = iterator.value()
            node_info = item.data(0, Qt.ItemDataRole.UserRole)
            if getattr(node_info, 'is_pointer', False) and item.isExpanded():
                ptr_addr = item.data(0, Qt.ItemDataRole.UserRole + 1)
                arr_size = item.data(0, Qt.ItemDataRole.UserRole + 2) or 1
                pointed_size = getattr(node_info, 'pointed_size', 0)
                if pointed_size <= 0: pointed_size = DataDecoder.guess_size(
                    node_info.type_name)

                if ptr_addr and ptr_addr != 0:
                    targets.append(SymbolInfo(
                        f"ptr_{ptr_addr}",
                        ptr_addr,
                        pointed_size * arr_size,
                        auto_refresh=self._is_auto_refresh_enabled(item)
                    ))
            iterator += 1
        return targets

    def add_symbol(self, sym: SymbolInfo):
        for s in self.watch_symbols:
            if self._is_expression_symbol(s) and self._is_expression_symbol(sym):
                if self._expression_key(s) == self._expression_key(sym):
                    return False
            elif s.addr == sym.addr:
                return False
        if not hasattr(sym, "auto_refresh"):
            setattr(sym, "auto_refresh", False)
        self.watch_symbols.append(sym)
        root_item = QTreeWidgetItem([sym.name, sym.type_name, "-", "-"])
        if not self._is_expression_symbol(sym):
            root_item.setFlags(root_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        root_item.setData(0, Qt.ItemDataRole.UserRole, sym)
        self._set_auto_refresh(
            root_item,
            bool(getattr(sym, "auto_refresh", False)),
            emit=False
        )
        self.addTopLevelItem(root_item)
        self._build_tree(root_item, sym.members)
        self.sig_targets_changed.emit()  # type: ignore
        return True

    def add_expression(self, expression):
        expr = str(expression or "").strip()
        if not expr:
            return False
        valid, _ = validate_watch_expression(expr)
        if not valid:
            return False
        sym = SymbolInfo(
            name=expr,
            addr=0,
            size=0,
            type_name="gdb expr",
            watch_kind="expression",
            expression=expr,
            auto_refresh=True,
        )
        return self.add_symbol(sym)

    def _build_tree(self, parent_item, members):
        # 如果父节点是 STL 容器，我们不需要也不应该在树结构中构建其原始 DWARF 内部结构成员
        parent_info = parent_item.data(0, Qt.ItemDataRole.UserRole)
        if parent_info:
            p_type = getattr(parent_info, 'type_name', '')
            if self._is_stl_type(p_type):
                return

        for m in members:
            child_item = QTreeWidgetItem([m.name, m.type_name, "-", "-"])
            child_item.setData(0, Qt.ItemDataRole.UserRole, m)
            parent_item.addChild(child_item)
            if m.members: self._build_tree(child_item, m.members)

    def update_data(self, data_map, stl_map=None):
        if stl_map is None: stl_map = {}
        for i in range(self.topLevelItemCount()):
            root_item = self.topLevelItem(i)
            sym = root_item.data(0, Qt.ItemDataRole.UserRole)
            if self._is_expression_symbol(sym):
                self._update_expression_node(root_item, data_map.get(self._expression_key(sym)))
                continue
            raw_data = data_map.get(sym.addr)
            if raw_data is not None:
                self._update_node(root_item, raw_data, 0, sym.addr, data_map,
                                  stl_map)

    def _update_expression_node(self, item, payload):
        if payload is None:
            return
        if not isinstance(payload, dict):
            item.setText(2, str(payload))
            item.setText(3, "")
            item.setData(2, Qt.ItemDataRole.ForegroundRole, None)
            return

        value = str(payload.get("value", "") or "")
        hex_value = str(payload.get("hex", "") or "")
        type_name = str(payload.get("type_name", "") or "")
        error = str(payload.get("error", "") or "")
        if error:
            if value and value != "-":
                item.setText(2, value)
            else:
                item.setText(2, error)
            item.setText(3, hex_value)
            item.setForeground(2, self._get_color("gray_tag"))
            if type_name:
                item.setText(1, type_name)
        else:
            item.setText(2, value if value else "-")
            item.setText(3, hex_value)
            if type_name:
                item.setText(1, type_name)
            item.setData(2, Qt.ItemDataRole.ForegroundRole, None)

    def update_status(self, text):
        for i in range(self.topLevelItemCount()):
            self.topLevelItem(i).setText(2, text)

    def _update_node(self, item, full_data, block_offset, abs_addr, data_map,
                     stl_map):
        node_info = item.data(0, Qt.ItemDataRole.UserRole)
        if not node_info: return

        item.setData(0, Qt.ItemDataRole.UserRole + 3, abs_addr)

        my_size = node_info.size if node_info.size > 0 else 4
        type_name = getattr(node_info, 'type_name', '')

        # 特殊 STL 容器拦截
        is_stl = self._is_stl_type(type_name)

        stl_data = stl_map.get((abs_addr, type_name))
        if stl_data:
            self._render_stl(item, stl_data, node_info, data_map, stl_map,
                             abs_addr)
            return

        # 如果属于 STL 容器但在数据集中没有对应的展开信息 (多见于 CPU 正在运行未 Halted 状态)
        if is_stl:
            item.setText(2, "{ STL Container (Running) }")
            item.setText(3, "")
            item.setForeground(2, self._get_color("gray_tag"))
            item.takeChildren()  # 移去所有过时残留子节点，防止被渲染成 DWARF 结构
            return

        if block_offset + my_size > len(full_data): return
        chunk = full_data[block_offset: block_offset + my_size]
        is_ptr = getattr(node_info, 'is_pointer', False)

        if is_ptr:
            if len(chunk) == 4:
                ptr_addr = int.from_bytes(chunk, 'little')
                item.setText(2, f"0x{ptr_addr:08X}")
                item.setText(3, " ".join([f"{b:02X}" for b in chunk[::-1]]))
                item.setForeground(2, self._get_color("pointer"))

                old_addr = item.data(0, Qt.ItemDataRole.UserRole + 1)
                item.setData(0, Qt.ItemDataRole.UserRole + 1, ptr_addr)
                if old_addr != ptr_addr and item.isExpanded():
                    self.sig_targets_changed.emit()  # type: ignore

                if node_info.members and item.isExpanded():
                    pointed_data = data_map.get(ptr_addr)
                    if pointed_data:
                        for i in range(item.childCount()):
                            child_item = item.child(i)
                            c_info = child_item.data(0,
                                                     Qt.ItemDataRole.UserRole)
                            if c_info:
                                c_off = getattr(c_info, 'offset', 0)
                                self._update_node(child_item, pointed_data,
                                                  c_off, ptr_addr + c_off,
                                                  data_map, stl_map)
                    else:
                        self._clear_node_children(item, "? (Loading...)")
            else:
                item.setText(2, "?")

        elif not getattr(node_info, 'members', []):
            if len(chunk) == my_size and my_size > 0:
                val_str, hex_str = DataDecoder.decode_val(chunk, node_info)
                item.setText(2, val_str)
                item.setText(3, hex_str)
                item.setData(2, Qt.ItemDataRole.ForegroundRole, None)
            else:
                item.setText(2, "?")

        else:
            item.setText(2, "{...}")
            item.setText(3, "")
            item.setForeground(2, self._get_color("gray_tag"))

            actual_members = getattr(node_info, 'members', [])
            needs_restore = False

            if item.childCount() != len(actual_members):
                needs_restore = True
            elif item.childCount() > 0:
                c_info = item.child(0).data(0, Qt.ItemDataRole.UserRole)
                if c_info is None or (len(actual_members) > 0 and c_info.name !=
                                      actual_members[0].name):
                    needs_restore = True

            if needs_restore:
                item.takeChildren()
                self._build_tree(item, actual_members)

            for i in range(item.childCount()):
                child_item = item.child(i)
                c_info = child_item.data(0, Qt.ItemDataRole.UserRole)
                if c_info:
                    c_off = getattr(c_info, 'offset', 0)
                    self._update_node(child_item, full_data,
                                      block_offset + c_off, abs_addr + c_off,
                                      data_map, stl_map)

    def _get_layout(self, node_info, type_name):
        if type_name in self.global_types:
            info = self.global_types[type_name]
            return info['members'], info['size'], info['enum_map']
        t_core = self._get_core_name(type_name)
        if t_core in self.global_types:
            info = self.global_types[t_core]
            return info['members'], info['size'], info['enum_map']
        return [], 0, {}

    def _render_stl(self, item, stl_data, node_info, data_map, stl_map,
                    abs_addr):
        if stl_data['type'] == 'string':
            s_val = stl_data['data']
            item.setText(2, f'"{s_val}"')
            item.setForeground(2, self._get_color("stl_val"))
            item.setText(3, "")
            item.takeChildren()
            return

        elif stl_data['type'] == 'vector':
            raw = stl_data['data']
            start_ptr = stl_data.get('start_ptr', 0)
            if not raw:
                item.setText(2, "{ Empty Vector }")
                item.setForeground(2, self._get_color("stl_tag"))
                item.setText(3, "")
                item.takeChildren()
                return

            item.setText(2, "{ Vector (Halted) }")
            item.setForeground(2, self._get_color("stl_tag"))
            item.setText(3, "")
            if not item.isExpanded(): return

            inner_type = "unknown"
            m = re.search(r'vector<\s*([^,>]+)', node_info.type_name)
            if m: inner_type = m.group(1).strip()

            inner_members, inner_target_size, inner_enum = self._get_layout(
                node_info, inner_type)
            is_ptr = inner_type.endswith('*')

            if is_ptr:
                inner_size = 4
                pointed_size = inner_target_size if inner_target_size > 0 else DataDecoder.guess_size(
                    inner_type.strip('*'))
            else:
                inner_size = inner_target_size if inner_target_size > 0 else DataDecoder.guess_size(
                    inner_type)
                pointed_size = inner_size

            count = len(raw) // inner_size if inner_size > 0 else 0

            needs_rebuild = item.childCount() != count or (
                        count > 0 and not item.child(0).text(0).startswith("["))
            if needs_rebuild:
                item.takeChildren()
                for i in range(count):
                    elem_member = SymbolMember(
                        name=f"[{i}]", type_name=inner_type, size=inner_size,
                        offset=i * inner_size, members=inner_members,
                        is_pointer=is_ptr, pointed_size=pointed_size,
                        enum_map=inner_enum
                    )
                    c = QTreeWidgetItem([f"[{i}]", inner_type, "-", "-"])
                    c.setData(0, Qt.ItemDataRole.UserRole, elem_member)
                    item.addChild(c)
                    if elem_member.members: self._build_tree(c,
                                                             elem_member.members)

            for i in range(item.childCount()):
                child = item.child(i)
                c_info = child.data(0, Qt.ItemDataRole.UserRole)
                if c_info:
                    c_off = c_info.offset
                    self._update_node(child, raw, c_off, start_ptr + c_off,
                                      data_map, stl_map)

        elif stl_data['type'] == 'list':
            nodes = stl_data['nodes']
            if not nodes:
                item.setText(2, "{ Empty List }")
                item.setForeground(2, self._get_color("stl_tag"))
                item.setText(3, "")
                item.takeChildren()
                return

            item.setText(2, "{ List (Halted) }")
            item.setForeground(2, self._get_color("stl_tag"))
            item.setText(3, "")
            if not item.isExpanded(): return

            inner_type = "unknown"
            m = re.search(r'list<\s*([^,>]+)', node_info.type_name)
            if m: inner_type = m.group(1).strip()

            inner_members, inner_target_size, inner_enum = self._get_layout(
                node_info, inner_type)
            is_ptr = inner_type.endswith('*')

            if is_ptr:
                inner_size = 4
                pointed_size = inner_target_size if inner_target_size > 0 else DataDecoder.guess_size(
                    inner_type.strip('*'))
            else:
                inner_size = inner_target_size if inner_target_size > 0 else DataDecoder.guess_size(
                    inner_type)
                pointed_size = inner_size

            count = len(nodes)
            needs_rebuild = item.childCount() != count or (
                        count > 0 and not item.child(0).text(0).startswith("["))
            if needs_rebuild:
                item.takeChildren()
                for i in range(count):
                    elem_member = SymbolMember(
                        name=f"[{i}]", type_name=inner_type, size=inner_size,
                        offset=0, members=inner_members, is_pointer=is_ptr,
                        pointed_size=pointed_size, enum_map=inner_enum
                    )
                    c = QTreeWidgetItem([f"[{i}]", inner_type, "-", "-"])
                    c.setData(0, Qt.ItemDataRole.UserRole, elem_member)
                    item.addChild(c)
                    if elem_member.members: self._build_tree(c,
                                                             elem_member.members)

            for i, node_payload in enumerate(nodes):
                if i >= item.childCount(): break
                child = item.child(i)
                payload_data = node_payload['payload']
                payload_addr = node_payload['ptr']

                c_info = child.data(0, Qt.ItemDataRole.UserRole)
                if c_info:
                    self._update_node(child, payload_data, 0, payload_addr,
                                      data_map, stl_map)

        elif stl_data['type'] == 'map':
            nodes = stl_data['nodes']
            if not nodes:
                item.setText(2, "{ Empty Map }")
                item.setForeground(2, self._get_color("stl_tag"))
                item.setText(3, "")
                item.takeChildren()
                return

            item.setText(2, "{ Map (Halted) }")
            item.setForeground(2, self._get_color("stl_tag"))
            item.setText(3, "")
            if not item.isExpanded(): return

            k_type, v_type = "int", "int"
            m = re.search(r'map<\s*([^,]+)\s*,\s*([^,>]+)', node_info.type_name)
            if m: k_type, v_type = m.group(1).strip(), m.group(2).strip()

            k_members, k_target_size, k_enum = self._get_layout(node_info,
                                                                k_type)
            v_members, v_target_size, v_enum = self._get_layout(node_info,
                                                                v_type)

            k_is_ptr = k_type.endswith('*')
            v_is_ptr = v_type.endswith('*')

            k_size = 4 if k_is_ptr else (
                k_target_size if k_target_size > 0 else DataDecoder.guess_size(
                    k_type))
            v_size = 4 if v_is_ptr else (
                v_target_size if v_target_size > 0 else DataDecoder.guess_size(
                    v_type))
            v_offset = (k_size + 3) & ~3

            k_p_size = k_target_size if k_target_size > 0 else DataDecoder.guess_size(
                k_type.strip('*'))
            v_p_size = v_target_size if v_target_size > 0 else DataDecoder.guess_size(
                v_type.strip('*'))

            count = len(nodes)
            needs_rebuild = item.childCount() != count or (
                        count > 0 and not item.child(0).text(0).startswith("["))
            if needs_rebuild:
                item.takeChildren()
                for i in range(count):
                    pair_member = SymbolMember(
                        name=f"[{i}]", type_name=f"pair<{k_type}, {v_type}>",
                        size=v_offset + v_size, offset=0,
                        members=[
                            SymbolMember("key", k_type, k_size, 0, k_members,
                                         is_pointer=k_is_ptr,
                                         pointed_size=k_p_size,
                                         enum_map=k_enum),
                            SymbolMember("value", v_type, v_size, v_offset,
                                         v_members, is_pointer=v_is_ptr,
                                         pointed_size=v_p_size, enum_map=v_enum)
                        ]
                    )
                    c = QTreeWidgetItem(
                        [f"[{i}]", f"pair<{k_type}, {v_type}>", "-", "-"])
                    c.setData(0, Qt.ItemDataRole.UserRole, pair_member)
                    item.addChild(c)
                    self._build_tree(c, pair_member.members)

            for i, node_payload in enumerate(nodes):
                if i >= item.childCount(): break
                payload_data = node_payload['payload']
                payload_addr = node_payload['ptr']

                if len(payload_data) >= v_offset + v_size:
                    k_chunk = payload_data[0:k_size]
                    v_chunk = payload_data[v_offset: v_offset + v_size]

                    class FakeNode:
                        pass

                    k_node, v_node = FakeNode(), FakeNode()
                    k_node.type_name, k_node.enum_map = k_type, {}
                    v_node.type_name, v_node.enum_map = v_type, {}

                    k_val, k_hex = DataDecoder.decode_val(k_chunk, k_node)
                    v_val, v_hex = DataDecoder.decode_val(v_chunk, v_node)

                    child = item.child(i)
                    if child:
                        child.setText(0, f"[{i}]")
                        child.setText(2, f"< {k_val}, {v_val} >")
                        child.setText(3, f"< {k_hex}, {v_hex} >")
                        child.setForeground(2, self._get_color("stl_val"))

                        if child.childCount() == 2:
                            self._update_node(child.child(0), payload_data, 0,
                                              payload_addr, data_map, stl_map)
                            self._update_node(child.child(1), payload_data,
                                              v_offset, payload_addr + v_offset,
                                              data_map, stl_map)

    def _clear_node_children(self, item, msg):
        for i in range(item.childCount()):
            child = item.child(i)
            child.setText(2, msg)
            child.setText(3, "")
            self._clear_node_children(child, msg)

    def _ctx_menu(self, pos):
        m = QMenu()
        item = self.itemAt(pos)
        if item:
            self.setCurrentItem(item)
        m.addAction("Add Watch Expression...", self._add_expression_dialog)
        m.addAction("Add Address...", self._add_address_dialog)
        if m.actions():
            m.addSeparator()
        if item:
            node_info = item.data(0, Qt.ItemDataRole.UserRole)
            if node_info:
                abs_addr = item.data(0, Qt.ItemDataRole.UserRole + 3)
                
                # 只允许对没有子成员的叶子节点进行示波器采集，且必须拥有合法的物理内存地址
                if (
                    not self._is_expression_symbol(node_info)
                    and not getattr(node_info, 'members', [])
                    and abs_addr is not None
                ):
                    m.addAction("Add to Oscilloscope",
                                lambda: self.sig_add_to_scope.emit(
                                    (abs_addr, node_info)))

                if getattr(node_info, 'is_pointer', False):
                    m.addAction("View Pointer as Array...",
                                lambda: self._view_ptr_as_array(item))
                                
        if item and not item.parent():
            refresh_menu = m.addMenu("Refresh")
            auto_action = refresh_menu.addAction("Auto Refresh While Running (5 Hz)")
            auto_action.setCheckable(True)
            auto_action.setChecked(self._is_auto_refresh_enabled(item))
            auto_action.setEnabled(not self._is_expression_symbol(item.data(0, Qt.ItemDataRole.UserRole)))
            auto_action.triggered.connect(
                lambda checked=False, it=item: self._set_auto_refresh(it, checked)
            )
            m.addAction("Remove from Watch List", self._remove_item)
            
        m.exec(self.viewport().mapToGlobal(pos))

    def _view_ptr_as_array(self, item):
        node_info = item.data(0, Qt.ItemDataRole.UserRole)
        current_size = item.data(0, Qt.ItemDataRole.UserRole + 2) or 1
        size, ok = QInputDialog.getInt(self, "View as Array",
                                       "Enter array size:", current_size, 1,
                                       10000)
        if ok:
            item.setData(0, Qt.ItemDataRole.UserRole + 2, size)
            item.takeChildren()
            inner_type = node_info.type_name
            if inner_type.endswith('*'): inner_type = inner_type[:-1].strip()

            p_size = node_info.pointed_size if node_info.pointed_size > 0 else DataDecoder.guess_size(
                inner_type)
            for i in range(size):
                child_member = SymbolMember(
                    name=f"[{i}]", type_name=inner_type, size=p_size,
                    offset=i * p_size, members=node_info.members,
                    enum_map=getattr(node_info, 'enum_map', {})
                )
                child_item = QTreeWidgetItem([f"[{i}]", inner_type, "-", "-"])
                child_item.setData(0, Qt.ItemDataRole.UserRole, child_member)
                item.addChild(child_item)
                if child_member.members: self._build_tree(child_item,
                                                          child_member.members)
            item.setExpanded(True)
            self.sig_targets_changed.emit()  # type: ignore

    def _add_expression_dialog(self):
        text, ok = QInputDialog.getText(
            self,
            "Add Watch Expression",
            "Variable, C/C++ expression, or address:",
        )
        if ok:
            self.sig_expression_add_requested.emit(str(text or ""))

    def _add_address_dialog(self):
        text, ok = QInputDialog.getText(
            self,
            "Add Address",
            "Address or typed address:",
            text="uint32_t@0x20000000",
        )
        if ok:
            self.sig_expression_add_requested.emit(str(text or ""))

    def _remove_item(self):
        item = self.currentItem()
        if not item or item.parent(): return
        idx = self.indexOfTopLevelItem(item)
        if idx >= 0:
            self.takeTopLevelItem(idx)
            del self.watch_symbols[idx]
            self.sig_targets_changed.emit()  # type: ignore
