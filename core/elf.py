import os
import traceback
import bisect
from collections import defaultdict
from elftools.elf.elffile import ELFFile
from core.demangler import ARMDemangler
from core.types import SymbolInfo, SymbolMember


class ElfParser:
    def __init__(self, filepath, toolchain_path=None):
        self.filepath = filepath
        self.demangler = ARMDemangler(toolchain_path)
        self.symbols = []
        self.functions = []
        self.line_entries = []
        self.line_addr_index = defaultdict(list)
        self.dwarf = None
        self.addr_cache = {}
        self.type_def_cache = {}
        self.structs_layout = {}
        self._die_resolution_cache = {}

    def parse(self):
        if not os.path.exists(self.filepath):
            raise FileNotFoundError(f"ELF file not found: {self.filepath}")

        with open(self.filepath, 'rb') as f:
            elf = ELFFile(f)
            
            # 1. 解析函数符号表 (.symtab) 用于栈回溯的函数定位
            self.functions = []
            symtab = elf.get_section_by_name('.symtab')
            if symtab:
                for symbol in symtab.iter_symbols():
                    st_type = symbol.entry['st_info']['type']
                    name = symbol.name
                    addr = symbol.entry['st_value']
                    size = symbol.entry['st_size']
                    # STM32 等 ARM Thumb 模式下，函数地址的最低位通常为 1 (指示 Thumb 指令模式)，
                    # 符号表 st_value 也会是奇数 (如 0x08000101)，但实际 PC 运行或断点匹配时
                    # 可以屏蔽最低位，所以我们将地址最低位置 0 来规范化。
                    if st_type == 'STT_FUNC' and size > 0 and name:
                        self.functions.append({
                            'name': name,
                            'start': addr & ~1,
                            'end': (addr & ~1) + size,
                            'file': "",
                            'line': 0,
                        })
            self._batch_demangle_functions()
            self.functions.sort(key=lambda x: x['start'])

            if not elf.has_dwarf_info():
                return []
            
            self.dwarf = elf.get_dwarf_info()

            # 2. 解析 DWARF 行号表，构建 PC -> 文件行号的索引
            self.line_entries = []
            self.line_addr_index = defaultdict(list)
            for CU in self.dwarf.iter_CUs():
                try:
                    lineprog = self.dwarf.line_program_for_CU(CU)
                    if not lineprog:
                        continue
                    file_entries = lineprog['file_entry']
                    prevstate = None
                    for entry in lineprog.get_entries():
                        if entry.state is None:
                            continue
                        if entry.state.end_sequence:
                            prevstate = None
                            continue
                        file_idx = entry.state.file - 1
                        if 0 <= file_idx < len(file_entries):
                            # 获取文件名并解码
                            filename = file_entries[file_idx].name.decode('utf-8', 'ignore')
                            # 拼接目录前缀以获得更完整的路径
                            dir_idx = file_entries[file_idx].dir_index - 1
                            include_dirs = lineprog['include_directory']
                            if 0 <= dir_idx < len(include_dirs):
                                dirname = include_dirs[dir_idx].decode('utf-8', 'ignore')
                                filename = os.path.join(dirname, filename)
                        else:
                            filename = "unknown"
                        
                        # 规范化文件路径 (替换为斜杠)
                        filename = filename.replace('\\', '/')
                        addr = entry.state.address & ~1
                        line = entry.state.line
                        self.line_entries.append((addr, filename, line))
                        self._index_line_addr(filename, line, addr)
                except Exception:
                    pass
            self.line_entries.sort(key=lambda x: x[0])
            self._annotate_function_sources()

            # 3. 提取全局/静态变量图纸与实例 (单路循环优化)
            variable_dies = []
            for CU in self.dwarf.iter_CUs():
                for DIE in CU.iter_DIEs():
                    tag = DIE.tag
                    if tag in ('DW_TAG_structure_type', 'DW_TAG_class_type',
                               'DW_TAG_union_type', 'DW_TAG_typedef'):
                        if not DIE.attributes.get('DW_AT_declaration'):
                            for n in self._get_names(DIE):
                                if n and n != "anonymous":
                                    self.type_def_cache[n] = DIE
                    elif tag == 'DW_TAG_variable':
                        variable_dies.append(DIE)

            for DIE in variable_dies:
                self._process_variable(DIE)

            for name, die in self.type_def_cache.items():
                if name not in self.structs_layout:
                    t_name, size, members, is_ptr, p_size, enum_map = self._resolve_type_die(
                        die)
                    self.structs_layout[name] = {
                        'size': size,
                        'members': members,
                        'enum_map': enum_map
                    }

        self.symbols = list(self.addr_cache.values())
        self._batch_demangle()
        self.symbols.sort(key=lambda x: x.addr)
        return self.symbols

    def get_function_by_pc(self, pc):
        if not self.functions:
            return None
        pc_clean = pc & ~1
        starts = [f['start'] for f in self.functions]
        idx = bisect.bisect_right(starts, pc_clean) - 1
        if idx >= 0:
            f = self.functions[idx]
            if f['start'] <= pc_clean < f['end']:
                return f['name']
        return None

    def get_function(self, name):
        if not name:
            return None
        for f in self.functions:
            if f.get('name') == name:
                return f
        return None

    def get_line_by_pc(self, pc):
        if not self.line_entries:
            return None, None
        pc_clean = pc & ~1
        # 使用二分查找寻找小于等于 pc_clean 的最大地址记录
        # 元组比较：(pc_clean, '\xff', 999999) 确保我们定位到该地址的最后一项或大于它的首项的前一项
        idx = bisect.bisect_right(self.line_entries, (pc_clean, '\xff', 999999)) - 1
        if idx >= 0:
            addr, filename, line = self.line_entries[idx]
            # 如果查出来的地址和实际 PC 相差过大，可能是无效映射段，做下限制
            if pc_clean - addr < 0x2000:
                return filename, line
        return None, None

    def get_next_line_after_pc(self, pc, current_location=None):
        if not self.line_entries:
            return None, None, None

        pc_clean = pc & ~1
        if current_location is None:
            current_location = self.get_line_by_pc(pc_clean)
        current_file, current_line = current_location or ("", 0)

        func_name = self.get_function_by_pc(pc_clean)
        func = self.get_function(func_name) if func_name else None
        func_end = int(func.get("end", 0)) if func else 0

        idx = bisect.bisect_right(self.line_entries, (pc_clean, "\xff", 999999))
        for addr, filename, line in self.line_entries[idx:]:
            if addr <= pc_clean or line <= 0:
                continue
            if func_end and addr >= func_end:
                break
            if not filename or filename == "unknown":
                continue
            if current_file and current_line and self._same_source_location(
                filename, line, current_file, current_line
            ):
                continue
            return filename, line, addr

        return None, None, None

    def get_addr_by_line(self, filename, line):
        if not filename or not line or not self.line_addr_index:
            return None

        norm = self._norm_source_path(filename)
        keys = [
            (norm, int(line)),
            (norm.lower(), int(line)),
        ]
        for key in keys:
            addrs = self.line_addr_index.get(key)
            if addrs:
                return min(addrs)

        norm_lower = norm.lower()
        basename_key = os.path.basename(norm).lower()
        best_addrs = []
        for (path_key, line_key), addrs in self.line_addr_index.items():
            if line_key != int(line):
                continue
            path_lower = path_key.lower()
            if path_lower == basename_key:
                continue
            if norm_lower.endswith(path_lower) or path_lower.endswith(norm_lower):
                best_addrs.extend(addrs)
        if best_addrs:
            return min(best_addrs)

        addrs = self.line_addr_index.get((basename_key, int(line)))
        if addrs:
            return min(addrs)

        return None

    def _index_line_addr(self, filename, line, addr):
        if not filename or not line or addr <= 0:
            return
        norm = self._norm_source_path(filename)
        keys = {
            (norm, int(line)),
            (norm.lower(), int(line)),
            (os.path.basename(norm).lower(), int(line)),
        }
        for key in keys:
            bucket = self.line_addr_index[key]
            if addr not in bucket:
                bucket.append(addr)

    def _norm_source_path(self, filename):
        return os.path.normpath(filename).replace("\\", "/")

    def _same_source_location(self, file_a, line_a, file_b, line_b):
        if int(line_a or 0) != int(line_b or 0):
            return False
        a = self._norm_source_path(file_a).lower()
        b = self._norm_source_path(file_b).lower()
        if not a or not b:
            return False
        return a == b or a.endswith("/" + b) or b.endswith("/" + a)

    def _batch_demangle_functions(self):
        targets = [f['name'] for f in self.functions if f['name'].startswith('_Z')]
        if not targets:
            return
        mapping = self.demangler.demangle_batch(targets)
        for f in self.functions:
            if f['name'] in mapping:
                f['name'] = mapping[f['name']]

    def _get_names(self, die):
        names = []
        linkage = die.attributes.get('DW_AT_linkage_name')
        if linkage:
            names.append(linkage.value.decode('utf-8', 'ignore'))
        name_attr = die.attributes.get('DW_AT_name')
        if name_attr:
            names.append(name_attr.value.decode('utf-8', 'ignore'))
        return names

    def _get_name(self, die, spec_die=None):
        names = self._get_names(die)
        if names: return names[0]
        if spec_die:
            names = self._get_names(spec_die)
            if names: return names[0]
        return None

    def _process_variable(self, die):
        decl = die.attributes.get('DW_AT_declaration')
        if decl and decl.value: return

        loc_attr = die.attributes.get('DW_AT_location')
        if not loc_attr: return

        addr = self._evaluate_address(loc_attr)
        if addr is None or addr < 0x1000: return

        work_die = die
        spec = die.attributes.get('DW_AT_specification')
        abs_origin = die.attributes.get('DW_AT_abstract_origin')

        if spec:
            work_die = die.get_DIE_from_attribute('DW_AT_specification')
        elif abs_origin:
            work_die = die.get_DIE_from_attribute('DW_AT_abstract_origin')

        raw_name = self._get_name(die, work_die)
        if not raw_name: return

        type_name, size, members, is_ptr, p_size, enum_map = self._resolve_type(
            work_die)
        source_file, source_line = self._get_decl_location(die, work_die)

        if addr in self.addr_cache:
            existing = self.addr_cache[addr]
            if existing.type_name in ["void", "unknown"] and type_name not in [
                "void", "unknown"]:
                self.addr_cache[addr] = SymbolInfo(raw_name, addr, size,
                                                   type_name, members, is_ptr,
                                                   p_size, enum_map,
                                                   source_file, source_line)
            return

        self.addr_cache[addr] = SymbolInfo(raw_name, addr, size, type_name,
                                           members, is_ptr, p_size, enum_map,
                                           source_file, source_line)

    def _get_decl_location(self, die, fallback_die=None):
        loc_die = die
        if not loc_die.attributes.get('DW_AT_decl_file') and fallback_die is not None:
            loc_die = fallback_die

        file_attr = loc_die.attributes.get('DW_AT_decl_file') if loc_die else None
        line_attr = loc_die.attributes.get('DW_AT_decl_line') if loc_die else None
        if not file_attr:
            return "", 0

        try:
            line = int(line_attr.value) if line_attr else 0
            lineprog = self.dwarf.line_program_for_CU(loc_die.cu)
            file_entries = lineprog['file_entry']
            idx = int(file_attr.value) - 1
            if not (0 <= idx < len(file_entries)):
                return "", line

            entry = file_entries[idx]
            filename = entry.name.decode('utf-8', 'ignore')
            dir_idx = entry.dir_index - 1
            include_dirs = lineprog['include_directory']
            if 0 <= dir_idx < len(include_dirs):
                dirname = include_dirs[dir_idx].decode('utf-8', 'ignore')
                filename = os.path.join(dirname, filename)
            return filename.replace('\\', '/'), line
        except Exception:
            return "", 0

    def _annotate_function_sources(self):
        if not self.functions or not self.line_entries:
            return
        for f in self.functions:
            file_name, line_num = self.get_line_by_pc(f['start'])
            f['file'] = file_name or ""
            f['line'] = line_num or 0

    def _evaluate_address(self, loc_attr):
        val = loc_attr.value
        # 兼容不同 pyelftools 版本对 LocationExpr 和 原始 byte list 的处理
        if hasattr(val, 'loc_desc'):
            data = val.loc_desc
        else:
            data = val

        if not isinstance(data, list) or len(data) == 0:
            return None

        # DW_OP_addr 是 0x03
        if data[0] == 3:
            if len(data) >= 9:
                return int.from_bytes(data[1:9], 'little')
            elif len(data) >= 5:
                return int.from_bytes(data[1:5], 'little')
        return None

    def _get_member_offset(self, die):
        loc = die.attributes.get('DW_AT_data_member_location')
        if not loc: return 0

        val = loc.value
        if isinstance(val, int):
            return val
        elif isinstance(val, list) and len(val) > 0:
            if val[0] == 0x23:
                offset = 0
                shift = 0
                for byte in val[1:]:
                    offset |= (byte & 0x7f) << shift
                    if (byte & 0x80) == 0: break
                    shift += 7
                return offset
        return 0

    def _resolve_type(self, die, recursion_depth=0):
        if recursion_depth > 20: return ("unknown_depth", 0, [], False, 0, {})
        try:
            type_attr = die.attributes.get('DW_AT_type')
            if not type_attr: return ("void", 0, [], False, 0, {})
            type_die = die.get_DIE_from_attribute('DW_AT_type')
            return self._resolve_type_die(type_die, recursion_depth)
        except Exception:
            return ("unknown_err", 0, [], False, 0, {})

    def _resolve_type_die(self, type_die, recursion_depth=0):
        if type_die is None: return ("void", 0, [], False, 0, {})
        if recursion_depth > 20: return ("unknown_depth", 0, [], False, 0, {})

        die_offset = type_die.offset
        if die_offset in self._die_resolution_cache:
            return self._die_resolution_cache[die_offset]

        try:
            for _ in range(5):
                spec = type_die.attributes.get('DW_AT_specification')
                abs_orig = type_die.attributes.get('DW_AT_abstract_origin')
                if spec:
                    type_die = type_die.get_DIE_from_attribute(
                        'DW_AT_specification')
                elif abs_orig:
                    type_die = type_die.get_DIE_from_attribute(
                        'DW_AT_abstract_origin')
                else:
                    break

            tag = type_die.tag
            res = ("unknown", 0, [], False, 0, {})

            if tag == 'DW_TAG_base_type':
                name_attr = type_die.attributes.get('DW_AT_name')
                name = name_attr.value.decode('utf-8',
                                              'ignore') if name_attr else "unknown_base"
                size_attr = type_die.attributes.get('DW_AT_byte_size')
                size = size_attr.value if hasattr(size_attr, 'value') else 0
                res = (name, size, [], False, 0, {})

            elif tag == 'DW_TAG_typedef':
                name_attr = type_die.attributes.get('DW_AT_name')
                t_name = name_attr.value.decode('utf-8',
                                                'ignore') if name_attr else "typedef"
                if 'DW_AT_type' in type_die.attributes:
                    real_die = type_die.get_DIE_from_attribute('DW_AT_type')
                    _, sub_size, sub_members, sub_isp, sub_psize, sub_emap = self._resolve_type_die(
                        real_die, recursion_depth + 1)
                    res = (t_name, sub_size, sub_members, sub_isp, sub_psize,
                           sub_emap)
                else:
                    res = ("void", 0, [], False, 0, {})

            elif tag in ('DW_TAG_const_type', 'DW_TAG_volatile_type',
                         'DW_TAG_restrict_type'):
                prefix = "const" if tag == 'DW_TAG_const_type' else (
                    "volatile" if tag == 'DW_TAG_volatile_type' else "restrict")
                if 'DW_AT_type' in type_die.attributes:
                    real_die = type_die.get_DIE_from_attribute('DW_AT_type')
                    t_name, t_size, t_members, t_isp, t_psize, t_emap = self._resolve_type_die(
                        real_die, recursion_depth + 1)
                    if t_name.strip().startswith(prefix):
                        res = (t_name, t_size, t_members, t_isp, t_psize,
                               t_emap)
                    else:
                        res = (f"{prefix} {t_name}", t_size, t_members, t_isp,
                               t_psize, t_emap)
                else:
                    res = (f"{prefix} void", 0, [], False, 0, {})

            elif tag in ('DW_TAG_pointer_type', 'DW_TAG_reference_type',
                         'DW_TAG_rvalue_reference_type'):
                suffix = "*" if tag == 'DW_TAG_pointer_type' else "&"
                if 'DW_AT_type' in type_die.attributes:
                    real_die = type_die.get_DIE_from_attribute('DW_AT_type')
                    inner_name, inner_size, inner_members, _, _, _ = self._resolve_type_die(
                        real_die, recursion_depth + 1)
                    res = (f"{inner_name}{suffix}", 4, inner_members, True,
                           inner_size, {})
                else:
                    res = (f"void{suffix}", 4, [], True, 0, {})

            elif tag == 'DW_TAG_array_type':
                if 'DW_AT_type' in type_die.attributes:
                    real_die = type_die.get_DIE_from_attribute('DW_AT_type')
                    inner_name, inner_size, inner_members, i_isp, i_psize, i_emap = self._resolve_type_die(
                        real_die, recursion_depth + 1)
                    count = 0
                    for child in type_die.iter_children():
                        if child.tag == 'DW_TAG_subrange_type':
                            ub_attr = child.attributes.get('DW_AT_upper_bound')
                            if ub_attr:
                                count = ub_attr.value + 1
                                break
                    members = []
                    for i in range(count):
                        members.append(
                            SymbolMember(f"[{i}]", inner_name, inner_size,
                                         i * inner_size, inner_members, i_isp,
                                         i_psize, i_emap))
                    res = (f"{inner_name}[{count}]", inner_size * count,
                           members, False, 0, {})
                else:
                    res = ("unknown[]", 0, [], False, 0, {})

            elif tag in ('DW_TAG_structure_type', 'DW_TAG_class_type',
                         'DW_TAG_union_type'):
                prefix_map = {'DW_TAG_structure_type': 'struct',
                              'DW_TAG_class_type': 'class',
                              'DW_TAG_union_type': 'union'}
                prefix = prefix_map.get(tag, 'struct')
                name = self._get_name(type_die) or "anonymous"

                if type_die.attributes.get('DW_AT_declaration'):
                    for n in self._get_names(type_die):
                        if n in self.type_def_cache:
                            type_die = self.type_def_cache[n]
                            break

                size_attr = type_die.attributes.get('DW_AT_byte_size')
                size = size_attr.value if hasattr(size_attr, 'value') else 0

                members = []
                for child in type_die.iter_children():
                    c_tag = child.tag
                    if c_tag == 'DW_TAG_member':
                        if child.attributes.get(
                                'DW_AT_external') or child.attributes.get(
                                'DW_AT_declaration'):
                            continue
                        m_name_attr = child.attributes.get('DW_AT_name')
                        m_name = m_name_attr.value.decode('utf-8',
                                                          'ignore') if m_name_attr else 'anon'
                        m_offset = self._get_member_offset(
                            child) if tag != 'DW_TAG_union_type' else 0
                        m_type, m_size, m_members, m_isp, m_psize, m_emap = self._resolve_type(
                            child, recursion_depth + 1)
                        members.append(
                            SymbolMember(m_name, m_type, m_size, m_offset,
                                         m_members, m_isp, m_psize, m_emap))
                    elif c_tag == 'DW_TAG_inheritance':
                        b_type, b_size, b_members, b_isp, b_psize, b_emap = self._resolve_type(
                            child, recursion_depth + 1)
                        m_offset = self._get_member_offset(child)
                        members.append(
                            SymbolMember(f"<{b_type}>", b_type, b_size,
                                         m_offset, b_members, b_isp, b_psize,
                                         b_emap))

                res = (f"{prefix} {name}", size, members, False, 0, {})

            elif tag == 'DW_TAG_enumeration_type':
                name_attr = type_die.attributes.get('DW_AT_name')
                name = "enum " + name_attr.value.decode('utf-8',
                                                        'ignore') if name_attr else "enum"
                size_attr = type_die.attributes.get('DW_AT_byte_size')
                size = size_attr.value if hasattr(size_attr, 'value') else 4
                enum_map = {}
                for child in type_die.iter_children():
                    if child.tag == 'DW_TAG_enumerator':
                        e_name_attr = child.attributes.get('DW_AT_name')
                        e_name = e_name_attr.value.decode('utf-8',
                                                          'ignore') if e_name_attr else "unknown"
                        e_val_attr = child.attributes.get('DW_AT_const_value')
                        e_val = e_val_attr.value if e_val_attr else 0
                        enum_map[e_val] = e_name
                res = (name, size, [], False, 0, enum_map)

            self._die_resolution_cache[die_offset] = res
            return res

        except Exception:
            return ("unknown_err", 0, [], False, 0, {})

    def _batch_demangle(self):
        targets = [s.name for s in self.symbols if s.name.startswith('_Z')]
        if not targets: return
        mapping = self.demangler.demangle_batch(targets)
        valid_symbols = []
        for s in self.symbols:
            if s.name in mapping:
                s.name = mapping[s.name]
            if "guard variable for" in s.name or "vtable for" in s.name or "typeinfo for" in s.name:
                continue
            valid_symbols.append(s)
        self.symbols = valid_symbols
