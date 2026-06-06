from dataclasses import dataclass, field
from typing import List, Dict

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

    def __repr__(self):
        return f"<Sym: {self.name} ({self.type_name}) @ {hex(self.addr)}>"
