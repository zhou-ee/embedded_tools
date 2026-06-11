import os
from PyQt6.QtWidgets import (
    QTableWidgetItem, QMessageBox
)
from PyQt6.QtCore import Qt


class ElfSymbolMixin:
    # ----------------- ELF 解析 -----------------
    def load_elf_symbols(self, elf_path):
        from core.elf import ElfParser

        try:
            parser = ElfParser(elf_path)
            symbols = parser.parse()
            self.apply_elf_symbols(elf_path, parser, symbols)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to parse ELF symbols:\n{e}")
            self.current_firmware_path = None
            self.symbol_lookup = {}
            self._watch_address_index_cache = None
            self._watch_address_index_signature = None
            self._symbol_filter_cache = []

    def apply_elf_symbols(self, elf_path, parser, symbols):
        self.current_firmware_path = elf_path
        self.lbl_title.setText(f" Embedded Tool - {os.path.basename(elf_path)}")
        self.elf_parser = parser
        self.all_symbols = list(symbols or [])
        self.symbol_lookup = {s.name: s for s in self.all_symbols}
        self._watch_address_index_cache = None
        self._watch_address_index_signature = None
        self._symbol_filter_cache = [
            (str(s.name or "").lower(), s) for s in self.all_symbols
        ]
        self.filter_symbols("")

        function_count = len(getattr(self.elf_parser, "functions", []) or [])
        self.statusBar().showMessage(
            f"Loaded {len(self.all_symbols)} symbols, {function_count} functions from {os.path.basename(elf_path)}"
        )
        self.tree_watch.load_global_types(getattr(self.elf_parser, "structs_layout", {}))
        self.refresh_breakpoint_symbol_refs()
        self.refresh_all_editor_breakpoint_markers()
        if self.engine and self.engine.isRunning():
            self.engine.update_elf_path(elf_path)

    def filter_symbols(self, txt):
        if not hasattr(self, 'all_symbols'): return
        txt = str(txt or "").lower()
        cache = getattr(self, "_symbol_filter_cache", None)
        if cache is None or len(cache) != len(self.all_symbols):
            cache = [(str(s.name or "").lower(), s) for s in self.all_symbols]
            self._symbol_filter_cache = cache
        res = [s for name, s in cache if txt in name][:500]

        self.tbl_syms.setUpdatesEnabled(False)
        self.tbl_syms.blockSignals(True)
        try:
            self.tbl_syms.setRowCount(len(res))
            for r, s in enumerate(res):
                i = QTableWidgetItem(s.name)
                i.setData(Qt.ItemDataRole.UserRole, s)
                self.tbl_syms.setItem(r, 0, i)
                self.tbl_syms.setItem(r, 1, QTableWidgetItem(s.type_name))
                self.tbl_syms.setItem(r, 2, QTableWidgetItem(f"0x{s.addr:X}"))
        finally:
            self.tbl_syms.blockSignals(False)
            self.tbl_syms.setUpdatesEnabled(True)
            self.tbl_syms.viewport().update()

    def add_watch_from_table(self, idx):
        sym = self.tbl_syms.item(idx.row(), 0).data(Qt.ItemDataRole.UserRole)
        self.tree_watch.add_symbol(sym)
        self.sync_engine_targets()

