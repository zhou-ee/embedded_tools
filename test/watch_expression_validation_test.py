import os
import sys


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.types import SymbolInfo, SymbolMember
from core.watch_expressions import (
    build_watch_address_index,
    infer_watch_symbol_at_address,
    is_scoped_symbol_name,
    parse_watch_address_expression,
    resolve_watch_member_expression,
    validate_watch_expression,
)


def make_lookup():
    return {
        "sinx": SymbolInfo(
            "sinx",
            0x20000010,
            4,
            "float",
        ),
        "testclass": SymbolInfo(
            "testclass",
            0x20000000,
            8,
            "TestClass",
            members=[
                SymbolMember("x", "int", 4, 0),
                SymbolMember("sinx", "float", 4, 4),
            ],
        )
    }


def test_static_validation_rejects_side_effects():
    for expr in ("sinx = 1", "sinx++", "--sinx", "sinx; monitor reset", "danger()"):
        ok, reason = validate_watch_expression(expr)
        assert not ok, f"{expr!r} should be rejected"
        assert reason


def test_static_validation_allows_common_read_only_forms():
    for expr in ("testclass.sinx", "ptr->value", "arr[0]", "*(uint32_t*)0x20000000", "sizeof(testclass.sinx)"):
        ok, reason = validate_watch_expression(expr)
        assert ok, f"{expr!r} should be accepted: {reason}"


def test_scoped_symbol_accepts_leading_global_namespace():
    assert is_scoped_symbol_name("testspacename::testsinx")
    assert is_scoped_symbol_name("::testspacename::testsinx")


def test_member_expression_resolves_to_addressable_symbol():
    symbol, error = resolve_watch_member_expression("testclass.sinx", make_lookup())
    assert error == ""
    assert symbol is not None
    assert symbol.name == "testclass.sinx"
    assert symbol.addr == 0x20000004
    assert symbol.size == 4
    assert symbol.type_name == "float"
    assert symbol.auto_refresh is True


def test_member_expression_reports_bad_member():
    symbol, error = resolve_watch_member_expression("testclass.nope", make_lookup())
    assert symbol is None
    assert "nope" in error


def test_address_expression_defaults_to_uint32_memory_watch():
    symbol, error = parse_watch_address_expression("0x20000000")
    assert error == ""
    assert symbol is not None
    assert symbol.addr == 0x20000000
    assert symbol.type_name == "uint32_t"
    assert symbol.size == 4
    assert symbol.auto_refresh is True
    assert symbol.watch_kind == "memory"


def test_bare_address_infers_top_level_symbol_type_when_available():
    symbol, error = parse_watch_address_expression("0x20000010", make_lookup())
    assert error == ""
    assert symbol is not None
    assert symbol.name == "sinx @ 0x20000010"
    assert symbol.addr == 0x20000010
    assert symbol.type_name == "float"
    assert symbol.size == 4
    assert symbol.auto_refresh is True
    assert symbol.watch_address_source == "sinx"
    assert symbol.watch_address_inferred is True


def test_bare_address_infers_member_symbol_type_when_available():
    symbol, error = parse_watch_address_expression("0x20000004", make_lookup())
    assert error == ""
    assert symbol is not None
    assert symbol.name == "testclass.sinx @ 0x20000004"
    assert symbol.addr == 0x20000004
    assert symbol.type_name == "float"
    assert symbol.size == 4
    assert symbol.watch_address_source == "testclass.sinx"


def test_bare_address_can_infer_aggregate_root():
    symbol = infer_watch_symbol_at_address(0x20000000, make_lookup())
    assert symbol is not None
    assert symbol.name == "testclass @ 0x20000000"
    assert symbol.type_name == "TestClass"
    assert symbol.size == 8
    assert len(symbol.members) == 2


def test_address_index_reuses_prebuilt_symbol_lookup():
    index = build_watch_address_index(make_lookup())
    assert len(index) == 3
    symbol, error = parse_watch_address_expression("0x20000004", index)
    assert error == ""
    assert symbol is not None
    assert symbol.name == "testclass.sinx @ 0x20000004"
    assert symbol.type_name == "float"


def test_explicit_address_type_overrides_inferred_symbol_type():
    symbol, error = parse_watch_address_expression("u32@0x20000010", make_lookup())
    assert error == ""
    assert symbol is not None
    assert symbol.name == "uint32_t@0x20000010"
    assert symbol.type_name == "uint32_t"
    assert symbol.size == 4


def test_address_expression_accepts_type_prefix_and_suffix():
    for expr in ("float@0x20000000", "0x20000000:float", "f32@0x20000000"):
        symbol, error = parse_watch_address_expression(expr)
        assert error == ""
        assert symbol is not None
        assert symbol.addr == 0x20000000
        assert symbol.type_name == "float"
        assert symbol.size == 4


def test_address_expression_rejects_invalid_address_or_type():
    for expr in ("0x0", "0x100000000", "float@0xNOPE", "string@0x20000000"):
        symbol, error = parse_watch_address_expression(expr)
        assert symbol is None
        assert error
