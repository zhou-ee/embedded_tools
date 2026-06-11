import re

from core.types import SymbolInfo


SCOPED_SYMBOL_RE = re.compile(r"^(?:::)?[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*$")
IDENTIFIER_RE = re.compile(r"^[A-Za-z_]\w*$")
ALLOWED_EXPRESSION_RE = re.compile(r"^[\w\s:.\+\-*/%&|^!~=?(),\[\]'\"$<>]+$")
ADDRESS_RE = re.compile(r"^(?:0[xX][0-9a-fA-F]+|\d+)$")
TYPE_AT_ADDRESS_RE = re.compile(r"^(.+?)\s*@\s*(.+)$")
ADDRESS_COLON_TYPE_RE = re.compile(r"^((?:0[xX][0-9a-fA-F]+|\d+))\s*:\s*(.+)$")

ADDRESS_TYPE_ALIASES = {
    "u8": ("uint8_t", 1),
    "uint8": ("uint8_t", 1),
    "uint8_t": ("uint8_t", 1),
    "unsigned char": ("uint8_t", 1),
    "byte": ("uint8_t", 1),
    "i8": ("int8_t", 1),
    "int8": ("int8_t", 1),
    "int8_t": ("int8_t", 1),
    "char": ("int8_t", 1),
    "u16": ("uint16_t", 2),
    "uint16": ("uint16_t", 2),
    "uint16_t": ("uint16_t", 2),
    "unsigned short": ("uint16_t", 2),
    "i16": ("int16_t", 2),
    "int16": ("int16_t", 2),
    "int16_t": ("int16_t", 2),
    "short": ("int16_t", 2),
    "u32": ("uint32_t", 4),
    "uint32": ("uint32_t", 4),
    "uint32_t": ("uint32_t", 4),
    "unsigned int": ("uint32_t", 4),
    "unsigned long": ("uint32_t", 4),
    "i32": ("int32_t", 4),
    "int32": ("int32_t", 4),
    "int32_t": ("int32_t", 4),
    "int": ("int32_t", 4),
    "long": ("int32_t", 4),
    "u64": ("uint64_t", 8),
    "uint64": ("uint64_t", 8),
    "uint64_t": ("uint64_t", 8),
    "unsigned long long": ("uint64_t", 8),
    "i64": ("int64_t", 8),
    "int64": ("int64_t", 8),
    "int64_t": ("int64_t", 8),
    "long long": ("int64_t", 8),
    "f32": ("float", 4),
    "float": ("float", 4),
    "f64": ("double", 8),
    "double": ("double", 8),
    "bool": ("bool", 1),
    "boolean": ("bool", 1),
    "ptr": ("uint32_t*", 4),
    "pointer": ("uint32_t*", 4),
    "void*": ("void*", 4),
}


def normalize_watch_expression(expression):
    return " ".join(str(expression or "").strip().split())


def is_scoped_symbol_name(expression):
    return bool(SCOPED_SYMBOL_RE.fullmatch(str(expression or "").strip()))


def _parse_watch_address_value(text):
    value = str(text or "").strip()
    if not value:
        return None, "Address is empty."
    if not ADDRESS_RE.fullmatch(value):
        return None, f"Invalid address '{value}'. Use 0x20000000 or a decimal address."
    try:
        addr = int(value, 0)
    except ValueError:
        return None, f"Invalid address '{value}'."
    if addr <= 0 or addr > 0xFFFFFFFF:
        return None, "Address must be in the range 0x00000001..0xFFFFFFFF."
    return addr, ""


def _normalize_address_type(type_name):
    raw = str(type_name or "").strip()
    if not raw:
        return "", 0
    compact = re.sub(r"\s+", " ", raw.replace(" *", "*").replace("* ", "*")).strip()
    key = compact.lower()
    if key in ADDRESS_TYPE_ALIASES:
        return ADDRESS_TYPE_ALIASES[key]
    if key.endswith("*") and re.fullmatch(r"[a-z_]\w*(?:::[a-z_]\w*)?\*", key):
        return compact, 4
    return "", 0


def _format_inferred_address_name(source_name, addr):
    return f"{source_name} @ 0x{int(addr):08X}"


def _copy_address_symbol(symbol, name, addr, root=None, source_name="", inferred=False):
    copied = SymbolInfo(
        name=name,
        addr=addr,
        size=int(getattr(symbol, "size", 0) or 0),
        type_name=str(getattr(symbol, "type_name", "") or "unknown"),
        members=list(getattr(symbol, "members", []) or []),
        is_pointer=bool(getattr(symbol, "is_pointer", False)),
        pointed_size=int(getattr(symbol, "pointed_size", 0) or 0),
        enum_map=dict(getattr(symbol, "enum_map", {}) or {}),
        source_file=str(getattr(root or symbol, "source_file", "") or ""),
        source_line=int(getattr(root or symbol, "source_line", 0) or 0),
        auto_refresh=True,
        watch_kind="memory",
        watch_address_source=str(source_name or ""),
        watch_address_inferred=bool(inferred),
    )
    return copied


