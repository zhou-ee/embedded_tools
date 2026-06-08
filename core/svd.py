from __future__ import annotations

import copy
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional


def _tag_name(elem):
    tag = elem.tag if elem is not None else ""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _find_child(elem, name):
    if elem is None:
        return None
    for child in elem:
        if _tag_name(child) == name:
            return child
    return None


def _find_children(elem, name):
    if elem is None:
        return []
    return [child for child in elem if _tag_name(child) == name]


def _text(elem, name, default=""):
    child = _find_child(elem, name)
    if child is None or child.text is None:
        return default
    return child.text.strip()


def _attr(elem, name, default=""):
    if elem is None:
        return default
    return str(elem.attrib.get(name, default) or default).strip()


def _parse_int(value, default=0):
    if value is None:
        return default
    text = str(value).strip().replace("_", "")
    if not text:
        return default
    text = re.sub(r"[uUlL]+$", "", text)
    try:
        return int(text, 0)
    except Exception:
        m = re.match(r"^([0-9]+)([kKmM])$", text)
        if not m:
            return default
        base = int(m.group(1))
        suffix = m.group(2).lower()
        if suffix == "k":
            return base * 1024
        if suffix == "m":
            return base * 1024 * 1024
        return default


def _normalize_name(name):
    return str(name or "").strip()


def _expand_dim_name(name, index_token):
    if "%s" in name:
        return name.replace("%s", str(index_token))
    if "[%s]" in name:
        return name.replace("[%s]", f"[{index_token}]")
    return f"{name}{index_token}"


def _parse_dim_tokens(node, dim):
    dim_index = _text(node, "dimIndex", "")
    if dim_index:
        tokens = [token.strip() for token in dim_index.split(",") if token.strip()]
        if len(tokens) == 1:
            m = re.match(r"^(\d+)\s*-\s*(\d+)$", tokens[0])
            if m:
                start = int(m.group(1))
                end = int(m.group(2))
                step = 1 if end >= start else -1
                expanded = [str(i) for i in range(start, end + step, step)]
                if len(expanded) == dim:
                    return expanded
            m = re.match(r"^([A-Za-z])\s*-\s*([A-Za-z])$", tokens[0])
            if m:
                start = ord(m.group(1))
                end = ord(m.group(2))
                step = 1 if end >= start else -1
                expanded = [chr(i) for i in range(start, end + step, step)]
                if len(expanded) == dim:
                    return expanded
        if len(tokens) == 1 and "-" in tokens[0]:
            # Preserve range-like tokens as a single label.
            return tokens
        if len(tokens) == dim:
            return tokens
    return [str(i) for i in range(dim)]


