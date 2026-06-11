import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import unquote, urlparse

from PyQt6.QtCore import QObject, pyqtSignal

from core.process_utils import hidden_subprocess_kwargs
from core.runtime_paths import get_app_root_dir, get_source_root_dir


CPP_EXTENSIONS = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".ipp"}


def is_cpp_source(path):
    return os.path.splitext(str(path or ""))[1].lower() in CPP_EXTENSIONS


def language_id_for_path(path):
    ext = os.path.splitext(str(path or ""))[1].lower()
    if ext == ".c":
        return "c"
    return "cpp"


def path_to_uri(path):
    return Path(os.path.normpath(path)).resolve().as_uri()


def uri_to_path(uri):
    parsed = urlparse(uri or "")
    if parsed.scheme != "file":
        return ""
    path = unquote(parsed.path or "")
    if os.name == "nt" and path.startswith("/") and len(path) > 2 and path[2] == ":":
        path = path[1:]
    return os.path.normpath(path)


def find_bundled_clangd():
    exe_name = "clangd.exe" if os.name == "nt" else "clangd"
    candidates = [
        get_app_root_dir() / "tools" / "clangd" / "bin" / exe_name,
        get_source_root_dir() / "tools" / "clangd" / "bin" / exe_name,
        get_source_root_dir().parent / "tools" / "clangd" / "bin" / exe_name,
        get_app_root_dir().parent / "tools" / "clangd" / "bin" / exe_name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return shutil.which("clangd") or ""


def find_compile_commands_dir(project_dir):
    project = Path(os.path.normpath(str(project_dir or "")))
    if not project.is_dir():
        return ""
    candidates = [
        project / "build" / "compile_commands.json",
        project / "cmake-build-debug-stm32" / "compile_commands.json",
    ]
    for child in project.iterdir():
        if child.is_dir() and (
            child.name.lower().startswith("cmake-build")
            or child.name.lower().startswith("build")
        ):
            candidates.append(child / "compile_commands.json")
    existing = [candidate for candidate in candidates if candidate.exists()]
    if not existing:
        return ""
    latest = max(existing, key=lambda path: path.stat().st_mtime)
    return str(latest.parent)


def _clang_arg_path(path):
    return os.path.normpath(str(path)).replace("\\", "/")


def _first_command_token(command):
    text = str(command or "").strip()
    if not text:
        return ""
    quote = text[0] if text[0] in {"'", '"'} else ""
    if quote:
        end = text.find(quote, 1)
        return text[1:end] if end > 1 else text.strip(quote)
    return text.split(maxsplit=1)[0]


def _compiler_from_compile_entry(entry):
    if not isinstance(entry, dict):
        return ""
    arguments = entry.get("arguments")
    if isinstance(arguments, list) and arguments:
        compiler = str(arguments[0] or "").strip()
    else:
        compiler = _first_command_token(entry.get("command", ""))
    compiler = compiler.strip('"\'')
    if not compiler:
        return ""
    name = os.path.basename(compiler).lower()
    if not any(token in name for token in ("gcc", "g++", "clang", "clang++")):
        return ""
    return os.path.normpath(compiler)


def _compile_database_compilers(compile_commands_dir):
    path = os.path.join(str(compile_commands_dir or ""), "compile_commands.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            entries = json.load(handle)
    except Exception:
        return []
    compilers = []
    seen = set()
    for entry in entries if isinstance(entries, list) else []:
        compiler = _compiler_from_compile_entry(entry)
        if not compiler:
            continue
        key = os.path.normcase(os.path.abspath(compiler))
        if key in seen:
            continue
        seen.add(key)
        if os.path.exists(compiler):
            compilers.append(compiler)
    return compilers


def _bundled_arm_compilers():
    exe_names = ["arm-none-eabi-g++.exe", "arm-none-eabi-gcc.exe"] if os.name == "nt" else [
        "arm-none-eabi-g++", "arm-none-eabi-gcc"
    ]
    roots = [
        get_app_root_dir() / "tools" / "gcc-arm-none-eabi" / "bin",
        get_source_root_dir() / "tools" / "gcc-arm-none-eabi" / "bin",
        get_source_root_dir().parent / "tools" / "gcc-arm-none-eabi" / "bin",
        get_app_root_dir().parent / "tools" / "gcc-arm-none-eabi" / "bin",
    ]
    compilers = []
    for root in roots:
        for name in exe_names:
            candidate = root / name
            if candidate.exists():
                compilers.append(str(candidate))
    return compilers


def find_clangd_query_drivers(compile_commands_dir=""):
    drivers = []
    seen = set()
    for compiler in [*_compile_database_compilers(compile_commands_dir), *_bundled_arm_compilers()]:
        key = os.path.normcase(os.path.abspath(compiler))
        if key in seen:
            continue
        seen.add(key)
        drivers.append(_clang_arg_path(compiler))
    return drivers


def _split_checks(checks):
    return [part.strip() for part in str(checks or "").split(",") if part.strip()]


def _write_clangd_user_config(preferences):
    profile_root = get_app_root_dir() / "user_configs" / ".clangd_profile"
    local_app_data = profile_root / "AppData" / "Local"
    config_dir = local_app_data / "clangd"
    config_dir.mkdir(parents=True, exist_ok=True)
    checks = _split_checks(getattr(preferences, "clang_tidy_checks", "") if preferences else "")

    lines = ["Diagnostics:", "  ClangTidy:"]
    if checks:
        lines.append("    Add:")
        for check in checks:
            escaped = check.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'      - "{escaped}"')
    config_path = config_dir / "config.yaml"
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(profile_root), str(local_app_data)


class ClangdClient(QObject):
    definition_result = pyqtSignal(dict)
    semantic_tokens_result = pyqtSignal(dict)
    diagnostics_result = pyqtSignal(dict)
    completion_result = pyqtSignal(dict)
    status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.project_dir = ""
        self.executable = ""
        self._seq = 0
        self._lock = threading.Lock()
        self._pending = {}
        self._open_docs = {}
        self._sent_open_paths = set()
        self._running = False
        self._initialized = False
        self._semantic_legend = {"tokenTypes": [], "tokenModifiers": []}

    def is_running(self):
        return bool(self.process and self.process.poll() is None)

    def start(self, project_dir, preferences=None):
        project_dir = os.path.normpath(str(project_dir or "").strip())
        if not project_dir or not os.path.isdir(project_dir):
            return False

        self.stop()
        exe = find_bundled_clangd()
        if not exe:
            self.status_message.emit("[clangd] clangd.exe not found.")
            return False

        compile_commands_dir = find_compile_commands_dir(project_dir)
        query_drivers = find_clangd_query_drivers(compile_commands_dir)
        args = [
            exe,
            "--background-index",
            "--enable-config",
            "--log=error",
        ]
        if bool(getattr(preferences, "clang_tidy_enabled", False)):
            args.append("--clang-tidy")
        else:
            args.append("--clang-tidy=false")
        if compile_commands_dir:
            args.append(f"--compile-commands-dir={compile_commands_dir}")
        if query_drivers:
            args.append(f"--query-driver={','.join(query_drivers)}")

        try:
            env = os.environ.copy()
            if bool(getattr(preferences, "clang_tidy_enabled", False)):
                user_profile, local_app_data = _write_clangd_user_config(preferences)
                env["USERPROFILE"] = user_profile
                env["LOCALAPPDATA"] = local_app_data
            self.process = subprocess.Popen(
                args,
                cwd=project_dir,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **hidden_subprocess_kwargs(hidden_console=True),
            )
        except Exception as exc:
            self.process = None
            self.status_message.emit(f"[clangd] Failed to start clangd: {exc}")
            return False

        self.project_dir = project_dir
        self.executable = exe
        self._running = True
        self._initialized = False
        self._pending.clear()
        self._open_docs.clear()
        self._sent_open_paths.clear()
        self._semantic_legend = {"tokenTypes": [], "tokenModifiers": []}

        threading.Thread(target=self._stdout_loop, name="clangd-stdout", daemon=True).start()
        threading.Thread(target=self._stderr_loop, name="clangd-stderr", daemon=True).start()
        self._request_initialize()
        self.status_message.emit(f"[clangd] Started {os.path.basename(exe)}.")
        if compile_commands_dir:
            self.status_message.emit(f"[clangd] compile_commands: {compile_commands_dir}")
        return True

    def stop(self):
        self._running = False
        process = self.process
        self.process = None
        self._initialized = False
        self._pending.clear()
        self._open_docs.clear()
        self._sent_open_paths.clear()
        if not process:
            return
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()
        except Exception:
            pass

    def _request_initialize(self):
        token_types = [
            "namespace", "type", "class", "enum", "interface", "struct",
            "typeParameter", "parameter", "variable", "property", "enumMember",
            "event", "function", "method", "macro", "keyword", "modifier",
            "comment", "string", "number", "regexp", "operator",
        ]
        token_modifiers = [
            "declaration", "definition", "readonly", "static", "deprecated",
            "abstract", "async", "modification", "documentation", "defaultLibrary",
        ]
        params = {
            "processId": None,
            "rootUri": path_to_uri(self.project_dir),
            "capabilities": {
                "textDocument": {
                    "completion": {
                        "dynamicRegistration": False,
                        "completionItem": {
                            "snippetSupport": False,
                            "commitCharactersSupport": True,
                            "documentationFormat": ["markdown", "plaintext"],
                            "deprecatedSupport": True,
                            "preselectSupport": True,
                            "insertReplaceSupport": True,
                            "labelDetailsSupport": True,
                        },
                        "contextSupport": True,
                    },
                    "definition": {"dynamicRegistration": False},
                    "semanticTokens": {
                        "dynamicRegistration": False,
                        "requests": {"range": False, "full": True},
                        "tokenTypes": token_types,
                        "tokenModifiers": token_modifiers,
                        "formats": ["relative"],
                    },
                    "synchronization": {"didSave": True},
                    "publishDiagnostics": {"relatedInformation": True},
                },
                "workspace": {"configuration": False},
            },
        }
        self._send_request("initialize", params, {"kind": "initialize"})

    def did_open(self, path, text):
        path = os.path.normpath(path)
        if not self.is_running() or not is_cpp_source(path):
            return 0
        doc = {
            "uri": path_to_uri(path),
            "languageId": language_id_for_path(path),
            "version": 1,
            "text": text or "",
        }
        self._open_docs[path] = doc
        if self._initialized:
            self._send_did_open(path, doc)
        return doc["version"]

    def did_change(self, path, text):
        path = os.path.normpath(path)
        if not self.is_running() or not is_cpp_source(path):
            return 0
        doc = self._open_docs.get(path)
        if not doc:
            return self.did_open(path, text)
        doc["version"] = int(doc.get("version", 0)) + 1
        doc["text"] = text or ""
        if not self._initialized:
            return doc["version"]
        if path not in self._sent_open_paths:
            self._send_did_open(path, doc)
            return doc["version"]
        self._send_notification(
            "textDocument/didChange",
            {
                "textDocument": {"uri": doc["uri"], "version": doc["version"]},
                "contentChanges": [{"text": doc["text"]}],
            },
        )
        return doc["version"]

    def did_save(self, path, text):
        path = os.path.normpath(path)
        doc = self._open_docs.get(path)
        if not doc or not self._initialized or path not in self._sent_open_paths:
            return
        self._send_notification(
            "textDocument/didSave",
            {"textDocument": {"uri": doc["uri"]}, "text": text or ""},
        )

    def did_close(self, path):
        path = os.path.normpath(path)
        doc = self._open_docs.pop(path, None)
        if not doc:
            return
        if self._initialized and path in self._sent_open_paths:
            self._send_notification("textDocument/didClose", {"textDocument": {"uri": doc["uri"]}})
        self._sent_open_paths.discard(path)

    def request_definition(self, path, line, character):
        path = os.path.normpath(path)
        if not self._initialized or path not in self._open_docs:
            return None
        return self._send_request(
            "textDocument/definition",
            {
                "textDocument": {"uri": self._open_docs[path]["uri"]},
                "position": {"line": int(line), "character": int(character)},
            },
            {"kind": "definition", "path": path},
        )

    def request_completion(self, path, line, character, trigger_kind=1, trigger_character=""):
        path = os.path.normpath(path)
        if not self._initialized or path not in self._open_docs:
            return None
        doc = self._open_docs[path]
        context = {"triggerKind": int(trigger_kind or 1)}
        if trigger_character:
            context["triggerCharacter"] = str(trigger_character)
        return self._send_request(
            "textDocument/completion",
            {
                "textDocument": {"uri": doc["uri"]},
                "position": {"line": int(line), "character": int(character)},
                "context": context,
            },
            {
                "kind": "completion",
                "path": path,
                "version": doc.get("version", 0),
                "line": int(line),
                "character": int(character),
            },
        )

    def request_semantic_tokens(self, path):
        path = os.path.normpath(path)
        if not self._initialized or path not in self._open_docs:
            return None
        if not self._semantic_legend.get("tokenTypes"):
            return None
        doc = self._open_docs[path]
        return self._send_request(
            "textDocument/semanticTokens/full",
            {"textDocument": {"uri": doc["uri"]}},
            {"kind": "semanticTokens", "path": path, "version": doc.get("version", 0)},
        )

    def _send_did_open(self, path, doc):
        self._send_notification(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": doc["uri"],
                    "languageId": doc["languageId"],
                    "version": doc["version"],
                    "text": doc["text"],
                }
            },
        )
        self._sent_open_paths.add(path)

    def _send_request(self, method, params, meta=None):
        with self._lock:
            self._seq += 1
            request_id = self._seq
            self._pending[request_id] = meta or {}
            payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            if not self._write_payload(payload):
                self._pending.pop(request_id, None)
                return None
            return request_id

    def _send_notification(self, method, params):
        with self._lock:
            return self._write_payload({"jsonrpc": "2.0", "method": method, "params": params})

    def _write_payload(self, payload):
        if not self.is_running() or not self.process.stdin:
            return False
        try:
            body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
            self.process.stdin.write(header + body)
            self.process.stdin.flush()
            return True
        except Exception:
            return False

    def _stdout_loop(self):
        while self._running and self.process and self.process.stdout:
            try:
                message = self._read_message()
            except Exception as exc:
                if self._running:
                    self.status_message.emit(f"[clangd] LSP read failed: {exc}")
                break
            if not message:
                break
            self._handle_message(message)
        self._running = False

    def _stderr_loop(self):
        process = self.process
        if not process or not process.stderr:
            return
        while self._running:
            try:
                line = process.stderr.readline()
            except Exception:
                break
            if not line:
                break
            text = line.decode("utf-8", errors="replace").strip()
            if text and "error" in text.lower():
                self.status_message.emit(f"[clangd] {text}")

    def _read_message(self):
        stdout = self.process.stdout
        headers = {}
        while True:
            line = stdout.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                break
            key, _, value = line.decode("ascii", errors="replace").partition(":")
            headers[key.lower()] = value.strip()
        length = int(headers.get("content-length", "0"))
        if length <= 0:
            return None
        body = stdout.read(length)
        if not body:
            return None
        return json.loads(body.decode("utf-8", errors="replace"))

    def _handle_message(self, message):
        method = message.get("method")
        if method == "textDocument/publishDiagnostics":
            self._handle_publish_diagnostics(message.get("params") or {})
            return

        request_id = message.get("id")
        if request_id is None:
            return
        if "method" in message and request_id not in self._pending:
            self._respond_to_server_request(request_id, message.get("method"))
            return
        meta = self._pending.pop(request_id, {})
        kind = meta.get("kind")
        if kind == "initialize":
            self._handle_initialize_result(message.get("result") or {})
        elif kind == "definition":
            self.definition_result.emit({
                "request_id": request_id,
                "path": meta.get("path", ""),
                "result": message.get("result"),
                "error": message.get("error"),
            })
        elif kind == "semanticTokens":
            self.semantic_tokens_result.emit({
                "request_id": request_id,
                "path": meta.get("path", ""),
                "version": meta.get("version", 0),
                "result": message.get("result"),
                "legend": self._semantic_legend,
                "error": message.get("error"),
            })
        elif kind == "completion":
            self.completion_result.emit({
                "request_id": request_id,
                "path": meta.get("path", ""),
                "version": meta.get("version", 0),
                "line": meta.get("line", 0),
                "character": meta.get("character", 0),
                "result": message.get("result"),
                "error": message.get("error"),
            })

    def _handle_initialize_result(self, result):
        capabilities = result.get("capabilities") or {}
        provider = capabilities.get("semanticTokensProvider") or {}
        legend = provider.get("legend") or {}
        if legend.get("tokenTypes"):
            self._semantic_legend = {
                "tokenTypes": list(legend.get("tokenTypes") or []),
                "tokenModifiers": list(legend.get("tokenModifiers") or []),
            }
        self._initialized = True
        self._send_notification("initialized", {})
        for path, doc in list(self._open_docs.items()):
            self._send_did_open(path, doc)
        self.status_message.emit("[clangd] Ready.")

    def _respond_to_server_request(self, request_id, method):
        if method == "workspace/configuration":
            result = []
        else:
            result = None
        with self._lock:
            self._write_payload({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _handle_publish_diagnostics(self, params):
        path = uri_to_path(params.get("uri", ""))
        self.diagnostics_result.emit({
            "path": path,
            "version": params.get("version"),
            "diagnostics": params.get("diagnostics") or [],
        })
