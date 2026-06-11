import os
import json
import re

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QTextCursor

from core.clangd_client import ClangdClient, is_cpp_source, uri_to_path


class ClangdIntegrationMixin:
    def setup_clangd_integration(self):
        self.clangd_client = ClangdClient(self)
        self.clangd_client.definition_result.connect(self.on_clangd_definition_result)
        self.clangd_client.semantic_tokens_result.connect(self.on_clangd_semantic_tokens_result)
        self.clangd_client.diagnostics_result.connect(self.on_clangd_diagnostics_result)
        self.clangd_client.completion_result.connect(self.on_clangd_completion_result)
        self.clangd_client.status_message.connect(self.on_clangd_status_message)
        self._clangd_change_timers = {}
        self._clangd_semantic_timers = {}
        self._clangd_completion_timers = {}
        self._clangd_completion_contexts = {}
        self._clangd_pending_completions = {}
        self._clangd_completion_timeout_timers = {}
        self._clangd_pending_definitions = {}
        self._clangd_definition_timers = {}
        self._clangd_compile_files = set()

    def restart_clangd_for_project(self):
        if not hasattr(self, "clangd_client"):
            self.setup_clangd_integration()
        if not getattr(self, "project_dir", ""):
            return False
        started = self.clangd_client.start(self.project_dir, getattr(self, "editor_preferences", None))
        if started:
            self._clangd_compile_files = self._load_clangd_compile_files()
            for editor, path in list(getattr(self, "tab_files", {}).items()):
                self.register_clangd_editor(editor, path)
        return started

    def stop_clangd(self):
        for timer in list(getattr(self, "_clangd_change_timers", {}).values()):
            timer.stop()
        for timer in list(getattr(self, "_clangd_semantic_timers", {}).values()):
            timer.stop()
        for timer in list(getattr(self, "_clangd_completion_timers", {}).values()):
            timer.stop()
        for timer in list(getattr(self, "_clangd_completion_timeout_timers", {}).values()):
            timer.stop()
        for timer in list(getattr(self, "_clangd_definition_timers", {}).values()):
            timer.stop()
        if hasattr(self, "clangd_client"):
            self.clangd_client.stop()

    def register_clangd_editor(self, editor, path):
        if not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return
        if not getattr(editor, "_clangd_text_connected", False):
            editor.textChanged.connect(lambda e=editor: self.on_clangd_editor_text_changed(e))
            editor._clangd_text_connected = True
        if hasattr(editor, "sig_completion_requested") and not getattr(editor, "_clangd_completion_connected", False):
            editor.sig_completion_requested.connect(self.on_editor_completion_requested)
            editor._clangd_completion_connected = True
        version = self.clangd_client.did_open(path, editor.toPlainText())
        if version:
            editor._clangd_version = version
            self.schedule_clangd_semantic_tokens(editor, delay_ms=40)

    def unregister_clangd_editor(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        for timers in (
            getattr(self, "_clangd_change_timers", {}),
            getattr(self, "_clangd_semantic_timers", {}),
            getattr(self, "_clangd_completion_timers", {}),
        ):
            timer = timers.pop(editor, None)
            if timer:
                timer.stop()
        self._clangd_completion_contexts.pop(editor, None)
        if hasattr(editor, "hide_completion_popup"):
            editor.hide_completion_popup()
        if path and hasattr(self, "clangd_client"):
            self.clangd_client.did_close(path)

    def notify_clangd_editor_saved(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if path and hasattr(self, "clangd_client") and is_cpp_source(path):
            self.clangd_client.did_save(path, editor.toPlainText())

    def on_clangd_editor_text_changed(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return
        timer = self._clangd_change_timers.get(editor)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda e=editor: self.flush_clangd_editor_change(e))
            self._clangd_change_timers[editor] = timer
        timer.start(180)

    def flush_clangd_editor_change(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return
        version = self.clangd_client.did_change(path, editor.toPlainText())
        if version:
            editor._clangd_version = version
            self.schedule_clangd_semantic_tokens(editor)

    def schedule_clangd_semantic_tokens(self, editor, delay_ms=120):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return
        timer = self._clangd_semantic_timers.get(editor)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda e=editor: self.request_clangd_semantic_tokens(e))
            self._clangd_semantic_timers[editor] = timer
        timer.start(delay_ms)

    def request_clangd_semantic_tokens(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return
        self.clangd_client.request_semantic_tokens(path)

    def on_editor_completion_requested(self, editor, trigger_character="", manual=False):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            if manual and hasattr(editor, "hide_completion_popup"):
                editor.hide_completion_popup()
            return
        if not self.clangd_client.is_running():
            if manual:
                self.statusBar().showMessage("clangd is not ready for completion.", 2000)
            return
        self._clangd_completion_contexts[editor] = {
            "trigger_character": str(trigger_character or ""),
            "manual": bool(manual),
        }
        if manual:
            self.request_clangd_completion(editor)
            return
        timer = self._clangd_completion_timers.get(editor)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda e=editor: self.request_clangd_completion(e))
            self._clangd_completion_timers[editor] = timer
        trigger_delay = 30 if trigger_character else 140
        timer.start(trigger_delay)

    def request_clangd_completion(self, editor):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return False
        if not self.clangd_client.is_running():
            return False
        if not getattr(editor, "_clangd_text_connected", False):
            self.register_clangd_editor(editor, path)

        self.flush_clangd_editor_change(editor)
        context = self._clangd_completion_contexts.pop(editor, {})
        trigger_character = str(context.get("trigger_character", "") or "")
        manual = bool(context.get("manual", False))
        line, character = self._document_position_to_lsp(editor, editor.textCursor().position())
        trigger_kind = 2 if trigger_character else 1
        request_id = self.clangd_client.request_completion(
            path,
            line,
            character,
            trigger_kind=trigger_kind,
            trigger_character=trigger_character,
        )
        if not request_id:
            if manual:
                self.statusBar().showMessage("Completion is not available yet.", 1600)
            return False
        self._clangd_pending_completions[request_id] = {
            "editor": editor,
            "path": path,
            "version": int(getattr(editor, "_clangd_version", 0) or 0),
            "position": editor.textCursor().position(),
            "manual": manual,
        }
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda request_id=request_id: self.on_clangd_completion_timeout(request_id))
        self._clangd_completion_timeout_timers[request_id] = timer
        timer.start(2000)
        return True

    def on_clangd_completion_timeout(self, request_id):
        timer = self._clangd_completion_timeout_timers.pop(request_id, None)
        if timer:
            timer.deleteLater()
        meta = self._clangd_pending_completions.pop(request_id, {})
        editor = meta.get("editor")
        if editor is not None and hasattr(editor, "hide_completion_popup"):
            editor.hide_completion_popup()
        if meta.get("manual"):
            self.statusBar().showMessage("Completion timed out.", 1800)

    def on_clangd_completion_result(self, payload):
        request_id = payload.get("request_id")
        timer = self._clangd_completion_timeout_timers.pop(request_id, None)
        if timer:
            timer.stop()
            timer.deleteLater()
        meta = self._clangd_pending_completions.pop(request_id, {})
        editor = meta.get("editor")
        path = meta.get("path", "")
        if editor not in getattr(self, "tab_files", {}) or self._norm_path_exact(self.tab_files.get(editor, "")) != self._norm_path_exact(path):
            return
        if abs(editor.textCursor().position() - int(meta.get("position", 0) or 0)) > 80:
            if hasattr(editor, "hide_completion_popup"):
                editor.hide_completion_popup()
            return
        result = payload.get("result")
        if isinstance(result, dict):
            raw_items = result.get("items") or []
        elif isinstance(result, list):
            raw_items = result
        else:
            raw_items = []
        items = self._decode_completion_items(editor, raw_items)
        if not items:
            if hasattr(editor, "hide_completion_popup"):
                editor.hide_completion_popup()
            if meta.get("manual"):
                self.statusBar().showMessage("No completion suggestions.", 1400)
            return
        if hasattr(editor, "show_completion_items"):
            editor.show_completion_items(
                items,
                request_position=int(meta.get("position", editor.textCursor().position()) or 0),
                manual=bool(meta.get("manual", False)),
            )

    def _completion_kind_text(self, kind):
        names = {
            2: "method",
            3: "function",
            4: "ctor",
            5: "field",
            6: "variable",
            7: "class",
            8: "interface",
            9: "module",
            10: "property",
            13: "enum",
            14: "keyword",
            15: "snippet",
            17: "file",
            20: "enum",
            21: "const",
            22: "struct",
            24: "operator",
            25: "type",
        }
        try:
            return names.get(int(kind), "")
        except (TypeError, ValueError):
            return ""

    def _completion_documentation_text(self, documentation):
        if isinstance(documentation, str):
            return documentation.strip()
        if isinstance(documentation, dict):
            return str(documentation.get("value", "") or "").strip()
        return ""

    def _completion_text_from_item(self, item):
        text_edit = item.get("textEdit") if isinstance(item, dict) else None
        if isinstance(text_edit, dict) and "newText" in text_edit:
            return str(text_edit.get("newText") or "").strip()
        return str(item.get("insertText") or item.get("label") or "").strip()

    def _decode_completion_range(self, editor, range_obj):
        if not isinstance(range_obj, dict):
            return None
        start = range_obj.get("start") or {}
        end = range_obj.get("end") or {}
        return (
            self._lsp_line_char_to_offset(editor, start.get("line", 0), start.get("character", 0)),
            self._lsp_line_char_to_offset(editor, end.get("line", 0), end.get("character", 0)),
        )

    def _decode_completion_text_edit(self, editor, text_edit):
        if not isinstance(text_edit, dict):
            return None
        range_obj = text_edit.get("range")
        if not isinstance(range_obj, dict):
            range_obj = text_edit.get("insert") if isinstance(text_edit.get("insert"), dict) else text_edit.get("replace")
        decoded_range = self._decode_completion_range(editor, range_obj)
        if decoded_range is None:
            return None
        start, end = decoded_range
        return {
            "start": start,
            "end": end,
            "text": str(text_edit.get("newText") or "").strip(),
        }

    def _decode_completion_items(self, editor, raw_items):
        decoded = []
        seen = set()
        iterable = raw_items[:300] if isinstance(raw_items, list) else []
        for item in iterable:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            label_details = item.get("labelDetails") or {}
            detail = str(item.get("detail") or "")
            if isinstance(label_details, dict):
                detail = (detail or str(label_details.get("detail") or "")).strip()
            insert_text = self._completion_text_from_item(item)
            text_edit = self._decode_completion_text_edit(editor, item.get("textEdit"))
            additional_text_edits = []
            for edit in item.get("additionalTextEdits") or []:
                decoded_edit = self._decode_completion_text_edit(editor, edit)
                if decoded_edit is not None:
                    additional_text_edits.append(decoded_edit)
            key = (label, insert_text, text_edit["start"] if text_edit else None, text_edit["end"] if text_edit else None)
            if key in seen:
                continue
            seen.add(key)
            decoded.append({
                "label": label,
                "kind": item.get("kind"),
                "kind_text": self._completion_kind_text(item.get("kind")),
                "detail": detail,
                "documentation": self._completion_documentation_text(item.get("documentation")),
                "insert_text": insert_text,
                "new_text": text_edit["text"] if text_edit else insert_text,
                "replace_start": text_edit["start"] if text_edit else None,
                "replace_end": text_edit["end"] if text_edit else None,
                "additional_text_edits": additional_text_edits,
                "sort_text": str(item.get("sortText") or label),
                "filter_text": str(item.get("filterText") or label),
            })
        decoded.sort(key=lambda entry: (entry.get("sort_text", ""), entry.get("label", "")))
        return decoded

    def request_clangd_definition(self, editor, word, origin=None):
        path = getattr(self, "tab_files", {}).get(editor, "")
        if not path or not hasattr(self, "clangd_client") or not is_cpp_source(path):
            return False
        if not self.clangd_client.is_running():
            return False
        if not getattr(editor, "_clangd_text_connected", False):
            self.register_clangd_editor(editor, path)

        position = getattr(editor, "_last_jump_document_position", None)
        if position is None:
            position = editor.textCursor().position()
        line, character = self._document_position_to_lsp(editor, int(position))
        request_id = self.clangd_client.request_definition(path, line, character)
        if not request_id:
            return False
        self._clangd_pending_definitions[request_id] = {
            "origin": origin,
            "word": word,
            "source_path": path,
        }
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda request_id=request_id: self.on_clangd_definition_timeout(request_id))
        self._clangd_definition_timers[request_id] = timer
        timer.start(2500)
        self.statusBar().showMessage("Resolving definition with clangd...", 1200)
        return True

    def on_clangd_definition_result(self, payload):
        request_id = payload.get("request_id")
        timer = self._clangd_definition_timers.pop(request_id, None)
        if timer:
            timer.stop()
            timer.deleteLater()
        meta = self._clangd_pending_definitions.pop(request_id, {})
        target = self._best_lsp_location(payload.get("result"), meta.get("source_path", ""))
        if target:
            path, line, column = target
            opened = self.open_source_location(path, line)
            editor = self.find_open_editor_exact(path) if opened else None
            if editor and column > 0:
                self.set_editor_cursor_location(editor, line, column, center=True)
            origin = meta.get("origin")
            destination = self.current_editor_location() if opened else None
            if opened and origin and not self._locations_equal(origin, destination):
                self.push_navigation_location(origin)
            return

        word = meta.get("word", "")
        if word and self.jump_to_symbol(word):
            origin = meta.get("origin")
            destination = self.current_editor_location()
            if origin and not self._locations_equal(origin, destination):
                self.push_navigation_location(origin)
            return
        if word:
            self.statusBar().showMessage(f"Cannot find source location for '{word}'", 3000)

    def on_clangd_definition_timeout(self, request_id):
        timer = self._clangd_definition_timers.pop(request_id, None)
        if timer:
            timer.deleteLater()
        meta = self._clangd_pending_definitions.pop(request_id, {})
        word = meta.get("word", "")
        if word and self.jump_to_symbol(word):
            origin = meta.get("origin")
            destination = self.current_editor_location()
            if origin and not self._locations_equal(origin, destination):
                self.push_navigation_location(origin)
            self.statusBar().showMessage("clangd timed out; used ELF symbol fallback.", 2000)
            return
        if word:
            self.statusBar().showMessage(f"Cannot find source location for '{word}'", 3000)

    def on_clangd_semantic_tokens_result(self, payload):
        path = os.path.normpath(payload.get("path", ""))
        editor = self.find_open_editor_exact(path) if path else None
        if not editor:
            return
        expected_version = int(payload.get("version", 0) or 0)
        current_version = int(getattr(editor, "_clangd_version", 0) or 0)
        if expected_version and current_version and expected_version != current_version:
            return
        result = payload.get("result") or {}
        data = result.get("data") if isinstance(result, dict) else None
        if not data:
            highlighter = getattr(editor, "highlighter", None)
            if hasattr(highlighter, "clear_semantic_tokens"):
                highlighter.clear_semantic_tokens()
            return
        tokens = self._decode_semantic_tokens(editor, data, payload.get("legend") or {})
        highlighter = getattr(editor, "highlighter", None)
        if hasattr(highlighter, "set_semantic_tokens"):
            highlighter.set_semantic_tokens(tokens)

    def find_open_editor_exact(self, path):
        target = self._norm_path_exact(path)
        if not target:
            return None
        for editor, editor_path in list(getattr(self, "tab_files", {}).items()):
            if self._norm_path_exact(editor_path) == target:
                return editor
        return None

    def on_clangd_status_message(self, message):
        text = str(message or "")
        if not text:
            return
        if "error" in text.lower() or "failed" in text.lower():
            self.append_log(f"<span style='color:#d19a66'>{text}</span><br>")
        self.statusBar().showMessage(text, 2500)
        if text.endswith("Ready."):
            for editor, path in list(getattr(self, "tab_files", {}).items()):
                if is_cpp_source(path):
                    self.schedule_clangd_semantic_tokens(editor, delay_ms=20)

    def on_clangd_preferences_changed(self):
        for editor in list(getattr(self, "tab_files", {}).keys()):
            if hasattr(editor, "clear_diagnostics"):
                editor.clear_diagnostics()
        if getattr(self, "project_dir", ""):
            self.restart_clangd_for_project()

    def on_clangd_diagnostics_result(self, payload):
        path = os.path.normpath(payload.get("path", ""))
        editor = self.find_open_editor_exact(path) if path else None
        if not editor:
            return
        payload_version = int(payload.get("version", 0) or 0)
        current_version = int(getattr(editor, "_clangd_version", 0) or 0)
        if payload_version and current_version and payload_version < current_version:
            return
        preferences = getattr(self, "editor_preferences", None)
        if preferences is not None and not bool(getattr(preferences, "diagnostics_enabled", True)):
            if hasattr(editor, "clear_diagnostics"):
                editor.clear_diagnostics()
            return
        ranges = self._decode_lsp_diagnostics(editor, payload.get("diagnostics") or [])
        if hasattr(editor, "set_diagnostic_ranges"):
            editor.set_diagnostic_ranges(ranges)

    def _document_position_to_lsp(self, editor, position):
        cursor = QTextCursor(editor.document())
        position = max(0, min(int(position), len(editor.toPlainText())))
        cursor.setPosition(position)
        block = cursor.block()
        line = block.blockNumber()
        column = position - block.position()
        prefix = block.text()[:column]
        character = len(prefix.encode("utf-16-le")) // 2
        return line, character

    def _utf16_to_python_index(self, text, utf16_units):
        units = max(0, int(utf16_units or 0))
        consumed = 0
        for index, char in enumerate(text):
            width = 2 if ord(char) > 0xFFFF else 1
            if consumed + width > units:
                return index
            consumed += width
        return len(text)

    def _lsp_line_char_to_offset(self, editor, line, character):
        block = editor.document().findBlockByLineNumber(max(0, int(line or 0)))
        if not block.isValid():
            return 0
        column = self._utf16_to_python_index(block.text(), int(character or 0))
        return block.position() + column

    def _expand_diagnostic_to_visible_range(self, editor, start_pos, end_pos):
        text = editor.toPlainText()
        text_len = len(text)
        if text_len <= 0:
            return 0, 1
        start = max(0, min(int(start_pos or 0), text_len))
        end = max(start, min(int(end_pos or start), text_len))
        if end > start and text[start:end].strip():
            return start, end - start

        search_from = min(start, text_len - 1)
        index = search_from
        while index >= 0 and text[index].isspace():
            index -= 1
        if index < 0:
            index = search_from
            while index < text_len and text[index].isspace():
                index += 1
        if index < 0 or index >= text_len:
            return max(0, min(start, text_len - 1)), 1

        if re.match(r"[A-Za-z0-9_]", text[index]):
            token_start = index
            token_end = index + 1
            while token_start > 0 and re.match(r"[A-Za-z0-9_]", text[token_start - 1]):
                token_start -= 1
            while token_end < text_len and re.match(r"[A-Za-z0-9_]", text[token_end]):
                token_end += 1
            return token_start, max(1, token_end - token_start)
        return index, 1

    def _decode_lsp_diagnostics(self, editor, diagnostics):
        decoded = []
        for diagnostic in diagnostics[:1000]:
            range_obj = diagnostic.get("range") or {}
            start = range_obj.get("start") or {}
            end = range_obj.get("end") or {}
            code = diagnostic.get("code", "")
            if isinstance(code, dict):
                code = code.get("value", "") or code.get("target", "")
            start_pos = self._lsp_line_char_to_offset(
                editor, start.get("line", 0), start.get("character", 0)
            )
            end_pos = self._lsp_line_char_to_offset(
                editor, end.get("line", 0), end.get("character", 0)
            )
            visible_start, visible_length = self._expand_diagnostic_to_visible_range(editor, start_pos, end_pos)
            decoded.append({
                "start": visible_start,
                "length": visible_length,
                "lsp_start": start_pos,
                "lsp_length": max(0, end_pos - start_pos),
                "severity": int(diagnostic.get("severity", 3) or 3),
                "message": str(diagnostic.get("message", "") or ""),
                "source": str(diagnostic.get("source", "") or ""),
                "code": str(code or ""),
            })
        return decoded

    def _decode_semantic_tokens(self, editor, data, legend):
        token_types = list((legend or {}).get("tokenTypes") or [])
        if not token_types:
            return []
        lines = editor.toPlainText().split("\n")
        decoded = []
        line = 0
        start = 0
        for index in range(0, min(len(data), 100000), 5):
            try:
                delta_line, delta_start, length, token_type_index, _mods = data[index:index + 5]
            except ValueError:
                break
            line += int(delta_line)
            start = int(delta_start) if int(delta_line) else start + int(delta_start)
            if not (0 <= int(token_type_index) < len(token_types)):
                continue
            if not (0 <= line < len(lines)):
                continue
            text = lines[line]
            py_start = self._utf16_to_python_index(text, start)
            py_end = self._utf16_to_python_index(text, start + int(length))
            if py_end <= py_start:
                continue
            decoded.append({
                "line": line,
                "start": py_start,
                "length": py_end - py_start,
                "type": token_types[int(token_type_index)],
            })
        return decoded

    def _norm_path_exact(self, path):
        if not path:
            return ""
        try:
            return os.path.normcase(os.path.abspath(os.path.normpath(str(path))))
        except Exception:
            return os.path.normcase(os.path.normpath(str(path)))

    def _load_clangd_compile_files(self):
        project_dir = getattr(self, "project_dir", "")
        if not project_dir:
            return set()
        candidates = [
            os.path.join(project_dir, "build", "compile_commands.json"),
            os.path.join(project_dir, "cmake-build-debug-stm32", "compile_commands.json"),
        ]
        paths = set()
        for candidate in candidates:
            if not os.path.exists(candidate):
                continue
            try:
                with open(candidate, "r", encoding="utf-8", errors="replace") as handle:
                    entries = json.load(handle)
            except Exception:
                continue
            for entry in entries if isinstance(entries, list) else []:
                file_path = entry.get("file") if isinstance(entry, dict) else ""
                if file_path:
                    paths.add(self._norm_path_exact(file_path))
        return paths

    def _parse_lsp_location(self, location):
        if not isinstance(location, dict):
            return None
        if "targetUri" in location:
            uri = location.get("targetUri", "")
            range_obj = location.get("targetSelectionRange") or location.get("targetRange") or {}
        else:
            uri = location.get("uri", "")
            range_obj = location.get("range") or {}
        path = uri_to_path(uri)
        start = (range_obj.get("start") or {}) if isinstance(range_obj, dict) else {}
        line = int(start.get("line", 0) or 0) + 1
        column = int(start.get("character", 0) or 0)
        if not path:
            return None
        return os.path.normpath(path), line, column

    def _lsp_location_score(self, parsed, source_path):
        path, _line, _column = parsed
        score = 0
        norm = self._norm_path_exact(path)
        source_norm = self._norm_path_exact(source_path)
        project_norm = self._norm_path_exact(getattr(self, "project_dir", ""))
        lowered = norm.replace("\\", "/").lower()

        if norm == source_norm:
            score += 10000
        if os.path.exists(path):
            score += 500
        if norm in getattr(self, "_clangd_compile_files", set()):
            score += 300
        if project_norm and (norm == project_norm or norm.startswith(project_norm + os.sep)):
            score += 200
        if "/core/src/" in lowered or "/core/inc/" in lowered:
            score += 80
        if "/build/" in lowered or "/cmake-build-" in lowered:
            score -= 400
        if "/drivers/cmsis/dsp/dsp_lib_testsuite/" in lowered:
            score -= 300
        return score

    def _best_lsp_location(self, result, source_path=""):
        if not result:
            return None
        locations = result if isinstance(result, list) else [result]
        parsed_locations = [
            parsed for parsed in (self._parse_lsp_location(location) for location in locations)
            if parsed is not None
        ]
        if not parsed_locations:
            return None
        return max(
            parsed_locations,
            key=lambda parsed: self._lsp_location_score(parsed, source_path),
        )