def _parse_size_bytes(value, default=4):
    raw = str(value or "").strip()
    if not raw:
        return default
    size = _parse_int(raw, default)
    if size in (8, 16, 32, 64):
        return max(1, size // 8)
    if size > 64 and size % 8 == 0:
        return max(1, size // 8)
    return max(1, size)


@dataclass
class SvdField:
    name: str
    bit_offset: int
    bit_width: int
    access: str = ""
    description: str = ""
    enumerated_values: Dict[int, str] = field(default_factory=dict)

    @property
    def bit_end(self):
        return self.bit_offset + self.bit_width - 1

    @property
    def bits_text(self):
        if self.bit_width <= 1:
            return f"[{self.bit_offset}]"
        return f"[{self.bit_end}:{self.bit_offset}]"


@dataclass
class SvdNode:
    kind: str
    name: str
    description: str = ""
    address_offset: int = 0
    absolute_address: int = 0
    size: int = 4
    access: str = ""
    reset_value: Optional[int] = None
    reset_mask: Optional[int] = None
    fields: List[SvdField] = field(default_factory=list)
    children: List["SvdNode"] = field(default_factory=list)
    derived_from: str = ""
    path: str = ""

    @property
    def is_register(self):
        return self.kind == "register"

    @property
    def is_container(self):
        return self.kind in {"peripheral", "cluster"}


@dataclass
class SvdDevice:
    name: str = ""
    description: str = ""
    version: str = ""
    peripherals: List[SvdNode] = field(default_factory=list)


class SvdParser:
    def __init__(self):
        self.device = SvdDevice()
        self._peripheral_templates: Dict[str, SvdNode] = {}
        self._node_templates: Dict[str, SvdNode] = {}
        self._field_templates: Dict[str, SvdField] = {}

    def _template_keys(self, name, include_tail=True):
        name = _normalize_name(name)
        if not name:
            return []
        normalized = name.replace(".", "/")
        keys = [name, normalized]
        if include_tail and "/" in normalized:
            keys.append(normalized.rsplit("/", 1)[-1])
        return list(dict.fromkeys(keys))

    def parse_file(self, filepath):
        if not filepath or not os.path.exists(filepath):
            raise FileNotFoundError(f"SVD file not found: {filepath}")

        tree = ET.parse(filepath)
        root = tree.getroot()
        if _tag_name(root) == "device":
            device = root
        else:
            device = _find_child(root, "device") or root

        self.device = SvdDevice(
            name=_text(device, "name", ""),
            description=_text(device, "description", ""),
            version=_text(device, "version", ""),
            peripherals=[],
        )

        periph_container = _find_child(device, "peripherals")
        if periph_container is None:
            return self.device

        peripheral_nodes = [child for child in periph_container if _tag_name(child) == "peripheral"]
        for node in peripheral_nodes:
            parsed = self._parse_peripheral(node)
            if parsed is not None:
                self.device.peripherals.append(parsed)
                self._peripheral_templates[parsed.name] = parsed

        return self.device

    def _lookup_template(self, name, local_templates=None):
        for key in self._template_keys(name):
            if local_templates:
                template = local_templates.get(key)
                if template is not None:
                    return template
            template = self._node_templates.get(key)
            if template is not None:
                return template
            template = self._field_templates.get(key)
            if template is not None:
                return template
            template = self._peripheral_templates.get(key)
            if template is not None:
                return template
        return None

    def _remember_template(self, node):
        if not node or not node.name:
            return
        for key in self._template_keys(getattr(node, "path", "") or node.name):
            self._node_templates.setdefault(key, node)
            if node.kind == "peripheral":
                self._peripheral_templates.setdefault(key, node)
        for key in self._template_keys(node.name):
            self._node_templates.setdefault(key, node)
            if node.kind == "peripheral":
                self._peripheral_templates.setdefault(key, node)

    def _clone_node(self, node):
        return copy.deepcopy(node)

    def _parse_peripheral(self, node):
        name = _normalize_name(_text(node, "name", _attr(node, "name", "")))
        if not name:
            name = _normalize_name(_attr(node, "derivedFrom", ""))
        if not name:
            return None

        derived_from = _attr(node, "derivedFrom", "")
        template = self._lookup_template(derived_from) if derived_from else None
        if template is not None:
            peripheral = self._clone_node(template)
        else:
            peripheral = SvdNode(kind="peripheral", name=name)

        peripheral.kind = "peripheral"
        peripheral.name = name
        peripheral.description = _text(node, "description", peripheral.description)
        peripheral.access = _text(node, "access", peripheral.access)
        peripheral.absolute_address = _parse_int(_text(node, "baseAddress", _attr(node, "baseAddress", peripheral.absolute_address)))
        peripheral.size = _parse_size_bytes(_text(node, "size", _attr(node, "size", "")), peripheral.size or 4)
        peripheral.reset_value = _parse_int(_text(node, "resetValue", _attr(node, "resetValue", "")), peripheral.reset_value if peripheral.reset_value is not None else None)
        peripheral.reset_mask = _parse_int(_text(node, "resetMask", _attr(node, "resetMask", "")), peripheral.reset_mask if peripheral.reset_mask is not None else None)
        peripheral.path = name
        peripheral.derived_from = derived_from

        registers_elem = _find_child(node, "registers")
        if registers_elem is not None:
            peripheral.children = []
            local_templates = {}
            peripheral.children = self._parse_children(
                registers_elem,
                base_address=peripheral.absolute_address,
                path_prefix=name,
                local_templates=local_templates,
            )
        else:
            self._rebase_children(peripheral.children, peripheral.absolute_address, name)

        self._remember_template(peripheral)
        return peripheral

    def _rebase_children(self, children, base_address, path_prefix):
        for child in children or []:
            child.absolute_address = base_address + int(child.address_offset or 0)
            child.path = f"{path_prefix}/{child.name}" if path_prefix else child.name
            self._remember_template(child)
            if getattr(child, "children", None):
                self._rebase_children(child.children, child.absolute_address, child.path)

    def _parse_children(self, container, base_address, path_prefix, local_templates):
        children = []
        for child in container:
            tag = _tag_name(child)
            if tag not in {"register", "cluster"}:
                continue
            parsed = self._parse_node(child, base_address, path_prefix, local_templates)
            if not parsed:
                continue
            if isinstance(parsed, list):
                children.extend(parsed)
            else:
                children.append(parsed)
        return children

    def _parse_node(self, node, base_address, path_prefix, local_templates):
        tag = _tag_name(node)
        if tag not in {"register", "cluster"}:
            return None

        derived_from = _attr(node, "derivedFrom", "")
        template = self._lookup_template(derived_from, local_templates) if derived_from else None
        if template is not None:
            base_node = self._clone_node(template)
        else:
            base_node = SvdNode(kind=tag, name="")

        name = _normalize_name(_text(node, "name", _attr(node, "name", base_node.name)))
        if not name:
            name = base_node.name or tag

        dim = _parse_int(_text(node, "dim", _attr(node, "dim", "1")), 1)
        dim = max(1, dim)
        dim_increment = _parse_int(_text(node, "dimIncrement", _attr(node, "dimIncrement", "0")), 0)
        dim_tokens = _parse_dim_tokens(node, dim)

        if dim > 1:
            expanded = []
            for idx in range(dim):
                token = dim_tokens[idx] if idx < len(dim_tokens) else str(idx)
                item = self._clone_node(base_node)
                item.kind = tag
                item.name = _expand_dim_name(name, token)
                item.description = _text(node, "description", item.description)
                item.address_offset = _parse_int(_text(node, "addressOffset", _attr(node, "addressOffset", item.address_offset)), item.address_offset)
                item.address_offset += idx * dim_increment
                item.absolute_address = base_address + item.address_offset
                item.size = _parse_size_bytes(_text(node, "size", _attr(node, "size", "")), item.size or 4)
                item.access = _text(node, "access", item.access)
                item.reset_value = _parse_int(_text(node, "resetValue", _attr(node, "resetValue", "")), item.reset_value if item.reset_value is not None else None)
                item.reset_mask = _parse_int(_text(node, "resetMask", _attr(node, "resetMask", "")), item.reset_mask if item.reset_mask is not None else None)
                item.path = f"{path_prefix}/{item.name}" if path_prefix else item.name
                if tag == "register":
                    item.fields = self._parse_fields(node, item, local_templates)
                else:
                    item.children = self._parse_cluster_children(node, base_address + item.address_offset, item.path, local_templates)
                self._remember_template(item)
                expanded.append(item)
            return expanded

        item = self._clone_node(base_node)
        item.kind = tag
        item.name = name
        item.description = _text(node, "description", item.description)
        item.address_offset = _parse_int(_text(node, "addressOffset", _attr(node, "addressOffset", item.address_offset)), item.address_offset)
        item.absolute_address = base_address + item.address_offset
        item.size = _parse_size_bytes(_text(node, "size", _attr(node, "size", "")), item.size or 4)
        item.access = _text(node, "access", item.access)
        item.reset_value = _parse_int(_text(node, "resetValue", _attr(node, "resetValue", "")), item.reset_value if item.reset_value is not None else None)
        item.reset_mask = _parse_int(_text(node, "resetMask", _attr(node, "resetMask", "")), item.reset_mask if item.reset_mask is not None else None)
        item.path = f"{path_prefix}/{item.name}" if path_prefix else item.name
        item.derived_from = derived_from

        if tag == "register":
            item.fields = self._parse_fields(node, item, local_templates)
        else:
            item.children = self._parse_cluster_children(node, base_address + item.address_offset, item.path, local_templates)

        self._remember_template(item)
        if item.name:
            local_templates[item.name] = item
        return item

    def _parse_cluster_children(self, node, base_address, path_prefix, local_templates):
        registers_elem = _find_child(node, "registers")
        if registers_elem is None:
            return []
        return self._parse_children(registers_elem, base_address, path_prefix, local_templates)

    def _parse_fields(self, register_node, register, local_templates):
        fields_elem = _find_child(register_node, "fields")
        if fields_elem is None:
            return list(register.fields or [])

        field_templates = dict(local_templates or {})
        parsed_fields = []
        for field_node in fields_elem:
            if _tag_name(field_node) != "field":
                continue
            fields = self._parse_field(field_node, field_templates)
            for field in fields:
                parsed_fields.append(field)
                self._remember_field_template(field, register, self._field_templates, include_bare=False)
                self._remember_field_template(field, register, field_templates, include_bare=True)
        return parsed_fields

    def _remember_field_template(self, field, register, target, include_bare=False):
        if not field or not field.name:
            return
        names = [field.name] if include_bare else []
        register_path = getattr(register, "path", "") or getattr(register, "name", "")
        if register_path:
            names.append(f"{register_path}/{field.name}")
            names.append(f"{register_path}.{field.name}")
        for name in names:
            for key in self._template_keys(name, include_tail=include_bare):
                target.setdefault(key, field)

    def _parse_field(self, node, local_templates):
        derived_from = _attr(node, "derivedFrom", "")
        template = self._lookup_template(derived_from, local_templates) if derived_from else None
        if template is not None and isinstance(template, SvdField):
            base_field = copy.deepcopy(template)
        else:
            base_field = SvdField(name="", bit_offset=0, bit_width=1)

        name = _normalize_name(_text(node, "name", _attr(node, "name", base_field.name)))
        if not name:
            name = base_field.name or "field"

        dim = _parse_int(_text(node, "dim", _attr(node, "dim", "1")), 1)
        dim = max(1, dim)
        dim_increment = _parse_int(_text(node, "dimIncrement", _attr(node, "dimIncrement", "0")), 0)
        dim_tokens = _parse_dim_tokens(node, dim)

        bit_offset, bit_width = self._parse_field_bits(node, base_field.bit_offset, base_field.bit_width)
        access = _text(node, "access", base_field.access)
        description = _text(node, "description", base_field.description)
        enum_map = self._parse_enum_values(node, local_templates)

        if dim > 1:
            fields = []
            for idx in range(dim):
                token = dim_tokens[idx] if idx < len(dim_tokens) else str(idx)
                item = copy.deepcopy(base_field)
                item.name = _expand_dim_name(name, token)
                item.bit_offset = bit_offset + idx * dim_increment
                item.bit_width = bit_width
                item.access = access
                item.description = description
                item.enumerated_values = enum_map
                fields.append(item)
            return fields

        field = copy.deepcopy(base_field)
        field.name = name
        field.bit_offset = bit_offset
        field.bit_width = bit_width
        field.access = access
        field.description = description
        field.enumerated_values = enum_map
        return [field]

    def _parse_field_bits(self, node, default_offset, default_width):
        bit_offset_text = _text(node, "bitOffset", _attr(node, "bitOffset", ""))
        bit_width_text = _text(node, "bitWidth", _attr(node, "bitWidth", ""))
        if bit_offset_text or bit_width_text:
            return (
                _parse_int(bit_offset_text, default_offset) if bit_offset_text else default_offset,
                _parse_int(bit_width_text, default_width) if bit_width_text else default_width,
            )

        bit_range = _text(node, "bitRange", _attr(node, "bitRange", ""))
        if bit_range:
            m = re.search(r"(\d+)\s*:\s*(\d+)", bit_range)
            if m:
                msb = int(m.group(1))
                lsb = int(m.group(2))
                return lsb, max(1, msb - lsb + 1)

        lsb_text = _text(node, "lsb", _attr(node, "lsb", ""))
        msb_text = _text(node, "msb", _attr(node, "msb", ""))
        if lsb_text and msb_text:
            lsb = _parse_int(lsb_text, default_offset)
            msb = _parse_int(msb_text, lsb + default_width - 1)
            return lsb, max(1, msb - lsb + 1)

        return default_offset, default_width

    def _parse_enum_values(self, node, local_templates):
        enum_map = {}
        for enum_container in _find_children(node, "enumeratedValues"):
            for enum_node in enum_container:
                if _tag_name(enum_node) != "enumeratedValue":
                    continue
                name = _text(enum_node, "name", "")
                value_text = _text(enum_node, "value", "")
                if not name or not value_text:
                    continue
                enum_map[_parse_int(value_text, 0)] = name
        return enum_map

    def flatten_registers(self):
        registers = []
        for peripheral in self.device.peripherals:
            registers.extend(self._flatten_nodes(peripheral))
        return registers

    def _flatten_nodes(self, node):
        items = []
        if node.is_register:
            items.append(node)
        for child in node.children:
            items.extend(self._flatten_nodes(child))
        return items
