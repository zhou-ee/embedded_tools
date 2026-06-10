import sys
import os
import multiprocessing

# 强制将当前主文件所在的目录注入到 sys.path 的最前端，确保在 Windows 各种执行环境下都可以稳定引用模块
base_dir = os.path.dirname(os.path.abspath(__file__))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

if __name__ == '__main__':
    multiprocessing.freeze_support()

    if "--flash-helper" in sys.argv:
        from workers.flasher import run_pyocd_flash_helper

        index = sys.argv.index("--flash-helper")
        payload = sys.argv[index + 1] if index + 1 < len(sys.argv) else ""
        sys.exit(run_pyocd_flash_helper(payload))

    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from ui.window import DebuggerWindow

    # Windows 多进程必备，防止无限递归生成子进程
    multiprocessing.freeze_support()

    # 高分屏 DPI 适配
    if hasattr(Qt.HighDpiScaleFactorRoundingPolicy, 'PassThrough'):
        os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    
    # 强制启用扁平化现代 Fusion 渲染引擎
    app.setStyle("Fusion")

    window = DebuggerWindow()
    window.show()
    sys.exit(app.exec())
