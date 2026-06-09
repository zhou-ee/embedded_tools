import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPalette, QColor
from ui.styles import DARK_THEME, LIGHT_THEME

class ThemeManager:
    @staticmethod
    def apply_theme(window, is_dark_mode):
        app = QApplication.instance()
        app.setProperty("is_dark_mode", is_dark_mode)

        if is_dark_mode:
            window.setStyleSheet(DARK_THEME)
            if hasattr(window, 'btn_theme'):
                window.btn_theme.setText("Light")
                window.btn_theme.setToolTip("Switch to Light Theme")
            dark_palette = QPalette()
            dark_palette.setColor(QPalette.ColorRole.Window, QColor(30, 30, 30))
            app.setPalette(dark_palette)
        else:
            window.setStyleSheet(LIGHT_THEME)
            if hasattr(window, 'btn_theme'):
                window.btn_theme.setText("Dark")
                window.btn_theme.setToolTip("Switch to Dark Theme")
            app.setPalette(window.default_palette)

        ThemeManager.update_title_bar(window, is_dark_mode)

    @staticmethod
    def update_title_bar(window, is_dark_mode):
        if os.name != 'nt':
            return
        import ctypes
        try:
            hwnd = int(window.winId())
            set_window_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute

            mode = ctypes.c_int(1 if is_dark_mode else 0)
            set_window_attribute(hwnd, 20, ctypes.byref(mode), ctypes.sizeof(mode))
            set_window_attribute(hwnd, 19, ctypes.byref(mode), ctypes.sizeof(mode))

            if is_dark_mode:
                bg_color = ctypes.c_int(0x00342C28)
                text_color = ctypes.c_int(0x00BFB2AB)
            else:
                bg_color = ctypes.c_int(0x00F4F4F4)
                text_color = ctypes.c_int(0x00423A38)

            set_window_attribute(hwnd, 35, ctypes.byref(bg_color), ctypes.sizeof(bg_color))
            set_window_attribute(hwnd, 36, ctypes.byref(text_color), ctypes.sizeof(text_color))

            ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)
        except Exception:
            pass
