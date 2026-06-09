import os
import sys
import glob
import json
import re
import shutil
import multiprocessing
from queue import Empty
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QFileDialog, QTableWidgetItem, QMessageBox, QSplitter, QLineEdit,
    QAbstractItemView, QInputDialog, QDialog, QApplication,
    QComboBox, QLabel, QFrame, QTabWidget, QTabBar, QSizePolicy,
    QPlainTextEdit, QTreeView, QMenu, QCheckBox
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRect, QPoint, QEvent
from PyQt6.QtGui import QKeySequence, QShortcut, QFileSystemModel, QTextCursor

from core.bandwidth import check_bandwidth_feasibility
from core.elf import ElfParser
from core.svd import SvdParser
from core.types import DebugBreakpoint, SymbolInfo
from workers.monitor import MonitorEngine
from workers.flasher import FlashWorker
from workers.builder import BuildWorker, TOOLS_DIR
from ui.watch_tree import WatchTreeWidget
from ui.svd_registers import SvdRegisterPanel
from ui.theme_manager import ThemeManager
from ui.components import AutoTableWidget
from ui.project_tree import ProjectFileIconProvider
from ui.terminal_panel import TerminalPanel
from ui.icon_factory import IconFactoryMixin
from ui.docking import DebugDropOverlay
from ui.pyocd_targets import PyOCDTargetDialog
from ui.search_dialog import GlobalSearchDialog
from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor, create_code_font

class StackTraceMixin:
    # ==========================================
    # 核心新特性：回溯机制 (Stack Backtrace)
    # ==========================================
    def request_regs_and_stack(self):
        if self.engine and self.engine.isRunning():
            self.engine.read_regs_and_stack()
        else:
            self.tbl_stack.setRowCount(0)
            self.tbl_regs.setRowCount(0)

    def on_regs_and_stack_received(self, regs, stack_bytes):
        self.tbl_regs.setRowCount(0)
        self.tbl_stack.setRowCount(0)
        
        if not regs:
            # CPU is running, we cannot trace
            self.clear_execution_location()
            self.tbl_regs.setRowCount(1)
            self.tbl_regs.setItem(0, 0, QTableWidgetItem("CPU RUNNING"))
            self.tbl_regs.setItem(0, 1, QTableWidgetItem("-"))
            self.tbl_regs.setItem(0, 2, QTableWidgetItem("-"))
            return

        if self.elf_parser:
            pc = int(regs.get("pc", 0)) & ~1
            file_path, line_num = self.elf_parser.get_line_by_pc(pc)
            if file_path and line_num:
                self.set_execution_location(file_path, line_num, follow=True)

        # 1. 刷新内核寄存器栏目
        self.tbl_regs.setRowCount(len(regs))
        for r_idx, name in enumerate(sorted(regs.keys())):
            val = regs[name]
            self.tbl_regs.setItem(r_idx, 0, QTableWidgetItem(name.upper()))
            self.tbl_regs.setItem(r_idx, 1, QTableWidgetItem(f"0x{val:08X}"))
            self.tbl_regs.setItem(r_idx, 2, QTableWidgetItem(str(val)))

        # 2. 调用核心算法解构 PC 栈关系
        frames = self.walk_stack(regs, stack_bytes)
        self.tbl_stack.setRowCount(len(frames))
        for f_idx, frame in enumerate(frames):
            self.tbl_stack.setItem(f_idx, 0, QTableWidgetItem(f"#{frame['num']}"))
            self.tbl_stack.setItem(f_idx, 1, QTableWidgetItem(frame['func']))
            self.tbl_stack.setItem(f_idx, 2, QTableWidgetItem(os.path.basename(frame['file'])))
            self.tbl_stack.setItem(f_idx, 3, QTableWidgetItem(str(frame['line']) if frame['line'] else "-"))
            self.tbl_stack.setItem(f_idx, 4, QTableWidgetItem(f"0x{frame['pc']:08X}"))
            
            # 将源路径和行号数据写入整行元组用于双击跳转
            for col in range(5):
                item = self.tbl_stack.item(f_idx, col)
                if item:
                    item.setData(Qt.ItemDataRole.UserRole, (frame['file'], frame['line']))

        # 自动切换到 Call Stack 选项卡
        self.show_debug_tool_window()
        self.activate_debug_widget(self.tbl_stack.parentWidget().parentWidget())

    def walk_stack(self, regs, stack_bytes):
        frames = []
        pc = regs.get("pc", 0)
        sp = regs.get("sp", 0)
        lr = regs.get("lr", 0)
        r7 = regs.get("r7", 0)

        # 默认当前停滞的 PC 为 Frame 0
        frames.append(pc)
        
        # 默认当前的 Link Register (即返回地址) 为 Frame 1
        if lr > 0 and (lr & ~1) != (pc & ~1):
            frames.append(lr)

        # 1. 尝试以 R7 Frame Pointer 进行链表迭代回溯 (前提是 RAM 指针有效)
        fp_walk_success = False
        if len(stack_bytes) >= 8 and sp > 0:
            curr_fp = r7
            for _ in range(15):
                # 计算在 512 字节栈缓冲的偏移
                offset = curr_fp - sp
                if 0 <= offset <= len(stack_bytes) - 8:
                    next_fp = int.from_bytes(stack_bytes[offset:offset+4], 'little')
                    next_pc = int.from_bytes(stack_bytes[offset+4:offset+8], 'little')
                    
                    # 验证栈指针增长的单调性以防死循环或打穿 RAM 边界
                    if next_fp > curr_fp and next_fp > 0x10000000 and next_pc > 0x08000000:
                        frames.append(next_pc)
                        curr_fp = next_fp
                        fp_walk_success = True
                    else:
                        break
                else:
                    break

        # 2. 如果 R7 回溯失败（由于 GCC `-fomit-frame-pointer` 优化导致 r7 被挪用作通用寄存器），
        # 启用启发式物理栈扫描 (Stack Scanning Heuristics)
        if not fp_walk_success and len(stack_bytes) >= 4 and sp > 0:
            # 扫描 SP 往上 512 字节范围内所有满足 Flash 地址范围且在 ELF 函数段内的字
            for i in range(0, len(stack_bytes) - 4, 4):
                val = int.from_bytes(stack_bytes[i:i+4], 'little')
                val_clean = val & ~1 # 清理 Thumb LSB
                
                if self.elf_parser:
                    func_name = self.elf_parser.get_function_by_pc(val_clean)
                    if func_name and val_clean not in frames:
                        # 确保不与已获取的 pc 或 lr 重复
                        frames.append(val)

        # 3. 关联映射 ELF DWARF 蓝图符号信息
        resolved = []
        for idx, f_pc in enumerate(frames):
            f_pc_clean = f_pc & ~1
            func_name = "unknown"
            file_name = "unknown"
            line_num = 0
            
            if self.elf_parser:
                func_name = self.elf_parser.get_function_by_pc(f_pc_clean) or f"0x{f_pc_clean:08X}"
                file_name, line_num = self.elf_parser.get_line_by_pc(f_pc_clean)
                if not file_name:
                    file_name = "unknown"
            
            resolved.append({
                'num': idx,
                'pc': f_pc_clean,
                'func': func_name,
                'file': file_name,
                'line': line_num
            })
        return resolved

    def on_stack_frame_double_clicked(self, idx):
        item = self.tbl_stack.item(idx.row(), idx.column())
        if not item: return
        
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data: return
        
        file_path, line_num = data
        if not file_path or file_path == "unknown": return
        self.open_source_location(file_path, line_num)

