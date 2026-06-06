DARK_THEME = """
QMainWindow, QWidget { background-color: #1e1e1e; color: #cccccc; font-family: 'Segoe UI', Arial, sans-serif; font-size: 10pt; }
QPushButton { background-color: #333333; border: 1px solid #3e3e42; border-radius: 4px; padding: 6px 14px; color: #cccccc; }
QPushButton:hover { background-color: #3e3e42; border-color: #007acc; }
QPushButton:pressed { background-color: #007acc; color: white; }
QLineEdit { background-color: #252526; border: 1px solid #3e3e42; border-radius: 4px; padding: 5px; color: #cccccc; }
QLineEdit:focus { border: 1px solid #007acc; }
QTableWidget, QTreeWidget { background-color: #1e1e1e; alternate-background-color: #252526; border: 1px solid #3e3e42; gridline-color: #3e3e42; color: #cccccc; outline: none; }
QHeaderView::section { background-color: #2d2d30; color: #cccccc; border: none; border-right: 1px solid #3e3e42; border-bottom: 1px solid #3e3e42; padding: 5px; font-weight: bold; }
QSplitter::handle { background-color: #3e3e42; margin: 2px; border-radius: 2px; }
QStatusBar { background-color: #007acc; color: white; }

QPushButton#btn_flash { background-color: #f59e0b; color: white; border: none; font-weight: bold; }
QPushButton#btn_flash:hover { background-color: #fbbf24; }
QPushButton#btn_reset { background-color: #0ea5e9; color: white; border: none; font-weight: bold; }
QPushButton#btn_reset:hover { background-color: #38bdf8; }
QPushButton#btn_halt { background-color: #a855f7; color: white; border: none; font-weight: bold; }
QPushButton#btn_halt:hover { background-color: #c084fc; }
QPushButton#btn_monitor { background-color: #2d2d30; color: #ef4444; border: 1px solid #ef4444; font-weight: bold; }
QPushButton#btn_monitor:hover { background-color: #3e3e42; }
QPushButton#btn_monitor_active { background-color: #ef4444; color: white; border: none; font-weight: bold; }
QPushButton#btn_monitor_active:hover { background-color: #f87171; }

QTabWidget::pane { border: 1px solid #3e3e42; background-color: #1e1e1e; }
QTabBar::tab {
    background-color: #252526; color: #858585; padding: 8px 16px;
    border: 1px solid #3e3e42; border-bottom: none; margin-right: 2px;
}
QTabBar::tab:hover { background-color: #2d2d30; color: #cccccc; }
QTabBar::tab:selected { background-color: #1e1e1e; color: #ffffff; border-bottom: 1px solid #1e1e1e; }
"""

LIGHT_THEME = """
QMainWindow, QWidget { background-color: #f8f9fa; color: #333333; font-family: 'Segoe UI', Arial, sans-serif; font-size: 10pt; }
QPushButton { background-color: #ffffff; border: 1px solid #d1d5db; border-radius: 4px; padding: 6px 14px; color: #333333; }
QPushButton:hover { background-color: #f3f4f6; border-color: #2563eb; }
QPushButton:pressed { background-color: #2563eb; color: white; }
QLineEdit { background-color: #ffffff; border: 1px solid #d1d5db; border-radius: 4px; padding: 5px; color: #333333; }
QLineEdit:focus { border: 1px solid #2563eb; }
QTableWidget, QTreeWidget { background-color: #ffffff; alternate-background-color: #f9fafb; border: 1px solid #d1d5db; gridline-color: #e5e7eb; color: #333333; outline: none; }
QHeaderView::section { background-color: #f3f4f6; color: #333333; border: none; border-right: 1px solid #d1d5db; border-bottom: 1px solid #d1d5db; padding: 5px; font-weight: bold;}
QSplitter::handle { background-color: #d1d5db; margin: 2px; border-radius: 2px; }
QStatusBar { background-color: #2563eb; color: white; }

QPushButton#btn_flash { background-color: #f59e0b; color: white; border: none; font-weight: bold; }
QPushButton#btn_flash:hover { background-color: #fbbf24; }
QPushButton#btn_reset { background-color: #0ea5e9; color: white; border: none; font-weight: bold; }
QPushButton#btn_reset:hover { background-color: #38bdf8; }
QPushButton#btn_halt { background-color: #a855f7; color: white; border: none; font-weight: bold; }
QPushButton#btn_halt:hover { background-color: #c084fc; }
QPushButton#btn_monitor { background-color: #ffffff; color: #dc2626; border: 1px solid #dc2626; font-weight: bold; }
QPushButton#btn_monitor:hover { background-color: #fee2e2; }
QPushButton#btn_monitor_active { background-color: #ef4444; color: white; border: none; font-weight: bold; }
QPushButton#btn_monitor_active:hover { background-color: #f87171; }

QTabWidget::pane { border: 1px solid #d1d5db; background-color: #ffffff; }
QTabBar::tab {
    background-color: #f3f4f6; color: #6b7280; padding: 8px 16px;
    border: 1px solid #d1d5db; border-bottom: none; margin-right: 2px;
}
QTabBar::tab:hover { background-color: #e5e7eb; color: #111827; }
QTabBar::tab:selected { background-color: #ffffff; color: #111827; border-bottom: 1px solid #ffffff; }
"""
