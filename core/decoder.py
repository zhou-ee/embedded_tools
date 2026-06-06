import struct


class DataDecoder:
    @staticmethod
    def guess_size(t_name):
        tn = t_name.lower()
        if "double" in tn or "int64" in tn: return 8
        if "float" in tn or "int32" in tn or "int" in tn: return 4
        if "int16" in tn or "short" in tn: return 2
        if "int8" in tn or "char" in tn or "bool" in tn: return 1
        if "*" in tn: return 4
        return 4

    @staticmethod
    def decode_val(data, node_info):
        try:
            type_name = getattr(node_info, 'type_name', '')
            tn = type_name.lower()
            hex_str = " ".join([f"{b:02X}" for b in data[::-1]])

            if "float" in tn and len(
                data) == 4: return f"{struct.unpack('<f', data)[0]:.5f}", hex_str
            if "double" in tn and len(
                data) == 8: return f"{struct.unpack('<d', data)[0]:.6f}", hex_str
            if "bool" in tn and len(data) >= 1: return str(
                bool(data[0])), hex_str

            if "*" in tn: return f"0x{int.from_bytes(data, 'little'):08X}", hex_str

            signed = not ("u" in tn or "uint" in tn)
            int_val = int.from_bytes(data, 'little', signed=signed)

            enum_map = getattr(node_info, 'enum_map', {})
            if enum_map and int_val in enum_map:
                return f"{enum_map[int_val]} ({int_val})", hex_str
            return str(int_val), hex_str
        except Exception:
            return "?", "?"

    @staticmethod
    def encode_val(val_str, node_info):
        """将用户输入的文本，反向打包成目标类型的底层二进制字节流"""
        try:
            type_name = getattr(node_info, 'type_name', '').lower()
            my_size = node_info.size if node_info.size > 0 else DataDecoder.guess_size(
                type_name)

            if "float" in type_name and my_size == 4:
                return struct.pack('<f', float(val_str))
            if "double" in type_name and my_size == 8:
                return struct.pack('<d', float(val_str))
            if "bool" in type_name:
                b = 1 if val_str.lower() in ["true", "1", "t", "yes"] else 0
                return struct.pack('<B', b).ljust(my_size, b'\x00')[:my_size]

            # 支持十六进制和十进制输入
            base = 16 if val_str.lower().startswith("0x") else 10
            int_val = int(val_str, base)

            # 使用掩码截断越界数据，统一使用无符号打包避免 Python 抛出 OverflowError
            mask = (1 << (my_size * 8)) - 1
            int_val = int_val & mask
            return int_val.to_bytes(my_size, byteorder='little', signed=False)
        except Exception:
            return None
