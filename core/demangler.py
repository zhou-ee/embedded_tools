import os
import subprocess
import shutil

from core.process_utils import hidden_subprocess_kwargs


class ARMDemangler:
    def __init__(self, tool_path=None):
        # Prefer the tool from the selected ARM GCC bin directory when possible.
        self.tool = None
        if tool_path:
            possible_tool = os.path.join(tool_path, "arm-none-eabi-c++filt")
            if os.path.exists(possible_tool):
                self.tool = possible_tool
            else:
                possible_tool_win = os.path.join(tool_path, "arm-none-eabi-c++filt.exe")
                if os.path.exists(possible_tool_win):
                    self.tool = possible_tool_win

        if not self.tool:
            self.tool = shutil.which("arm-none-eabi-c++filt") or shutil.which("c++filt")
            
        self.available = (self.tool is not None)

    def demangle_batch(self, symbol_list):
        if not self.available or not symbol_list:
            return {s: s for s in symbol_list}
        targets = [s for s in symbol_list if s.startswith('_Z')]
        if not targets:
            return {s: s for s in symbol_list}
        input_data = "\n".join(targets)
        try:
            process = subprocess.Popen(
                [self.tool, '--format', 'gnu-v3'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                **hidden_subprocess_kwargs(),
            )
            stdout, stderr = process.communicate(input=input_data)
            if process.returncode != 0:
                return {s: s for s in symbol_list}
            demangled_lines = stdout.strip().split('\n')
            result_map = {s: s for s in symbol_list}
            if len(demangled_lines) == len(targets):
                for raw, clean in zip(targets, demangled_lines):
                    result_map[raw] = clean.strip()
            return result_map
        except Exception:
            return {s: s for s in symbol_list}
