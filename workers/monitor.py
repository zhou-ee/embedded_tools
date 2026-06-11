from queue import Empty
from PyQt6.QtCore import QThread, pyqtSignal
from multiprocessing import Queue
from workers.proc_worker import (
    MonitorProcess, CMD_STOP, CMD_CONNECT, CMD_HALT_RESUME,
    CMD_WRITE_MEM, CMD_UPDATE_TARGETS, CMD_RESET,
    CMD_UPDATE_SCOPE_TARGETS, CMD_SET_SCOPE_FREQ,
    CMD_SET_BREAKPOINT, CMD_UPDATE_BREAKPOINT, CMD_REMOVE_BREAKPOINT,
    CMD_READ_REGS_AND_STACK, CMD_CONTINUE, CMD_HALT, CMD_STEP_INTO,
    CMD_STEP_OVER, CMD_STEP_OUT, CMD_UPDATE_ELF_PATH, CMD_UPDATE_SVD_PLAN,
    CMD_READ_SVD_REGISTERS
)


class MonitorEngine(QThread):
    sig_data = pyqtSignal(dict, dict)
    sig_status = pyqtSignal(str)
    sig_error = pyqtSignal(str)
    sig_engine_stopped = pyqtSignal()
    sig_breakpoint_hit = pyqtSignal(dict)
    sig_svd_registers = pyqtSignal(object)
    sig_target_state = pyqtSignal(bool)
    
    # 新增信号：将寄存器和栈信息发回 UI
    sig_regs_and_stack = pyqtSignal(object, bytes)

    def __init__(self, scope_data_queue, backend_config):
        super().__init__()
        self.backend_config = backend_config
        self.cmd_queue = Queue()
        self.result_queue = Queue()
        self.scope_data_queue = scope_data_queue
        self._req_stop = False
        self._process_ref = None

    def run(self):
        self._req_stop = False
        process = MonitorProcess(self.cmd_queue, self.result_queue,
                                 self.scope_data_queue, self.backend_config)
        self._process_ref = process

        try:
            process.start()
            pid = getattr(process, "pid", None)
            if pid:
                self.sig_status.emit(f"Monitor process started (pid={pid})")
            else:
                self.sig_status.emit("Monitor process started")
            self.sig_status.emit("Sending target connect request...")
            self.cmd_queue.put((CMD_CONNECT, None))

            while not self._req_stop:
                try:
                    # 使用较小的 timeout 保证响应灵敏
                    msg_type, payload = self.result_queue.get(timeout=0.01)

                    if msg_type == 'DATA':
                        self.sig_data.emit(*payload)
                    elif msg_type == 'STATUS':
                        self.sig_status.emit(payload)
                    elif msg_type == 'ERROR':
                        self.sig_error.emit(payload)
                    elif msg_type == 'REGS_AND_STACK':
                        # 发送 (regs_dict, stack_bytes)
                        self.sig_regs_and_stack.emit(*payload)
                    elif msg_type == 'BREAKPOINT_HIT':
                        self.sig_breakpoint_hit.emit(payload)
                    elif msg_type == 'SVD_REGISTERS':
                        self.sig_svd_registers.emit(payload)
                    elif msg_type == 'TARGET_STATE':
                        self.sig_target_state.emit(bool(payload))

                except Empty:
                    pass
                except Exception as e:
                    self.sig_error.emit(f"Monitor message error: {e}")

                if not process.is_alive():
                    self.sig_error.emit("Monitor process crashed unexpectedly.")
                    break

        except Exception as e:
            self.sig_error.emit(f"Engine Bridge Error: {e}")

        finally:
            if process.is_alive():
                self.cmd_queue.put((CMD_STOP, None))
                process.join(timeout=2.0)
                if process.is_alive():
                    process.terminate()

            self._process_ref = None
            self.sig_engine_stopped.emit()

    def stop_engine(self):
        self._req_stop = True

    def update_targets(self, symbol_list):
        self.cmd_queue.put((CMD_UPDATE_TARGETS, symbol_list))

    def trigger_reset(self):
        self.cmd_queue.put((CMD_RESET, None))

    def toggle_halt(self):
        self.cmd_queue.put((CMD_HALT_RESUME, None))

    def continue_run(self):
        self.cmd_queue.put((CMD_CONTINUE, None))

    def halt_target(self):
        self.cmd_queue.put((CMD_HALT, None))

    def step_into(self):
        self.cmd_queue.put((CMD_STEP_INTO, None))

    def step_over(self):
        self.cmd_queue.put((CMD_STEP_OVER, None))

    def step_out(self):
        self.cmd_queue.put((CMD_STEP_OUT, None))

    def enqueue_write(self, addr, data: bytes):
        self.cmd_queue.put((CMD_WRITE_MEM, (addr, data)))

    def update_scope_targets(self, symbol_list):
        self.cmd_queue.put((CMD_UPDATE_SCOPE_TARGETS, symbol_list))

    def set_scope_freq(self, freq):
        self.cmd_queue.put((CMD_SET_SCOPE_FREQ, freq))

    # 新增：向后台下发断点命令和读取寄存器命令
    def set_breakpoint(self, breakpoint):
        self.cmd_queue.put((CMD_SET_BREAKPOINT, breakpoint))

    def update_breakpoint(self, breakpoint):
        self.cmd_queue.put((CMD_UPDATE_BREAKPOINT, breakpoint))

    def remove_breakpoint(self, addr):
        self.cmd_queue.put((CMD_REMOVE_BREAKPOINT, addr))

    def read_regs_and_stack(self):
        self.cmd_queue.put((CMD_READ_REGS_AND_STACK, None))

    def update_elf_path(self, elf_path):
        self.cmd_queue.put((CMD_UPDATE_ELF_PATH, elf_path))

    def update_svd_plan(self, plan):
        self.cmd_queue.put((CMD_UPDATE_SVD_PLAN, plan))

    def read_svd_registers(self):
        self.cmd_queue.put((CMD_READ_SVD_REGISTERS, None))