def _address_candidate_key(candidate):
    priority, name, symbol, abs_addr, root = candidate
    size = int(getattr(symbol, "size", 0) or 0)
    has_members = bool(getattr(symbol, "members", []) or [])
    return priority, has_members, -size, len(str(name or "")), str(name or "")


def _candidate_to_symbol(candidate, addr):
    _, name, symbol, abs_addr, root = candidate
    return _copy_address_symbol(
        symbol,
        _format_inferred_address_name(name, addr),
        abs_addr,
        root,
        source_name=name,
        inferred=True,
    )


class WatchAddressIndex:
    def __init__(self, entries=None):
        self._entries = dict(entries or {})

    def __len__(self):
        return len(self._entries)

    def infer(self, addr):
        try:
            addr = int(addr)
        except (TypeError, ValueError):
            return None
        candidate = self._entries.get(addr)
        if candidate is None:
            return None
        return _candidate_to_symbol(candidate, addr)


def build_watch_address_index(symbol_lookup):
    lookup = symbol_lookup or {}
    if isinstance(lookup, WatchAddressIndex):
        return lookup

    best_by_addr = {}
    seen = set()

    def add_candidate(priority, name, symbol, abs_addr, root=None):
        if not name or symbol is None:
            return
        try:
            abs_addr = int(abs_addr)
        except (TypeError, ValueError):
            return
        if abs_addr <= 0:
            return
        key = (name, abs_addr)
        if key in seen:
            return
        seen.add(key)
        candidate = (priority, name, symbol, abs_addr, root)
        current = best_by_addr.get(abs_addr)
        if current is None or _address_candidate_key(candidate) < _address_candidate_key(current):
            best_by_addr[abs_addr] = candidate

    def walk_members(root_name, root_symbol, members, base_addr, prefix):
        for member in members or []:
            member_name = str(getattr(member, "name", "") or "")
            if not member_name:
                continue
            member_addr = int(base_addr) + int(getattr(member, "offset", 0) or 0)
            full_name = f"{prefix}.{member_name}" if prefix else f"{root_name}.{member_name}"
            add_candidate(2, full_name, member, member_addr, root_symbol)
            walk_members(
                root_name,
                root_symbol,
                getattr(member, "members", []) or [],
                member_addr,
                full_name,
            )

    for root_name, root_symbol in lookup.items():
        root_name = str(root_name or "")
        if not root_name or root_symbol is None:
            continue
        try:
            root_addr = int(getattr(root_symbol, "addr", 0) or 0)
        except (TypeError, ValueError):
            continue
        root_members = getattr(root_symbol, "members", []) or []
        add_candidate(0, root_name, root_symbol, root_addr, root_symbol)
        walk_members(root_name, root_symbol, root_members, root_addr, root_name)

    return WatchAddressIndex(best_by_addr)


def infer_watch_symbol_at_address(addr, symbol_lookup):
    lookup = symbol_lookup or {}
    if not lookup:
        return None
    index = build_watch_address_index(lookup)
    return index.infer(addr)


def parse_watch_address_expression(expression, symbol_lookup=None):
    expr = normalize_watch_expression(expression)
    if not expr:
        return None, ""

    type_name = "uint32_t"
    size = 4
    address_text = ""
    display = expr
    explicit_type = False

    match = ADDRESS_COLON_TYPE_RE.fullmatch(expr)
    if match:
        address_text = match.group(1).strip()
        parsed_type, parsed_size = _normalize_address_type(match.group(2))
        if not parsed_type:
            return None, f"Unsupported address Watch type '{match.group(2).strip()}'."
        type_name, size = parsed_type, parsed_size
        display = f"{type_name}@{address_text}"
        explicit_type = True
    else:
        match = TYPE_AT_ADDRESS_RE.fullmatch(expr)
        if match:
            parsed_type, parsed_size = _normalize_address_type(match.group(1))
            if not parsed_type:
                return None, f"Unsupported address Watch type '{match.group(1).strip()}'."
            type_name, size = parsed_type, parsed_size
            address_text = match.group(2).strip()
            display = f"{type_name}@{address_text}"
            explicit_type = True
        elif ADDRESS_RE.fullmatch(expr):
            address_text = expr
        elif expr.startswith(("0x", "0X")) or "@" in expr:
            return None, f"Invalid address Watch expression '{expr}'."
        else:
            return None, ""

    addr, error = _parse_watch_address_value(address_text)
    if error:
        return None, error
    if not explicit_type:
        inferred = infer_watch_symbol_at_address(addr, symbol_lookup)
        if inferred is not None:
            return inferred, ""
    return SymbolInfo(
        name=display,
        addr=addr,
        size=size,
        type_name=type_name,
        is_pointer="*" in type_name,
        auto_refresh=True,
        watch_kind="memory",
    ), ""


