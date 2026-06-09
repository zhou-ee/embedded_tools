from ui.build_flash_mixins import BuildFlashMixin
from ui.elf_symbol_mixins import ElfSymbolMixin
from ui.debug_control_mixins import DebugControlMixin
from ui.scope_bridge_mixins import ScopeBridgeMixin
from ui.breakpoint_manager_mixins import BreakpointManagerMixin
from ui.stack_trace_mixins import StackTraceMixin
from ui.lifecycle_mixins import LifecycleMixin


class RuntimeWorkflowMixin(
    BuildFlashMixin,
    ElfSymbolMixin,
    DebugControlMixin,
    ScopeBridgeMixin,
    BreakpointManagerMixin,
    StackTraceMixin,
    LifecycleMixin,
):
    pass