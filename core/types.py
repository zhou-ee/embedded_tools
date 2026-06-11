from dataclasses import dataclass, field
from typing import Dict, List

@dataclass
class SymbolMember:
    name: str
    type_name: str
    size: int
    offset: int
    members: List['SymbolMember'] = field(default_factory=list)
    is_pointer: bool = False
    pointed_size: int = 0
    enum_map: Dict[int, str] = field(default_factory=dict)

@dataclass
class SymbolInfo:
    name: str
    addr: int
    size: int
    type_name: str = "unknown"
    members: List[SymbolMember] = field(default_factory=list)
    is_pointer: bool = False
    pointed_size: int = 0
    enum_map: Dict[int, str] = field(default_factory=dict)
    source_file: str = ""
    source_line: int = 0
    auto_refresh: bool = False
    watch_kind: str = "memory"
    expression: str = ""
    watch_address_source: str = ""
    watch_address_inferred: bool = False

    def __repr__(self):
        return f"<Sym: {self.name} ({self.type_name}) @ {hex(self.addr)}>"


@dataclass
class DebugBreakpoint:
    addr: int
    label: str = ""
    condition: str = ""
    enabled: bool = True
    hit_count: int = 0
    symbol_refs: Dict[str, SymbolInfo] = field(default_factory=dict)
    source_file: str = ""
    source_line: int = 0

    @property
    def clean_addr(self):
        return self.addr & ~1