def resolve_watch_member_expression(expression, symbol_lookup):
    expr = normalize_watch_expression(expression)
    lookup = symbol_lookup or {}
    if not expr or not lookup:
        return None, ""
    if any(ch.isspace() for ch in expr):
        return None, ""
    if any(token in expr for token in ("->", "[", "]", "(", ")", "*", "&", "+", "-", "/", "%", "<", ">", "!", "~", "|", "^", "?", "=")):
        return None, ""
    if "." not in expr:
        return None, ""

    root_name = ""
    for name in lookup:
        name = str(name or "")
        if name and expr.startswith(f"{name}.") and len(name) > len(root_name):
            root_name = name
    if not root_name:
        return None, ""

    root = lookup.get(root_name)
    if root is None:
        return None, ""

    parts = expr[len(root_name) + 1:].split(".")
    if not parts or any(not IDENTIFIER_RE.fullmatch(part or "") for part in parts):
        return None, "Member expression contains an invalid member name."

    addr = int(getattr(root, "addr", 0) or 0)
    current = root
    for part in parts:
        members = getattr(current, "members", []) or []
        member = next((m for m in members if getattr(m, "name", "") == part), None)
        if member is None:
            type_name = str(getattr(current, "type_name", "") or getattr(root, "type_name", "") or root_name)
            return None, f"Member '{part}' was not found in '{type_name}'."
        addr += int(getattr(member, "offset", 0) or 0)
        current = member

    if addr <= 0:
        return None, "Member expression does not resolve to a readable memory address."

    return SymbolInfo(
        name=expr,
        addr=addr,
        size=int(getattr(current, "size", 0) or 0),
        type_name=str(getattr(current, "type_name", "") or "unknown"),
        members=list(getattr(current, "members", []) or []),
        is_pointer=bool(getattr(current, "is_pointer", False)),
        pointed_size=int(getattr(current, "pointed_size", 0) or 0),
        enum_map=dict(getattr(current, "enum_map", {}) or {}),
        source_file=str(getattr(root, "source_file", "") or ""),
        source_line=int(getattr(root, "source_line", 0) or 0),
        auto_refresh=True,
    ), ""


def _without_quoted_strings(text):
    out = []
    quote = ""
    escaped = False
    for ch in text:
        if escaped:
            out.append(" ")
            escaped = False
            continue
        if ch == "\\" and quote:
            out.append(" ")
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = ""
            out.append(" ")
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
            continue
        out.append(ch)
    return "".join(out), quote


def _has_assignment_operator(text):
    for i, ch in enumerate(text):
        if ch != "=":
            continue
        prev_ch = text[i - 1] if i > 0 else ""
        next_ch = text[i + 1] if i + 1 < len(text) else ""
        if prev_ch in ("=", "!", "<", ">") or next_ch == "=":
            continue
        return True
    return False


def _has_disallowed_function_call(text):
    for match in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", text):
        if match.group(1) not in {"sizeof"}:
            return True
    return False


def validate_watch_expression(expression):
    expr = normalize_watch_expression(expression)
    if not expr:
        return False, "Expression is empty."
    if len(expr) > 256:
        return False, "Expression is too long."
    if any(ch in expr for ch in "\r\n;{}#`"):
        return False, "Expression contains unsupported control characters."
    if not ALLOWED_EXPRESSION_RE.fullmatch(expr):
        return False, "Expression contains unsupported characters."

    stripped, dangling_quote = _without_quoted_strings(expr)
    if dangling_quote:
        return False, "Expression has an unterminated string or character literal."
    if _has_assignment_operator(stripped):
        return False, "Assignments are not allowed in Watch expressions."
    if "++" in stripped or "--" in stripped:
        return False, "Increment/decrement operators are not allowed in Watch expressions."
    if _has_disallowed_function_call(stripped):
        return False, "Function calls are not allowed in Watch expressions."

    pairs = {"(": ")", "[": "]"}
    stack = []
    for ch in stripped:
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in pairs.values():
            if not stack or stack.pop() != ch:
                return False, "Expression has unbalanced parentheses or brackets."
    if stack:
        return False, "Expression has unbalanced parentheses or brackets."
    return True, ""
