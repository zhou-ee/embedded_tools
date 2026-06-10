import os
import sys
import glob
import json
import re
import shutil
import multiprocessing
from bisect import bisect_right
from queue import Empty
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QFileDialog, QTableWidgetItem, QMessageBox, QSplitter, QLineEdit,
    QAbstractItemView, QInputDialog, QDialog, QApplication,
    QComboBox, QLabel, QFrame, QTabWidget, QTabBar, QSizePolicy,
    QPlainTextEdit, QTreeView, QMenu, QCheckBox
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRect, QPoint, QEvent
from PyQt6.QtGui import QKeySequence, QShortcut, QFileSystemModel, QTextCursor

from core.bandwidth import check_bandwidth_feasibility
from core.elf import ElfParser
from core.svd import SvdParser
from core.types import DebugBreakpoint, SymbolInfo
from workers.monitor import MonitorEngine
from workers.flasher import FlashWorker
from workers.builder import BuildWorker, TOOLS_DIR
from ui.watch_tree import WatchTreeWidget
from ui.svd_registers import SvdRegisterPanel
from ui.theme_manager import ThemeManager
from ui.components import AutoTableWidget
from ui.project_tree import ProjectFileIconProvider
from ui.terminal_panel import TerminalPanel
from ui.icon_factory import IconFactoryMixin
from ui.docking import DebugDropOverlay
from ui.pyocd_targets import PyOCDTargetDialog
from ui.search_dialog import GlobalSearchDialog
from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor, create_code_font


SEARCH_MAX_FILE_BYTES = 2 * 1024 * 1024
SEARCH_BINARY_EXTENSIONS = {
    ".elf", ".axf", ".bin", ".o", ".obj", ".a", ".lib", ".dll",
    ".exe", ".pyc", ".pyd", ".png", ".jpg", ".jpeg", ".gif",
    ".bmp", ".ico", ".zip", ".7z", ".rar", ".pdf",
}


def _literal_matches_in_text(text, query, case_sensitive=False, limit=None):
    if not text or not query:
        return []
    haystack = text if case_sensitive else text.lower()
    needle = query if case_sensitive else query.lower()
    if not needle:
        return []

    matches = []
    start = 0
    step = max(1, len(needle))
    while True:
        pos = haystack.find(needle, start)
        if pos < 0:
            break
        matches.append((pos, len(query)))
        if limit is not None and len(matches) >= limit:
            break
        start = pos + step
    return matches


def _line_starts_for_text(text):
    starts = [0]
    index = text.find("\n")
    while index >= 0:
        starts.append(index + 1)
        index = text.find("\n", index + 1)
    return starts


def _search_text_payload(path, rel_path, text, query, case_sensitive=False, limit=None):
    matches = _literal_matches_in_text(text, query, case_sensitive, limit)
    if not matches:
        return []

    starts = _line_starts_for_text(text)
    results = []
    for start, length in matches:
        line_index = max(0, bisect_right(starts, start) - 1)
        line_start = starts[line_index]
        line_end = starts[line_index + 1] - 1 if line_index + 1 < len(starts) else len(text)
        preview = text[line_start:line_end].strip()
        if len(preview) > 240:
            preview = preview[:237] + "..."
        results.append({
            "path": path,
            "rel_path": rel_path,
            "line": line_index + 1,
            "column": start - line_start,
            "length": length,
            "preview": preview,
        })
    return results


def _read_search_text_from_disk(path):
    try:
        if os.path.getsize(path) > SEARCH_MAX_FILE_BYTES:
            return None
        with open(path, "rb") as handle:
            raw = handle.read(SEARCH_MAX_FILE_BYTES + 1)
        if len(raw) > SEARCH_MAX_FILE_BYTES or b"\0" in raw[:2048]:
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("gbk", errors="ignore")
    except Exception:
        return None


def _search_disk_file(task):
    path, rel_path, query, case_sensitive, limit = task
    text = _read_search_text_from_disk(path)
    if text is None:
        return []
    return _search_text_payload(path, rel_path, text, query, case_sensitive, limit)


