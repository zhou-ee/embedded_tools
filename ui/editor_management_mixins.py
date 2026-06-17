import os
import re
import json
import shutil
import tempfile
from bisect import bisect_right
from PyQt6.QtWidgets import (
    QFileDialog, QMessageBox, QApplication, QPlainTextEdit, QMenu, QInputDialog
)
from PyQt6.QtGui import QTextCursor
from PyQt6.QtCore import QItemSelectionModel, QMimeData, QModelIndex, Qt, QUrl, QTimer, QSignalBlocker

from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor


SEARCH_MAX_FILE_BYTES = 2 * 1024 * 1024
SEARCH_BINARY_EXTENSIONS = {
    ".elf", ".axf", ".bin", ".o", ".obj", ".a", ".lib", ".dll",
    ".exe", ".pyc", ".pyd", ".png", ".jpg", ".jpeg", ".gif",
    ".bmp", ".ico", ".zip", ".7z", ".rar", ".pdf",
}
PROJECT_CLIPBOARD_MIME = "application/x-embedded-tool-project-files"
PROJECT_UNDO_LIMIT = 30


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
            if hasattr(self, "cleanup_project_undo_history"):
                self.cleanup_project_undo_history()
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
            self._watch_address_index_cache = None
            self._watch_address_index_signature = None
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

    def open_project_folder(self, folder, load_symbols=True, load_svd=True):
        folder = os.path.normpath(str(folder or "").strip())
        if not folder or not os.path.isdir(folder):
            return False

        if hasattr(self, "cleanup_project_undo_history"):
            self.cleanup_project_undo_history()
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
        self._watch_address_index_cache = None
        self._watch_address_index_signature = None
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

        self.scan_cfg_files(load_svd=load_svd)
        self.save_app_preset_settings()
        if hasattr(self, "restart_clangd_for_project"):
            self.restart_clangd_for_project()

        if load_symbols:
            elf_file = self.get_latest_elf()
            if elf_file:
                self.load_elf_symbols(elf_file)
        return True

    def on_file_double_clicked(self, index):
        path = self.file_model.filePath(index)
        if os.path.isfile(path):
            self.open_file_in_tab(path)

    def _norm_project_path(self, path):
        return os.path.normpath(os.path.abspath(str(path or "")))

    def _path_is_inside(self, parent, child):
        try:
            parent = self._norm_project_path(parent)
            child = self._norm_project_path(child)
            return os.path.commonpath([parent, child]) == parent
        except Exception:
            return False

    def _path_is_project_child(self, path):
        return bool(getattr(self, "project_dir", "")) and self._path_is_inside(self.project_dir, path)

    def _project_path_from_index(self, index):
        if index is None or not index.isValid():
            return ""
        if index.column() != 0:
            index = index.siblingAtColumn(0)
        path = self.file_model.filePath(index)
        return self._norm_project_path(path) if path else ""

    def _project_selected_paths(self):
        if not hasattr(self, "tree_files") or not getattr(self, "project_dir", ""):
            return []
        selection = self.tree_files.selectionModel()
        indexes = selection.selectedRows(0) if selection is not None else []
        if not indexes:
            current = self.tree_files.currentIndex()
            if current.isValid():
                indexes = [current.siblingAtColumn(0)]
        paths = []
        seen = set()
        for index in indexes:
            if not self._project_index_is_visible(index):
                continue
            path = self._project_path_from_index(index)
            key = os.path.normcase(path)
            if path and self._path_is_project_child(path) and key not in seen:
                paths.append(path)
                seen.add(key)
        return paths

    def _project_index_is_visible(self, index):
        if not hasattr(self, "tree_files") or index is None or not index.isValid():
            return False
        root_index = self.tree_files.rootIndex()
        parent = index.parent()
        while parent.isValid() and parent != root_index:
            if not self.tree_files.isExpanded(parent):
                return False
            parent = parent.parent()
        return True

    def _project_target_dir(self, index=None, use_current=True):
        path = self._project_path_from_index(index) if index is not None else ""
        if not path:
            selected = self._project_selected_paths()
            if selected:
                path = selected[-1]
        if not path:
            current = getattr(self, "tree_files", None).currentIndex() if use_current and hasattr(self, "tree_files") else QModelIndex()
            if self._project_index_is_visible(current):
                path = self._project_path_from_index(current)
        if not path:
            path = getattr(self, "project_dir", "")
        if os.path.isfile(path):
            path = os.path.dirname(path)
        path = self._norm_project_path(path)
        if not path or not os.path.isdir(path) or not self._path_is_project_child(path):
            return self._norm_project_path(getattr(self, "project_dir", ""))
        return path

    def _validate_project_entry_path(self, text, allow_nested=True):
        value = str(text or "").strip().replace("\\", "/")
        if not value:
            return "", "Name is empty."
        if os.path.isabs(value) or os.path.splitdrive(value)[0]:
            return "", "Use a relative name inside the project."
        invalid_chars = set('<>:"|?*')
        parts = [part.strip() for part in value.split("/")]
        if any(part in ("", ".", "..") for part in parts):
            return "", "Name contains an invalid path segment."
        if not allow_nested and len(parts) != 1:
            return "", "Rename accepts a single file or folder name."
        for part in parts:
            if any(ch in invalid_chars or ord(ch) < 32 for ch in part):
                return "", f"Name contains an invalid character: {part}"
            if part.endswith(".") or part.endswith(" "):
                return "", "Names cannot end with a dot or space."
        return os.path.join(*parts), ""

    def _unique_project_destination(self, target_dir, name):
        base_name = os.path.basename(name.rstrip(os.sep))
        stem, ext = os.path.splitext(base_name)
        candidate = os.path.join(target_dir, base_name)
        if not os.path.exists(candidate):
            return candidate
        candidate = os.path.join(target_dir, f"{stem} copy{ext}")
        if not os.path.exists(candidate):
            return candidate
        index = 2
        while True:
            candidate = os.path.join(target_dir, f"{stem} copy {index}{ext}")
            if not os.path.exists(candidate):
                return candidate
            index += 1

    def _project_undo_stack_ref(self):
        stack = getattr(self, "_project_undo_stack", None)
        if stack is None:
            stack = []
            self._project_undo_stack = stack
        return stack

    def _project_undo_trash_root(self):
        root = getattr(self, "_project_undo_trash", "")
        if root and os.path.isdir(root):
            return root
        root = tempfile.mkdtemp(prefix="embedded_tool_project_undo_")
        self._project_undo_trash = root
        return root

    def _project_undo_label(self, action=None):
        if action is None:
            stack = self._project_undo_stack_ref()
            action = stack[-1] if stack else None
        return str((action or {}).get("label", "") or "")

    def _discard_project_undo_action(self, action):
        for entry in (action or {}).get("deleted", []) or []:
            backup = entry.get("backup")
            if backup and os.path.exists(backup):
                try:
                    if os.path.isdir(backup):
                        shutil.rmtree(backup)
                    else:
                        os.remove(backup)
                except Exception:
                    pass

    def _push_project_undo(self, action):
        if not action:
            return
        stack = self._project_undo_stack_ref()
        stack.append(action)
        while len(stack) > PROJECT_UNDO_LIMIT:
            self._discard_project_undo_action(stack.pop(0))

    def cleanup_project_undo_history(self):
        for action in list(getattr(self, "_project_undo_stack", []) or []):
            self._discard_project_undo_action(action)
        self._project_undo_stack = []
        root = getattr(self, "_project_undo_trash", "")
        if root and os.path.isdir(root):
            try:
                shutil.rmtree(root)
            except Exception:
                pass
        self._project_undo_trash = ""

    def _project_top_level_paths(self, paths):
        normalized = []
        seen = set()
        for path in paths or []:
            norm_path = self._norm_project_path(path)
            key = os.path.normcase(norm_path)
            if norm_path and key not in seen:
                normalized.append(norm_path)
                seen.add(key)

        top_level = []
        for path in sorted(normalized, key=len):
            if any(os.path.isdir(parent) and self._path_is_inside(parent, path) for parent in top_level):
                continue
            top_level.append(path)
        return top_level

    def _remove_project_path_for_undo(self, path):
        path = self._norm_project_path(path)
        if not path or not self._path_is_project_child(path) or not os.path.exists(path):
            return True
        if os.path.normcase(path) == os.path.normcase(self._norm_project_path(getattr(self, "project_dir", ""))):
            return False
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        return True

    def _undo_created_project_paths(self, paths):
        dirty_editors = [
            editor for editor in self._open_editors_under_paths(paths)
            if getattr(editor, "document", lambda: None)() is not None and editor.document().isModified()
        ]
        if dirty_editors:
            QMessageBox.warning(self, "Undo", "Save or close modified files before undoing this file operation.")
            return False

        open_editors = self._open_editors_under_paths(paths)
        for editor in open_editors:
            pane = self.find_editor_pane(editor)
            if pane is not None:
                index = pane.indexOf(editor)
                if index >= 0:
                    self.close_editor_tab(pane, index)

        errors = []
        for path in sorted(paths or [], key=lambda value: len(str(value)), reverse=True):
            try:
                if not self._remove_project_path_for_undo(path):
                    errors.append(os.path.basename(path))
            except Exception as exc:
                errors.append(f"{os.path.basename(path)}: {exc}")
        if errors:
            QMessageBox.warning(self, "Undo Issues", "\n".join(errors[:8]))
            return False
        return True

    def _undo_project_moves(self, moves):
        errors = []
        restored = []
        for move in reversed(moves or []):
            old_path = self._norm_project_path(move.get("old", ""))
            new_path = self._norm_project_path(move.get("new", ""))
            if not old_path or not new_path:
                continue
            if not os.path.exists(new_path):
                errors.append(f"Missing: {new_path}")
                continue
            if os.path.exists(old_path):
                errors.append(f"Already exists: {old_path}")
                continue
            try:
                os.makedirs(os.path.dirname(old_path), exist_ok=True)
                shutil.move(new_path, old_path)
                self._update_open_editor_paths_after_move(new_path, old_path)
                restored.append(old_path)
            except Exception as exc:
                errors.append(f"{os.path.basename(new_path)}: {exc}")

        if errors:
            QMessageBox.warning(self, "Undo Issues", "\n".join(errors[:8]))
        if restored:
            self._select_project_path_later(restored[-1])
        return bool(restored) and not errors

    def _undo_project_delete(self, entries):
        errors = []
        restored = []
        for entry in reversed(entries or []):
            original = self._norm_project_path(entry.get("original", ""))
            backup = entry.get("backup", "")
            if not original or not backup:
                continue
            if not os.path.exists(backup):
                errors.append(f"Backup missing: {original}")
                continue
            if os.path.exists(original):
                errors.append(f"Already exists: {original}")
                continue
            try:
                os.makedirs(os.path.dirname(original), exist_ok=True)
                shutil.move(backup, original)
                restored.append(original)
            except Exception as exc:
                errors.append(f"{os.path.basename(original)}: {exc}")

        if errors:
            QMessageBox.warning(self, "Undo Issues", "\n".join(errors[:8]))
        if restored:
            self._select_project_path_later(restored[-1])
        return bool(restored) and not errors

    def undo_project_file_operation(self):
        stack = self._project_undo_stack_ref()
        if not stack:
            self.statusBar().showMessage("No project file operation to undo.", 1800)
            return False

        action = stack[-1]
        kind = action.get("kind")
        ok = False
        if kind in ("create", "paste_copy"):
            ok = self._undo_created_project_paths(action.get("created", []))
        elif kind in ("rename", "move"):
            ok = self._undo_project_moves(action.get("moves", []))
        elif kind == "delete":
            ok = self._undo_project_delete(action.get("deleted", []))
        else:
            stack.pop()
            return False

        if not ok:
            return False
        stack.pop()
        self.statusBar().showMessage(f"Undid {self._project_undo_label(action)}.", 2200)
        return True

    def _select_project_path_later(self, path):
        if not path or not hasattr(self, "tree_files"):
            return
        def select():
            index = self.file_model.index(path)
            if index.isValid():
                self.tree_files.setCurrentIndex(index)
                self.tree_files.scrollTo(index)
        QTimer.singleShot(120, select)

    def _project_clipboard_payload(self):
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData() if clipboard is not None else None
        if mime is not None:
            internal_paths, internal_cut = self._project_paths_from_internal_mime(mime)
            if internal_paths:
                return internal_paths, internal_cut

            external_paths = self._project_paths_from_mime(mime)
            if external_paths:
                return external_paths, self._project_cut_from_mime(mime)

        payload = getattr(self, "_project_file_clipboard", None)
        if payload:
            paths = [p for p in payload.get("paths", []) if os.path.exists(p)]
            if paths:
                return paths, bool(payload.get("cut", False))
        return [], False

    def _clean_clipboard_path(self, text):
        value = str(text or "").strip().strip('"')
        if not value:
            return ""
        if value.lower().startswith("file:"):
            url = QUrl(value)
            if url.isLocalFile():
                value = url.toLocalFile()
        return self._norm_project_path(value) if os.path.exists(value) else ""

    def _project_paths_from_text(self, text):
        paths = []
        seen = set()
        for raw in re.split(r"[\r\n]+", str(text or "")):
            path = self._clean_clipboard_path(raw)
            key = os.path.normcase(path)
            if path and key not in seen:
                paths.append(path)
                seen.add(key)
        return paths

    def _project_paths_from_windows_mime(self, mime):
        paths = []
        seen = set()
        for fmt in mime.formats():
            if "FileNameW" in fmt:
                try:
                    text = bytes(mime.data(fmt)).decode("utf-16le", errors="ignore")
                except Exception:
                    text = ""
                chunks = text.split("\x00")
            elif 'value="FileName"' in fmt or "value=FileName" in fmt:
                raw = bytes(mime.data(fmt))
                try:
                    text = raw.decode("mbcs", errors="ignore")
                except Exception:
                    text = raw.decode(errors="ignore")
                chunks = text.split("\x00")
            else:
                continue
            for chunk in chunks:
                path = self._clean_clipboard_path(chunk)
                key = os.path.normcase(path)
                if path and key not in seen:
                    paths.append(path)
                    seen.add(key)
        return paths

    def _project_paths_from_internal_mime(self, mime):
        if not mime.hasFormat(PROJECT_CLIPBOARD_MIME):
            return [], False
        try:
            payload = json.loads(bytes(mime.data(PROJECT_CLIPBOARD_MIME)).decode("utf-8"))
        except Exception:
            return [], False
        paths = [
            self._norm_project_path(path)
            for path in payload.get("paths", [])
            if path and os.path.exists(path)
        ]
        return paths, bool(payload.get("cut", False))

    def _project_paths_from_mime(self, mime):
        paths = []
        seen = set()

        if mime.hasUrls():
            for url in mime.urls():
                if not url.isLocalFile() or not url.toLocalFile():
                    continue
                path = self._clean_clipboard_path(url.toLocalFile())
                key = os.path.normcase(path)
                if path and key not in seen:
                    paths.append(path)
                    seen.add(key)

        for path in self._project_paths_from_windows_mime(mime):
            key = os.path.normcase(path)
            if key not in seen:
                paths.append(path)
                seen.add(key)

        if not paths and mime.hasText():
            for path in self._project_paths_from_text(mime.text()):
                key = os.path.normcase(path)
                if key not in seen:
                    paths.append(path)
                    seen.add(key)
        return paths

    def _project_cut_from_mime(self, mime):
        for fmt in mime.formats():
            if "Preferred DropEffect" not in fmt:
                continue
            raw = bytes(mime.data(fmt))
            if len(raw) >= 4:
                return int.from_bytes(raw[:4], "little") == 2
        return False

    def _set_project_clipboard(self, paths, cut=False):
        paths = [self._norm_project_path(path) for path in paths if path and os.path.exists(path)]
        if not paths:
            return False
        self._project_file_clipboard = {"paths": paths, "cut": bool(cut)}
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(path) for path in paths])
        mime.setText("\n".join(paths))
        mime.setData(
            PROJECT_CLIPBOARD_MIME,
            json.dumps({"paths": paths, "cut": bool(cut)}).encode("utf-8"),
        )
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setMimeData(mime)
        action = "Cut" if cut else "Copied"
        self.statusBar().showMessage(f"{action} {len(paths)} item(s).", 1800)
        return True

    def _clear_project_tree_selection(self):
        if not hasattr(self, "tree_files"):
            return
        selection = self.tree_files.selectionModel()
        if selection is not None:
            selection.clearSelection()
            selection.clearCurrentIndex()
        self.tree_files.setCurrentIndex(QModelIndex())

    def handle_project_tree_mouse_press(self, obj, event):
        if not hasattr(self, "tree_files") or obj is not self.tree_files.viewport():
            return False
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return False
        if self.tree_files.indexAt(event.pos()).isValid():
            return False
        self._clear_project_tree_selection()
        return False

    def handle_project_tree_collapsed(self, index):
        if not hasattr(self, "tree_files") or index is None or not index.isValid():
            return
        collapsed_path = self._project_path_from_index(index)
        if not collapsed_path:
            return

        selection = self.tree_files.selectionModel()
        selected_indexes = selection.selectedRows(0) if selection is not None else []
        current_index = self.tree_files.currentIndex()
        stale_indexes = [
            selected_index
            for selected_index in list(selected_indexes) + [current_index]
            if selected_index.isValid()
            and selected_index != index
            and self._path_is_inside(collapsed_path, self._project_path_from_index(selected_index))
        ]
        if not stale_indexes:
            return

        if selection is not None:
            selection.select(
                index,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            selection.setCurrentIndex(
                index,
                QItemSelectionModel.SelectionFlag.Current
                | QItemSelectionModel.SelectionFlag.Rows,
            )
        self.tree_files.setCurrentIndex(index)

    def show_project_tree_menu(self, pos):
        index = self.tree_files.indexAt(pos)
        if index.isValid() and index.column() != 0:
            index = index.siblingAtColumn(0)
        selection = self.tree_files.selectionModel()
        if index.isValid():
            if selection is not None and not selection.isSelected(index):
                selection.select(
                    index,
                    QItemSelectionModel.SelectionFlag.ClearAndSelect
                    | QItemSelectionModel.SelectionFlag.Rows,
                )
                self.tree_files.setCurrentIndex(index)
            target_dir = self._project_target_dir(index, use_current=False)
        else:
            self._clear_project_tree_selection()
            target_dir = self._norm_project_path(getattr(self, "project_dir", ""))

        selected_paths = self._project_selected_paths()
        clipboard_paths, _clipboard_cut = self._project_clipboard_payload()
        undo_label = self._project_undo_label()

        menu = QMenu(self.tree_files)
        new_file_action = menu.addAction("New File...", lambda: self.new_project_file(target_dir))
        new_folder_action = menu.addAction("New Folder...", lambda: self.new_project_folder(target_dir))
        new_file_action.setEnabled(bool(target_dir))
        new_folder_action.setEnabled(bool(target_dir))
        menu.addSeparator()

        copy_action = menu.addAction("Copy", self.copy_project_selection)
        cut_action = menu.addAction("Cut", self.cut_project_selection)
        paste_action = menu.addAction("Paste", lambda: self.paste_project_clipboard(target_dir))
        copy_action.setEnabled(bool(selected_paths))
        cut_action.setEnabled(bool(selected_paths))
        paste_action.setEnabled(bool(target_dir and clipboard_paths))
        menu.addSeparator()

        rename_action = menu.addAction("Rename...", self.rename_project_selection)
        delete_action = menu.addAction("Delete...", self.delete_project_selection)
        rename_action.setEnabled(len(selected_paths) == 1)
        delete_action.setEnabled(bool(selected_paths))
        menu.addSeparator()

        undo_action = menu.addAction(
            f"Undo {undo_label}" if undo_label else "Undo",
            self.undo_project_file_operation,
        )
        undo_action.setEnabled(bool(undo_label))

        menu.exec(self.tree_files.viewport().mapToGlobal(pos))

    def new_project_file(self, target_dir=None):
        target_dir = target_dir or self._project_target_dir()
        if not target_dir:
            return False
        text, ok = QInputDialog.getText(self, "New File", "File name:")
        if not ok:
            return False
        rel_path, error = self._validate_project_entry_path(text, allow_nested=True)
        if error:
            QMessageBox.warning(self, "New File", error)
            return False
        path = self._norm_project_path(os.path.join(target_dir, rel_path))
        if not self._path_is_project_child(path):
            QMessageBox.warning(self, "New File", "File must be inside the project.")
            return False
        if os.path.exists(path):
            QMessageBox.warning(self, "New File", f"Already exists:\n{path}")
            return False
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8"):
                pass
            self._push_project_undo({
                "kind": "create",
                "label": "Create File",
                "created": [path],
            })
            self.statusBar().showMessage(f"Created file: {os.path.basename(path)}", 2200)
            self._select_project_path_later(path)
            self.open_file_in_tab(path)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "New File Failed", str(exc))
            return False

    def new_project_folder(self, target_dir=None):
        target_dir = target_dir or self._project_target_dir()
        if not target_dir:
            return False
        text, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if not ok:
            return False
        rel_path, error = self._validate_project_entry_path(text, allow_nested=True)
        if error:
            QMessageBox.warning(self, "New Folder", error)
            return False
        path = self._norm_project_path(os.path.join(target_dir, rel_path))
        if not self._path_is_project_child(path):
            QMessageBox.warning(self, "New Folder", "Folder must be inside the project.")
            return False
        if os.path.exists(path):
            QMessageBox.warning(self, "New Folder", f"Already exists:\n{path}")
            return False
        try:
            os.makedirs(path, exist_ok=False)
            self._push_project_undo({
                "kind": "create",
                "label": "Create Folder",
                "created": [path],
            })
            self.statusBar().showMessage(f"Created folder: {os.path.basename(path)}", 2200)
            self._select_project_path_later(path)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "New Folder Failed", str(exc))
            return False

    def copy_project_selection(self):
        return self._set_project_clipboard(self._project_selected_paths(), cut=False)

    def cut_project_selection(self):
        return self._set_project_clipboard(self._project_selected_paths(), cut=True)

    def paste_project_clipboard(self, target_dir=None):
        target_dir = target_dir or self._project_target_dir()
        paths, cut = self._project_clipboard_payload()
        if not target_dir or not paths:
            return False
        created = []
        moves = []
        errors = []
        for source in paths:
            source = self._norm_project_path(source)
            if not os.path.exists(source):
                errors.append(f"Missing: {source}")
                continue
            if os.path.isdir(source) and self._path_is_inside(source, target_dir):
                errors.append(f"Cannot paste a folder into itself: {source}")
                continue
            if cut and os.path.normcase(os.path.dirname(source)) == os.path.normcase(target_dir):
                continue
            destination = self._unique_project_destination(target_dir, os.path.basename(source))
            try:
                if cut:
                    shutil.move(source, destination)
                    self._update_open_editor_paths_after_move(source, destination)
                    moves.append({"old": source, "new": destination})
                elif os.path.isdir(source):
                    shutil.copytree(source, destination)
                else:
                    shutil.copy2(source, destination)
                created.append(destination)
            except Exception as exc:
                errors.append(f"{os.path.basename(source)}: {exc}")

        if cut and created and not errors:
            self._project_file_clipboard = None
        if created:
            if cut and moves:
                self._push_project_undo({
                    "kind": "move",
                    "label": "Move",
                    "moves": moves,
                })
            elif not cut:
                self._push_project_undo({
                    "kind": "paste_copy",
                    "label": "Paste",
                    "created": created,
                })
            self.statusBar().showMessage(
                f"{'Moved' if cut else 'Pasted'} {len(created)} item(s).",
                2200,
            )
            self._select_project_path_later(created[-1])
        if errors:
            QMessageBox.warning(self, "Paste Issues", "\n".join(errors[:8]))
        return bool(created)

    def rename_project_selection(self):
        paths = self._project_selected_paths()
        if len(paths) != 1:
            return False
        old_path = paths[0]
        new_name, ok = QInputDialog.getText(self, "Rename", "New name:", text=os.path.basename(old_path))
        if not ok:
            return False
        rel_name, error = self._validate_project_entry_path(new_name, allow_nested=False)
        if error:
            QMessageBox.warning(self, "Rename", error)
            return False
        new_path = self._norm_project_path(os.path.join(os.path.dirname(old_path), rel_name))
        if os.path.normcase(old_path) == os.path.normcase(new_path):
            return False
        if os.path.exists(new_path):
            QMessageBox.warning(self, "Rename", f"Already exists:\n{new_path}")
            return False
        try:
            os.rename(old_path, new_path)
            self._update_open_editor_paths_after_move(old_path, new_path)
            self._push_project_undo({
                "kind": "rename",
                "label": "Rename",
                "moves": [{"old": old_path, "new": new_path}],
            })
            self.statusBar().showMessage(f"Renamed to {os.path.basename(new_path)}", 2200)
            self._select_project_path_later(new_path)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "Rename Failed", str(exc))
            return False

    def _open_editors_under_paths(self, paths):
        matches = []
        roots = [self._norm_project_path(path) for path in paths]
        for editor, path in list(getattr(self, "tab_files", {}).items()):
            norm_path = self._norm_project_path(path)
            if any(
                os.path.normcase(norm_path) == os.path.normcase(root)
                or (os.path.isdir(root) and self._path_is_inside(root, norm_path))
                for root in roots
            ):
                matches.append(editor)
        return matches

    def delete_project_selection(self):
        paths = self._project_top_level_paths(self._project_selected_paths())
        if not paths:
            return False
        dirty_editors = [
            editor for editor in self._open_editors_under_paths(paths)
            if getattr(editor, "document", lambda: None)() is not None and editor.document().isModified()
        ]
        if dirty_editors:
            QMessageBox.warning(self, "Delete", "Save or close modified files before deleting them.")
            return False
        names = "\n".join(os.path.basename(path) for path in paths[:8])
        if len(paths) > 8:
            names += f"\n... and {len(paths) - 8} more"
        reply = QMessageBox.question(
            self,
            "Delete",
            f"Delete selected item(s)?\n\n{names}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return False

        open_editors = self._open_editors_under_paths(paths)
        for editor in open_editors:
            pane = self.find_editor_pane(editor)
            if pane is not None:
                index = pane.indexOf(editor)
                if index >= 0:
                    self.close_editor_tab(pane, index)

        deleted = 0
        errors = []
        deleted_entries = []
        action_dir = ""
        for path in sorted(paths, key=lambda p: len(p), reverse=True):
            try:
                if not action_dir:
                    action_dir = tempfile.mkdtemp(prefix="delete_", dir=self._project_undo_trash_root())
                backup_name = f"{deleted}_{os.path.basename(path)}"
                backup_path = os.path.join(action_dir, backup_name)
                shutil.move(path, backup_path)
                deleted_entries.append({
                    "original": path,
                    "backup": backup_path,
                })
                deleted += 1
            except Exception as exc:
                errors.append(f"{os.path.basename(path)}: {exc}")
        if deleted:
            self._push_project_undo({
                "kind": "delete",
                "label": "Delete",
                "deleted": deleted_entries,
            })
            self.statusBar().showMessage(f"Deleted {deleted} item(s).", 2200)
        if errors:
            QMessageBox.warning(self, "Delete Issues", "\n".join(errors[:8]))
        return deleted > 0

    def _update_open_editor_paths_after_move(self, old_path, new_path):
        old_path = self._norm_project_path(old_path)
        new_path = self._norm_project_path(new_path)
        old_is_dir = os.path.isdir(new_path)
        for editor, path in list(getattr(self, "tab_files", {}).items()):
            norm_path = self._norm_project_path(path)
            if os.path.normcase(norm_path) == os.path.normcase(old_path):
                mapped = new_path
            elif old_is_dir and self._path_is_inside(old_path, norm_path):
                mapped = os.path.join(new_path, os.path.relpath(norm_path, old_path))
            else:
                continue
            self._unwatch_editor_file(path, exclude_editor=editor)
            if hasattr(self, "unregister_clangd_editor"):
                self.unregister_clangd_editor(editor)
            self.tab_files[editor] = self._norm_project_path(mapped)
            self._watch_editor_file(self.tab_files[editor])
            if hasattr(self, "register_clangd_editor"):
                self.register_clangd_editor(editor, self.tab_files[editor])
        self.refresh_all_editor_tab_titles()

    def _editor_watch_key(self, path):
        if not path:
            return ""
        try:
            return os.path.normcase(os.path.abspath(os.path.normpath(str(path))))
        except Exception:
            return os.path.normcase(os.path.normpath(str(path)))

    def _watch_editor_file(self, path):
        watcher = getattr(self, "editor_file_watcher", None)
        if watcher is None or not path or not os.path.exists(path):
            return
        watched = {self._editor_watch_key(item) for item in watcher.files()}
        key = self._editor_watch_key(path)
        if key not in watched:
            try:
                watcher.addPath(path)
            except Exception:
                pass

    def _unwatch_editor_file(self, path, exclude_editor=None):
        watcher = getattr(self, "editor_file_watcher", None)
        if watcher is None or not path:
            return
        key = self._editor_watch_key(path)
        still_open = any(
            self._editor_watch_key(other_path) == key
            for other_editor, other_path in getattr(self, "tab_files", {}).items()
            if other_editor is not exclude_editor and other_path
        )
        if still_open:
            return
        for watched_path in list(watcher.files()):
            if self._editor_watch_key(watched_path) == key:
                try:
                    watcher.removePath(watched_path)
                except Exception:
                    pass
        timers = getattr(self, "_editor_reload_timers", None)
        if isinstance(timers, dict):
            timer = timers.pop(key, None)
            if timer:
                timer.stop()
                timer.deleteLater()
        getattr(self, "_editor_external_change_prompted", set()).discard(key)

    def _editor_for_disk_path(self, path):
        target_key = self._editor_watch_key(path)
        for editor, editor_path in list(getattr(self, "tab_files", {}).items()):
            if self._editor_watch_key(editor_path) == target_key:
                return editor
        return None

    def on_watched_editor_file_changed(self, path):
        key = self._editor_watch_key(path)
        if not key:
            return
        if key in getattr(self, "_editor_internal_save_paths", set()):
            self._editor_internal_save_paths.discard(key)
            self._watch_editor_file(path)
            editor = self._editor_for_disk_path(path)
            if editor is None:
                return
            try:
                if os.path.exists(path) and self._read_editor_disk_text(path) == editor.toPlainText():
                    return
            except Exception:
                return
        timers = getattr(self, "_editor_reload_timers", None)
        if timers is None:
            self._editor_reload_timers = {}
            timers = self._editor_reload_timers
        timer = timers.get(key)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda p=path: self._handle_editor_file_changed(p))
            timers[key] = timer
        timer.start(180)

    def _handle_editor_file_changed(self, path):
        key = self._editor_watch_key(path)
        timer = getattr(self, "_editor_reload_timers", {}).pop(key, None)
        if timer:
            timer.deleteLater()
        self._watch_editor_file(path)
        editor = self._editor_for_disk_path(path)
        if editor is None:
            return
        if not os.path.exists(path):
            self.statusBar().showMessage(f"File removed on disk: {os.path.basename(path)}", 3200)
            return
        try:
            disk_text = self._read_editor_disk_text(path)
        except Exception:
            return
        if disk_text == editor.toPlainText():
            editor.document().setModified(False)
            self.refresh_all_editor_tab_titles()
            return
        if editor.document().isModified():
            if key not in getattr(self, "_editor_external_change_prompted", set()):
                self._editor_external_change_prompted.add(key)
                self.statusBar().showMessage(
                    f"{os.path.basename(path)} changed on disk; save or reload manually to resolve.",
                    5000,
                )
            return
        self._reload_editor_from_text(editor, path, disk_text)

    def _reload_editor_from_text(self, editor, path, text):
        cursor = editor.textCursor()
        position = min(cursor.position(), len(text))
        anchor = min(cursor.anchor(), len(text))
        scrollbar = editor.verticalScrollBar()
        scroll_value = scrollbar.value() if scrollbar is not None else 0
        blocker = QSignalBlocker(editor.document())
        try:
            editor.setPlainText(text)
            editor.document().setModified(False)
        finally:
            del blocker
        new_cursor = editor.textCursor()
        new_cursor.setPosition(anchor)
        new_cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(new_cursor)
        if scrollbar is not None:
            scrollbar.setValue(min(scroll_value, scrollbar.maximum()))
        if hasattr(self, "unregister_clangd_editor"):
            self.unregister_clangd_editor(editor)
        if hasattr(self, "register_clangd_editor"):
            self.register_clangd_editor(editor, path)
        self.refresh_all_editor_tab_titles()
        self.refresh_editor_breakpoint_markers(editor)
        self.refresh_editor_execution_marker(editor)
        getattr(self, "_editor_external_change_prompted", set()).discard(self._editor_watch_key(path))
        self.statusBar().showMessage(f"Reloaded {os.path.basename(path)} from disk.", 2400)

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
        editor.sig_add_watch_requested.connect(self.on_editor_add_watch_requested)
        editor.sig_navigation_requested.connect(self.on_editor_navigation_requested)
        editor.sig_zoom_requested.connect(self.zoom_editors)

        self.tab_files[editor] = path
        self._watch_editor_file(path)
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

    def on_editor_add_watch_requested(self, editor, word):
        name = str(word or "").strip()
        if not name:
            return
        if editor is not None:
            self._remember_active_editor(editor)
        symbol = self.symbol_lookup.get(name) if getattr(self, "symbol_lookup", None) else None
        if symbol is None:
            if hasattr(self, "add_watch_expression"):
                self.add_watch_expression(name)
            return
        self.tree_watch.add_symbol(symbol)
        self.sync_engine_targets()
        if hasattr(self, "show_watch_tool_window"):
            self.show_watch_tool_window()
        self.statusBar().showMessage(f"Added '{name}' to Watch.", 2500)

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
            path = self.tab_files.pop(editor)
            self._unwatch_editor_file(path)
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
            key = self._editor_watch_key(path)
            getattr(self, "_editor_internal_save_paths", set()).add(key)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
            self._watch_editor_file(path)
            QTimer.singleShot(1500, lambda key=key: getattr(self, "_editor_internal_save_paths", set()).discard(key))

            editor.document().setModified(False)
            getattr(self, "_editor_external_change_prompted", set()).discard(key)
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
        from ui.search_dialog import GlobalSearchDialog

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

