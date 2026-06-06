import sys
import os
import multiprocessing

# 强制将当前主文件所在的目录注入到 sys.path 的最前端，确保在 Windows 各种执行环境下都可以稳定引用模块
base_dir = os.path.dirname(os.path.abspath(__file__))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from ui.window import DebuggerWindow

if __name__ == '__main__':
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