class EditorManagementMixin:
    # ----------------- 界面控制与逻辑切换 -----------------
    def on_backend_changed(self, text):
        is_openocd = (text == "OpenOCD")
        self.lbl_cfg.setVisible(is_openocd)
        self.cb_cfg_file.setVisible(is_openocd)
        self.btn_browse_cfg.setVisible(is_openocd)
        self.save_project_settings()

    def select_project_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Open CMake Project")
        if folder:
            self.project_dir = folder
            self.elf_parser = None
            self.current_firmware_path = None
            self._source_resolve_cache = {}
            self._symbol_filter_cache = []
            self.svd_file_path = ""
            self.svd_parser = None
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_empty_state("Select an SVD file to populate the register tree.")
            self.clear_execution_location()
            self.all_symbols = []
            self.symbol_lookup = {}
            self.filter_symbols("")
            self.restore_breakpoints([])

            user_cfg_dir = os.path.join(self.project_dir, "user_configs")
            if not os.path.exists(user_cfg_dir):
                try: os.makedirs(user_cfg_dir)
                except: pass

            self.lbl_title.setText(f" {os.path.basename(folder)} ")
            self.file_model.setRootPath(self.project_dir)
            self.tree_files.setRootIndex(self.file_model.index(self.project_dir))
            if hasattr(self, "terminal_panel"):
                self.terminal_panel.set_working_directory(self.project_dir)
            
            self.scan_cfg_files()
            self.save_app_preset_settings()
            if hasattr(self, "restart_clangd_for_project"):
                self.restart_clangd_for_project()

            # 如果检测到 build 下有编译好的 elf，自动加载图纸
            elf_file = self.get_latest_elf()
            if elf_file:
                self.load_elf_symbols(elf_file)

    def open_project_folder(self, folder):
        folder = os.path.normpath(str(folder or "").strip())
        if not folder or not os.path.isdir(folder):
            return False

        self.project_dir = folder
        self.elf_parser = None
        self.current_firmware_path = None
        self._source_resolve_cache = {}
        self._symbol_filter_cache = []
        self.svd_file_path = ""
        self.svd_parser = None
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_empty_state("Select an SVD file to populate the register tree.")
        self.clear_execution_location()
        self.all_symbols = []
        self.symbol_lookup = {}
        self.filter_symbols("")
        self.restore_breakpoints([])

        user_cfg_dir = os.path.join(self.project_dir, "user_configs")
        if not os.path.exists(user_cfg_dir):
            try: os.makedirs(user_cfg_dir)
            except: pass

        self.lbl_title.setText(f" {os.path.basename(folder)} ")
        self.file_model.setRootPath(self.project_dir)
        self.tree_files.setRootIndex(self.file_model.index(self.project_dir))
        if hasattr(self, "terminal_panel"):
            self.terminal_panel.set_working_directory(self.project_dir)

        self.scan_cfg_files()
        self.save_app_preset_settings()
        if hasattr(self, "restart_clangd_for_project"):
            self.restart_clangd_for_project()

        elf_file = self.get_latest_elf()
        if elf_file:
            self.load_elf_symbols(elf_file)
        return True

    def on_file_double_clicked(self, index):
        path = self.file_model.filePath(index)
        if os.path.isfile(path):
            self.open_file_in_tab(path)

    def _editor_file_key(self, path):
        if not path:
            return ""
        try:
            normalized = os.path.abspath(os.path.realpath(os.path.normpath(str(path))))
        except Exception:
            normalized = os.path.normpath(str(path))
        return os.path.normcase(normalized)

    def _find_open_editor_exact(self, path):
        target_key = self._editor_file_key(path)
        if not target_key:
            return None, None, -1
        for pane in self.editor_panes:
            for i in range(pane.count()):
                editor = pane.widget(i)
                if self._editor_file_key(self.tab_files.get(editor, "")) == target_key:
                    return editor, pane, i
        for dialog in list(self.editor_floating_dialogs):
            editor = getattr(dialog, "editor", None)
            if self._editor_file_key(self.tab_files.get(editor, "")) == target_key:
                return editor, dialog, -1
        return None, None, -1

    def open_file_in_tab(self, path):
        path = os.path.normpath(os.path.abspath(str(path)))
        # 如果已经打开了，直接切换过去
        editor, owner, index = self._find_open_editor_exact(path)
        if editor is not None:
            if owner in self.editor_panes:
                owner.setCurrentIndex(index)
                self._set_active_editor_pane(owner)
            elif owner is not None:
                owner.raise_()
                owner.activateWindow()
            self._remember_active_editor(editor)
            self.refresh_editor_breakpoint_markers(editor)
            self.refresh_editor_execution_marker(editor)
            return editor

        # 检查是否为二进制文件
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except UnicodeDecodeError:
            try:
                with open(path, 'r', encoding='gbk', errors='ignore') as f:
                    content = f.read()
            except Exception:
                self.append_log(f"<span style='color:#e06c75'>Cannot read binary file: {path}</span><br>")
                return None

        editor = CodeEditor()
        editor.set_code_font_size(self.editor_font_size)
        editor.setPlainText(content)
        editor.document().setModified(False)

        file_name = os.path.basename(path)
        ext = os.path.splitext(path)[1].lower()
        if ext in ['.c', '.h', '.cpp', '.hpp', '.cc', '.cxx', '.hh', '.hxx', '.ipp']:
            editor.highlighter = CCppHighlighter(editor.document())
        elif file_name == "CMakeLists.txt" or ext == ".cmake":
            editor.highlighter = CMakeHighlighter(editor.document())

        editor.document().modificationChanged.connect(
            lambda modified, e=editor: self.on_editor_modification_changed(e, modified)
        )
        editor.sig_breakpoint_toggled.connect(self.on_editor_breakpoint_toggled)
        editor.sig_jump_requested.connect(self.on_editor_jump_requested)
        editor.sig_navigation_requested.connect(self.on_editor_navigation_requested)
        editor.sig_zoom_requested.connect(self.zoom_editors)

        self.tab_files[editor] = path
        if hasattr(self, "register_clangd_editor"):
            self.register_clangd_editor(editor, path)
        self.add_editor_tab(editor, self.editor_tab_title(editor), tooltip=path)
        self.refresh_all_editor_tab_titles()
        self.refresh_editor_breakpoint_markers(editor)
        self.refresh_editor_execution_marker(editor)
        return editor

    def _short_editor_parent_path(self, path):
        if not path:
            return ""
        parent = os.path.dirname(path)
        if not parent:
            return ""
        if self.project_dir:
            try:
                rel_parent = os.path.relpath(parent, self.project_dir)
                if not rel_parent.startswith(".."):
                    return rel_parent.replace("\\", "/")
            except ValueError:
                pass
        return parent.replace("\\", "/")

    def _is_duplicate_editor_basename(self, editor):
        path = self.tab_files.get(editor, "")
        if not path:
            return False
        base = os.path.basename(path).lower()
        count = 0
        for other_path in self.tab_files.values():
            if os.path.basename(other_path).lower() == base:
                count += 1
                if count > 1:
                    return True
        return False

    def editor_tab_title(self, editor, modified=None):
        path = self.tab_files.get(editor, "")
        base = os.path.basename(path) if path else "Untitled"
        if self._is_duplicate_editor_basename(editor):
            parent = self._short_editor_parent_path(path)
            if parent:
                base = f"{base} - {parent}"
        if modified is None and hasattr(editor, "document"):
            modified = editor.document().isModified()
        return f"*{base}" if modified else base

    def refresh_all_editor_tab_titles(self):
        for pane in getattr(self, "editor_panes", []):
            for index in range(pane.count()):
                editor = pane.widget(index)
                if editor in self.tab_files:
                    pane.setTabText(index, self.editor_tab_title(editor))
                    pane.setTabToolTip(index, self.tab_files.get(editor, ""))
        for dialog in list(getattr(self, "editor_floating_dialogs", [])):
            editor = getattr(dialog, "editor", None)
            if editor in self.tab_files:
                self._refresh_floating_editor_title(dialog, self.editor_tab_title(editor).lstrip("*"))

    def on_editor_modification_changed(self, editor, modified):
        pane = self.find_editor_pane(editor)
        if pane is not None:
            index = pane.indexOf(editor)
            if index != -1:
                pane.setTabText(index, self.editor_tab_title(editor, bool(modified)))
            return
        for dialog in list(self.editor_floating_dialogs):
            if getattr(dialog, "editor", None) is editor:
                self._refresh_floating_editor_title(dialog, self.editor_tab_title(editor, bool(modified)).lstrip("*"))
                return

    def on_editor_changed(self, editor):
        self.on_editor_modification_changed(editor, editor.document().isModified())

    def close_editor_tab(self, pane, index):
        if pane not in self.editor_panes or index < 0 or index >= pane.count():
            return False
        editor = pane.widget(index)
        if editor and editor.document().isModified():
            title = self.editor_tab_title(editor, modified=False)
            reply = QMessageBox.question(
                self, 'Save Changes?', f'Save changes to {title} before closing?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Yes:
                if not self.save_editor(editor):
                    return False
            elif reply == QMessageBox.StandardButton.Cancel:
                return False

        if hasattr(self, "unregister_clangd_editor"):
            self.unregister_clangd_editor(editor)
        if editor in self.tab_files:
            del self.tab_files[editor]
        if self.last_active_editor is editor:
            self.last_active_editor = None
        pane.removeTab(index)
        self._remove_editor_pane_if_empty(pane)
        self.refresh_all_editor_tab_titles()
        editor.deleteLater()
        return True

    def close_tab(self, index):
        return self.close_editor_tab(self.current_editor_pane(), index)

    def save_current_file(self):
        editor = self.active_code_editor()
        if editor:
            return self.save_editor(editor)
        return False

    def save_editor(self, editor):
        path = self.tab_files.get(editor)
        if not path:
            return False
        try:
            if hasattr(self, "format_editor_before_save"):
                self.format_editor_before_save(editor)
            content = editor.toPlainText()
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)

            editor.document().setModified(False)
            if hasattr(self, "notify_clangd_editor_saved"):
                self.notify_clangd_editor_saved(editor)
            pane = self.find_editor_pane(editor)
            if pane is not None:
                index = pane.indexOf(editor)
                if index != -1:
                    pane.setTabText(index, self.editor_tab_title(editor, modified=False))
            for dialog in list(self.editor_floating_dialogs):
                if getattr(dialog, "editor", None) is editor:
                    self._refresh_floating_editor_title(dialog, self.editor_tab_title(editor, modified=False))
            self.append_log(f"<span style='color:#98c379'>[Saved] {os.path.basename(path)}</span><br>")
            return True
        except Exception as e:
            QMessageBox.critical(self, "Save Failed", str(e))
            return False

    def _read_editor_disk_text(self, path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return f.read()
        except UnicodeDecodeError:
            with open(path, 'r', encoding='gbk', errors='ignore') as f:
                return f.read()

    def _editor_needs_save(self, editor):
        path = self.tab_files.get(editor)
        if not path:
            return False
        if editor.document().isModified():
            return True
        try:
            return self._read_editor_disk_text(path) != editor.toPlainText()
        except Exception:
            return True

    def save_all_modified_tabs(self):
        QApplication.processEvents()
        for editor in self.iter_open_editors():
            if editor and self._editor_needs_save(editor):
                if not self.save_editor(editor):
                    return False
        return True

    def append_log(self, html_text):
        self.txt_log.appendHtml(html_text)

    def active_code_editor(self):
        app = QApplication.instance()
        focus_widget = app.focusWidget() if app is not None else None
        focused_editor = self._editor_from_event_object(focus_widget)
        if focused_editor in self.tab_files:
            self._remember_active_editor(focused_editor)
            return focused_editor

        if self.last_active_editor in self.tab_files:
            return self.last_active_editor

        pane = self.current_editor_pane() if hasattr(self, "editor_panes") else None
        editor = pane.currentWidget() if pane is not None else None
        if isinstance(editor, CodeEditor):
            self._remember_active_editor(editor)
            return editor
        return None

    def on_editor_tab_changed(self, _index):
        pane = self.current_editor_pane()
        editor = pane.currentWidget() if pane is not None else None
        if isinstance(editor, CodeEditor):
            self._remember_active_editor(editor)
        else:
            editor = self.active_code_editor()
        if editor:
            self._remember_active_editor(editor)
            self.refresh_editor_breakpoint_markers(editor)
            self.refresh_editor_execution_marker(editor)
        if hasattr(self, "find_bar") and self.find_bar.isVisible():
            self.update_find_results()

    def _current_search_seed(self, editor=None):
        editor = editor or self.active_code_editor()
        if not editor:
            return ""

        cursor = editor.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().replace(chr(8233), "\n").strip()
            if selected and "\n" not in selected and len(selected) <= 200:
                return selected

        if hasattr(editor, "word_under_cursor"):
            return editor.word_under_cursor()
        return ""

    def set_find_replace_mode(self, replace_mode):
        if not hasattr(self, "find_replace_widgets"):
            return
        for widget in self.find_replace_widgets:
            widget.setVisible(bool(replace_mode))

    def show_find_bar(self, replace_mode=False):
        editor = self.active_code_editor()
        if not editor:
            self.statusBar().showMessage("Open a source file before searching.", 2000)
            return

        self.set_find_replace_mode(replace_mode)
        seed = self._current_search_seed(editor)
        self.find_bar.setVisible(True)
        if seed:
            self.le_find.setText(seed)
        else:
            self.update_find_results()
        self.le_find.setFocus()
        self.le_find.selectAll()

    def hide_find_bar(self):
        if hasattr(self, "find_bar"):
            self.find_bar.setVisible(False)
        self._find_matches = []
        self._find_current_index = -1
        for editor in list(self.tab_files.keys()):
            if hasattr(editor, "clear_search_ranges"):
                editor.clear_search_ranges()

    def _literal_matches(self, text, query, case_sensitive=False, limit=None):
        return _literal_matches_in_text(text, query, case_sensitive, limit)

    def _find_index_at_or_after_cursor(self, editor, matches):
        if not matches:
            return -1
        position = editor.textCursor().selectionStart()
        for index, (start, _length) in enumerate(matches):
            if start >= position:
                return index
        return 0

    def _sync_find_status(self):
        total = len(self._find_matches)
        if total <= 0:
            self.lbl_find_status.setText("0/0")
            enabled = False
        else:
            self.lbl_find_status.setText(f"{self._find_current_index + 1}/{total}")
            enabled = True
        for button in (
            self.btn_find_prev,
            self.btn_find_next,
            self.btn_replace_current,
            self.btn_replace_all_current,
        ):
            button.setEnabled(enabled)

    def update_find_results(self):
        if not hasattr(self, "le_find"):
            return
        editor = self.active_code_editor()
        if not editor:
            return

        query = self.le_find.text()
        matches = self._literal_matches(
            editor.toPlainText(),
            query,
            case_sensitive=self.chk_find_case.isChecked()
        )
        previous = None
        if 0 <= self._find_current_index < len(self._find_matches):
            previous = self._find_matches[self._find_current_index]

        self._find_matches = matches
        if not matches:
            self._find_current_index = -1
            if hasattr(editor, "clear_search_ranges"):
                editor.clear_search_ranges()
            self._sync_find_status()
            return

        if previous in matches:
            self._find_current_index = matches.index(previous)
        else:
            self._find_current_index = self._find_index_at_or_after_cursor(editor, matches)
        self._select_find_match(self._find_current_index, center=False)
        self._sync_find_status()

    def _select_find_match(self, index, center=False):
        editor = self.active_code_editor()
        if not editor or not (0 <= index < len(self._find_matches)):
            return False

        self._find_current_index = index
        start, length = self._find_matches[index]
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        if center:
            editor.centerCursor()
        else:
            editor.ensureCursorVisible()
        if hasattr(editor, "set_search_ranges"):
            editor.set_search_ranges(self._find_matches, self._find_matches[index])
        self._sync_find_status()
        return True

    def find_next_match(self):
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches:
            return
        next_index = (self._find_current_index + 1) % len(self._find_matches)
        self._select_find_match(next_index)

    def find_previous_match(self):
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches:
            return
        prev_index = (self._find_current_index - 1) % len(self._find_matches)
        self._select_find_match(prev_index)

    def replace_current_match(self):
        editor = self.active_code_editor()
        if not editor:
            return
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches or not (0 <= self._find_current_index < len(self._find_matches)):
            return

        start, length = self._find_matches[self._find_current_index]
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(self.le_replace.text())
        self.update_find_results()

    def replace_all_in_current_file(self):
        editor = self.active_code_editor()
        query = self.le_find.text()
        if not editor or not query:
            return
        pattern = re.compile(
            re.escape(query),
            0 if self.chk_find_case.isChecked() else re.IGNORECASE
        )
        new_text, count = pattern.subn(lambda _match: self.le_replace.text(), editor.toPlainText())
        if count <= 0:
            self.statusBar().showMessage("No matches in current file.", 1800)
            return

        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(new_text)
        cursor.endEditBlock()
        self.statusBar().showMessage(f"Replaced {count} matches in current file.", 2500)
        self.update_find_results()

    def open_global_search(self, replace_mode=False):
        seed = self._current_search_seed()
        dialog = GlobalSearchDialog(self, replace_mode=replace_mode, query=seed)
        dialog.exec()

    def _search_skip_dir(self, dirname):
        name = dirname.lower()
        return (
            name in {
                ".git", ".hg", ".svn", ".idea", ".vs", "__pycache__",
                "build", "dist", "node_modules", ".venv", "venv", "env",
            }
            or name.startswith("cmake-build")
        )

    def _search_skip_file(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext in SEARCH_BINARY_EXTENSIONS:
            return True
        try:
            if os.path.getsize(path) > SEARCH_MAX_FILE_BYTES:
                return True
            with open(path, "rb") as f:
                return b"\0" in f.read(2048)
        except Exception:
            return True

    def iter_project_search_files(self):
        if not self.project_dir:
            return
        for root, dirs, files in os.walk(self.project_dir):
            dirs[:] = [name for name in dirs if not self._search_skip_dir(name)]
            for name in files:
                path = os.path.join(root, name)
                if not self._search_skip_file(path):
                    yield os.path.normpath(path)

    def find_open_editor_for_path(self, path):
        editor, _owner, _index = self._find_open_editor_exact(path)
        return editor

    def read_project_text(self, path):
        editor = self.find_open_editor_for_path(path)
        if editor:
            return editor.toPlainText()
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            try:
                with open(path, "r", encoding="gbk", errors="ignore") as f:
                    return f.read()
            except Exception:
                return None
        except Exception:
            return None

    def _search_worker_count(self):
        cpu_count = os.cpu_count() or 2
        return max(2, min(16, cpu_count * 2))

    def _search_rel_path(self, path):
        try:
            return os.path.relpath(path, self.project_dir)
        except ValueError:
            return path

    def _open_editor_texts_for_search(self):
        texts = {}
        for editor, path in list(self.tab_files.items()):
            if not path or not hasattr(editor, "toPlainText"):
                continue
            texts[self._norm_source_path(path)] = editor.toPlainText()
        return texts

    def _append_search_results(self, results, file_results):
        if not file_results:
            return
        remaining = self.search_result_limit - len(results)
        if remaining > 0:
            results.extend(file_results[:remaining])

    def search_project_text(self, query, case_sensitive=False):
        results = []
        if not self.project_dir or not query:
            return results

        open_texts = self._open_editor_texts_for_search()
        disk_tasks = []
        for path in self.iter_project_search_files():
            rel_path = self._search_rel_path(path)
            text = open_texts.get(self._norm_source_path(path))
            if text is not None:
                self._append_search_results(
                    results,
                    _search_text_payload(
                        path, rel_path, text, query, case_sensitive,
                        self.search_result_limit - len(results)
                    )
                )
                QApplication.processEvents()
            else:
                disk_tasks.append((path, rel_path, query, case_sensitive, self.search_result_limit))
            if len(results) >= self.search_result_limit:
                break

        if disk_tasks and len(results) < self.search_result_limit:
            from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

            worker_count = min(self._search_worker_count(), len(disk_tasks))
            pending = {}
            task_iter = iter(disk_tasks)

            def submit_next(executor):
                try:
                    task = next(task_iter)
                except StopIteration:
                    return False
                pending[executor.submit(_search_disk_file, task)] = task[0]
                return True

            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                for _ in range(worker_count * 2):
                    if not submit_next(executor):
                        break

                while pending and len(results) < self.search_result_limit:
                    done, _not_done = wait(
                        pending,
                        timeout=0.05,
                        return_when=FIRST_COMPLETED
                    )
                    if not done:
                        QApplication.processEvents()
                        continue

                    for future in done:
                        pending.pop(future, None)
                        try:
                            self._append_search_results(results, future.result())
                        except Exception:
                            pass
                        if len(results) >= self.search_result_limit:
                            break
                        submit_next(executor)
                    QApplication.processEvents()

                for future in pending:
                    future.cancel()

        results.sort(key=lambda item: (
            str(item.get("rel_path", item.get("path", ""))).lower(),
            int(item.get("line", 0) or 0),
            int(item.get("column", 0) or 0),
        ))
        return results[:self.search_result_limit]

    def select_text_location(self, editor, line_num, column=0, length=0, center=True):
        if not isinstance(editor, QPlainTextEdit):
            return False
        block = editor.document().findBlockByLineNumber(int(line_num) - 1)
        if not block.isValid():
            return False
        start = block.position() + max(0, int(column or 0))
        cursor = editor.textCursor()
        cursor.setPosition(start)
        if length and length > 0:
            cursor.setPosition(start + int(length), QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        if center:
            editor.centerCursor()
        else:
            editor.ensureCursorVisible()
        return True

