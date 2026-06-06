import math
import csv
import sys
import os
from datetime import datetime
from collections import deque
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QSpinBox, QLabel, QApplication, QSpacerItem, QSizePolicy, QCheckBox,
    QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt, QTimer, QRectF, pyqtSignal, QPointF, QThread
from PyQt6.QtGui import QPainter, QPen, QColor, QPainterPath, QFont

# 将基础目录加入 sys.path 以防子进程找不到 ui 模块
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

from ui.theme_manager import ThemeManager


def check_bandwidth_feasibility(addr_size_list, freq):
    if not addr_size_list:
        return True
    sorted_items = sorted(addr_size_list, key=lambda x: x[0])
    total_bytes = 0
    num_blocks = 1
    curr_start = sorted_items[0][0]
    curr_end = curr_start + max(4, sorted_items[0][1])

    for addr, size in sorted_items[1:]:
        s = max(4, size)
        if addr - curr_end <= 256:
            curr_end = max(curr_end, addr + s)
        else:
            total_bytes += (curr_end - curr_start)
            curr_start = addr
            curr_end = addr + s
            num_blocks += 1
    total_bytes += (curr_end - curr_start)

    virtual_bytes_per_read = total_bytes + (num_blocks * 375)
    return (virtual_bytes_per_read * freq) <= 750000


class ScopeDataReceiver(QThread):
    sig_batch = pyqtSignal(list)
    sig_symbols = pyqtSignal(dict)
    sig_theme = pyqtSignal(bool)

    def __init__(self, data_q):
        super().__init__()
        self.data_q = data_q
        self._running = True

    def run(self):
        while self._running:
            try:
                msg_type, payload = self.data_q.get(timeout=0.1)
                if msg_type == 'DATA':
                    self.sig_batch.emit(payload)
                elif msg_type == 'SYMBOLS':
                    self.sig_symbols.emit(payload)
                elif msg_type == 'THEME':
                    self.sig_theme.emit(payload)
            except Exception:
                pass

    def stop(self):
        self._running = False


class ModernScopeWidget(QWidget):
    sig_state_changed = pyqtSignal(bool, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setMouseTracking(True)

        self.max_buffer = 50000
        self.view_width_pts = 1000.0

        self.timestamps = deque(maxlen=self.max_buffer)
        self.curves = {}
        self.symbols_info = {}

        self.colors = [
            QColor("#00E5FF"), QColor("#FF0055"), QColor("#39FF14"),
            QColor("#FFE600"), QColor("#B000FF"), QColor("#FFFFFF")
        ]
        self.color_map = {}
        self.paused = False

        self.margin_left = 80
        self.margin_bottom = 35
        self.margin_top = 20
        self.margin_right = 20

        self.follow_latest = True
        self.exact_view_offset = 0.0

        self.auto_range = True
        self.manual_y_min = 0.0
        self.manual_y_max = 100.0

        self.is_dragging = False
        self.last_mouse_pos = QPointF()

        self.render_timer = QTimer(self)
        self.render_timer.timeout.connect(self.update)
        self.render_timer.start(20)

    def update_symbols(self, sym_dict):
        self.symbols_info = sym_dict

    def add_data_batch(self, batch_list):
        if self.paused: return
        new_count = len(batch_list)
        if new_count == 0: return

        for ts, data_dict in batch_list:
            self.timestamps.append(ts)
            for addr in data_dict.keys():
                if addr not in self.curves:
                    self.curves[addr] = deque(
                        [float('nan')] * (len(self.timestamps) - 1),
                        maxlen=self.max_buffer)
                    self.color_map[addr] = self.colors[
                        len(self.curves) % len(self.colors)]

            for addr in list(self.curves.keys()):
                val = data_dict.get(addr, float('nan'))
                try:
                    v = float(val)
                    if math.isinf(v): v = float('nan')
                    self.curves[addr].append(v)
                except:
                    self.curves[addr].append(float('nan'))

        if not self.follow_latest:
            self.exact_view_offset += new_count

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = True
            self.last_mouse_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.is_dragging:
            dx = event.position().x() - self.last_mouse_pos.x()
            dy = event.position().y() - self.last_mouse_pos.y()

            plot_w = self.width() - self.margin_left - self.margin_right
            plot_h = self.height() - self.margin_top - self.margin_bottom

            if plot_w > 0:
                points_per_pixel = self.view_width_pts / plot_w
                self.exact_view_offset += dx * points_per_pixel

                max_offset = float(len(self.timestamps)) + self.view_width_pts
                min_offset = -self.view_width_pts
                self.exact_view_offset = max(min_offset,
                                             min(self.exact_view_offset,
                                                 max_offset))

                if abs(self.exact_view_offset) > 0.001 and self.follow_latest:
                    self.follow_latest = False
                    self.sig_state_changed.emit(self.follow_latest,
                                                self.auto_range)

            if plot_h > 0:
                self.auto_range = False
                self.sig_state_changed.emit(self.follow_latest, self.auto_range)
                range_y = self.manual_y_max - self.manual_y_min
                delta_val = (dy / plot_h) * range_y
                self.manual_y_max += delta_val
                self.manual_y_min += delta_val

            self.last_mouse_pos = event.position()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = False
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0: return

        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            factor = 1.1 if delta < 0 else (1.0 / 1.1)
            self.view_width_pts = max(2.0, min(float(self.max_buffer),
                                               self.view_width_pts * factor))
        else:
            self.auto_range = False
            factor = 1.1 if delta < 0 else (1.0 / 1.1)
            range_y = self.manual_y_max - self.manual_y_min
            center_y = (self.manual_y_max + self.manual_y_min) / 2.0
            new_range = max(1e-6, range_y * factor)
            self.manual_y_min = center_y - (new_range / 2.0)
            self.manual_y_max = center_y + (new_range / 2.0)
            self.sig_state_changed.emit(self.follow_latest, self.auto_range)

    def mouseDoubleClickEvent(self, event):
        self.auto_range = True
        self.follow_latest = True
        self.exact_view_offset = 0.0
        self.sig_state_changed.emit(self.follow_latest, self.auto_range)
        self.update()

    def _format_value(self, val):
        if val == 0: return "0"
        abs_v = abs(val)
        if abs_v >= 1e6 or abs_v < 1e-2: return f"{val:.2e}"
        if abs_v >= 1000: return f"{val:.0f}"
        return f"{val:.2f}"

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            app = QApplication.instance()
            is_dark = bool(app.property("is_dark_mode")) if app else True

            bg_color = QColor("#0A0A0C") if is_dark else QColor("#F8F9FA")
            grid_color = QColor("#1E1E24") if is_dark else QColor("#E9ECEF")
            axis_color = QColor("#495057") if is_dark else QColor("#ADB5BD")
            text_color = QColor("#ADB5BD") if is_dark else QColor("#495057")

            painter.fillRect(self.rect(), bg_color)

            w = self.width()
            h = self.height()
            plot_w = w - self.margin_left - self.margin_right
            plot_h = h - self.margin_top - self.margin_bottom
            if plot_w <= 0 or plot_h <= 0: return

            total_pts = len(self.timestamps)
            if total_pts < 2: return

            if self.follow_latest:
                self.exact_view_offset = 0.0

            max_offset = float(total_pts) + self.view_width_pts
            min_offset = -self.view_width_pts
            self.exact_view_offset = max(min_offset, min(self.exact_view_offset,
                                                         max_offset))

            end_idx_float = float(total_pts) - self.exact_view_offset
            start_idx_float = end_idx_float - self.view_width_pts

            start_idx = max(0, int(math.floor(start_idx_float)))
            end_idx = max(0, min(total_pts, int(math.ceil(end_idx_float))))
            if start_idx > end_idx: start_idx = end_idx

            visible_data = {}
            all_vis_vals = []
            for addr, dq in self.curves.items():
                full_list = list(dq)
                sliced = full_list[start_idx:end_idx]
                visible_data[addr] = sliced
                all_vis_vals.extend([v for v in sliced if not math.isnan(v)])

            if self.auto_range:
                if not all_vis_vals:
                    v_min, v_max = 0.0, 100.0
                else:
                    v_min, v_max = min(all_vis_vals), max(all_vis_vals)
                    if v_min == v_max:
                        v_min -= 1.0
                        v_max += 1.0
                    else:
                        pad = (v_max - v_min) * 0.1
                        v_min -= pad
                        v_max += pad
                self.manual_y_min, self.manual_y_max = v_min, v_max
            else:
                v_min, v_max = self.manual_y_min, self.manual_y_max

            range_y = v_max - v_min
            if range_y < 1e-9: range_y = 1.0
            scale_y = plot_h / range_y

            painter.setFont(QFont("Consolas", 8))

            h_divs = 8
            for i in range(h_divs + 1):
                y_pos = self.margin_top + (i * plot_h / h_divs)
                val = v_max - (i * range_y / h_divs)
                painter.setPen(QPen(grid_color, 1, Qt.PenStyle.SolidLine))
                painter.drawLine(self.margin_left, int(y_pos),
                                 w - self.margin_right, int(y_pos))
                painter.setPen(text_color)
                painter.drawText(
                    QRectF(0, y_pos - 10, self.margin_left - 8, 20),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    self._format_value(val))

            if total_pts >= 2:
                dt = self.timestamps[-1] - self.timestamps[0]
                avg_rate = total_pts / dt if dt > 0 else 50.0
            else:
                avg_rate = 50.0

            time_start = (start_idx_float - total_pts) / avg_rate
            time_end = (end_idx_float - total_pts) / avg_rate
            time_span = time_end - time_start

            v_divs = 10
            for i in range(v_divs + 1):
                x_pos = self.margin_left + (i * plot_w / v_divs)
                painter.setPen(QPen(grid_color, 1, Qt.PenStyle.SolidLine))
                painter.drawLine(int(x_pos), self.margin_top, int(x_pos),
                                 h - self.margin_bottom)
                t_val = time_start + i * (time_span / v_divs)
                painter.setPen(text_color)
                painter.drawText(
                    QRectF(x_pos - 30, h - self.margin_bottom + 5, 60, 20),
                    Qt.AlignmentFlag.AlignCenter, f"{t_val:+.2f}s")

            painter.setPen(QPen(axis_color, 2))
            painter.drawLine(self.margin_left, self.margin_top,
                             self.margin_left, h - self.margin_bottom)
            painter.drawLine(self.margin_left, h - self.margin_bottom,
                             w - self.margin_right, h - self.margin_bottom)

            painter.setClipRect(self.margin_left, self.margin_top, plot_w,
                                plot_h)
            step_x = plot_w / self.view_width_pts

            for addr, data in visible_data.items():
                data_len = len(data)
                if data_len < 2: continue

                raw_color = self.color_map.get(addr, QColor(255, 255, 255))
                base_color = QColor(raw_color)
                if not is_dark: base_color = base_color.darker(150)

                path = QPainterPath()
                first_pt = True

                # 【极限抽稀降采样】：降低重绘压力
                step = max(1, int(data_len / (plot_w * 2.0)))

                if step <= 1:
                    for i, val in enumerate(data):
                        if math.isnan(val):
                            first_pt = True
                            continue

                        global_idx = start_idx + i
                        x = self.margin_left + (
                                    global_idx - start_idx_float) * step_x
                        y_calc = self.margin_top + plot_h - (
                                    val - v_min) * scale_y
                        y = max(-5000, min(plot_h + 5000,
                                           int(y_calc))) if math.isfinite(
                            y_calc) else 0

                        if first_pt:
                            path.moveTo(x, y)
                            first_pt = False
                        else:
                            path.lineTo(x, y)
                else:
                    for i in range(0, data_len, step):
                        block = data[i:i + step]
                        valid_block = [v for v in block if not math.isnan(v)]
                        if not valid_block:
                            first_pt = True
                            continue

                        b_min, b_max = min(valid_block), max(valid_block)
                        global_idx = start_idx + i + (step / 2.0)
                        x = self.margin_left + (
                                    global_idx - start_idx_float) * step_x

                        y1_calc = self.margin_top + plot_h - (
                                    b_min - v_min) * scale_y
                        y2_calc = self.margin_top + plot_h - (
                                    b_max - v_min) * scale_y
                        y1 = max(-5000, min(plot_h + 5000,
                                            int(y1_calc))) if math.isfinite(
                            y1_calc) else 0
                        y2 = max(-5000, min(plot_h + 5000,
                                            int(y2_calc))) if math.isfinite(
                            y2_calc) else 0

                        if first_pt:
                            path.moveTo(x, y1)
                            path.lineTo(x, y2)
                            first_pt = False
                        else:
                            path.lineTo(x, y1)
                            path.lineTo(x, y2)

                if is_dark and step <= 2:
                    glow_color = QColor(base_color)
                    glow_color.setAlpha(40)
                    painter.setPen(QPen(glow_color, 6, Qt.PenStyle.SolidLine,
                                        Qt.PenCapStyle.RoundCap,
                                        Qt.PenJoinStyle.RoundJoin))
                    painter.drawPath(path)

                painter.setPen(QPen(base_color, 2, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap,
                                    Qt.PenJoinStyle.RoundJoin))
                painter.drawPath(path)

            painter.setClipping(False)

            legend_x = self.margin_left + 15
            legend_y_start = self.margin_top + 15

            status_text = []
            if self.follow_latest:
                status_text.append("✅ Follow Latest")
            else:
                status_text.append("🚫 Man-Pan (X)")

            if self.auto_range:
                status_text.append("✅ Auto Range")
            else:
                status_text.append("🚫 Man-Zoom (Y)")

            painter.setPen(QColor("#FFCC00") if not (
                        self.auto_range and self.follow_latest) else text_color)
            painter.drawText(self.margin_left + plot_w - 200,
                             self.margin_top - 5, " | ".join(status_text))

            for idx, (addr, data) in enumerate(visible_data.items()):
                if not data: continue
                info = self.symbols_info.get(addr, {})
                name = info.get('name', f"0x{addr:X}")

                raw_c = self.color_map.get(addr, QColor(255, 255, 255))
                color = QColor(raw_c)
                if not is_dark: color = color.darker(150)

                rect = QRectF(legend_x, legend_y_start + idx * 22, 220, 18)
                bg_brush = QColor("#000000") if is_dark else QColor("#FFFFFF")
                bg_brush.setAlpha(150)
                painter.fillRect(rect, bg_brush)

                painter.setPen(color)
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))

                last_valid = float('nan')
                for v in reversed(data):
                    if not math.isnan(v):
                        last_valid = v
                        break

                painter.drawText(rect.adjusted(5, 0, 0, 0),
                                 Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                 f"■ {name}: {self._format_value(last_valid) if not math.isnan(last_valid) else 'NaN'}")

        finally:
            painter.end()


class ScopeWindow(QMainWindow):
    def __init__(self, data_q, cmd_q, init_dark):
        super().__init__()
        self.cmd_q = cmd_q
        self.setWindowTitle("Embedded Tool - Oscilloscope")
        self.resize(1000, 550)
        self.default_palette = QApplication.palette()
        self.current_freq = 50

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QVBoxLayout(main_widget)

        tool_layout = QHBoxLayout()

        self.chk_follow = QCheckBox("Follow Latest (X)")
        self.chk_follow.setChecked(True)
        self.chk_follow.stateChanged.connect(self.on_follow_toggled)

        self.btn_auto = QPushButton("🔄 Auto Range (Y)")
        self.btn_auto.clicked.connect(self.force_auto_range)

        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_pause.setCheckable(True)
        self.btn_pause.clicked.connect(self.on_pause)

        self.spin_freq = QSpinBox()
        self.spin_freq.setRange(10, 1000)
        self.spin_freq.setValue(50)
        self.spin_freq.setSuffix(" Hz")
        self.spin_freq.setSingleStep(50)
        self.btn_apply = QPushButton("⚡ Set Freq")
        self.btn_apply.clicked.connect(self.apply_freq)

        self.btn_clear = QPushButton("🗑 Clear")
        self.btn_clear.clicked.connect(self.clear_data)

        self.btn_export = QPushButton("💾 Export CSV")
        self.btn_export.clicked.connect(self.export_csv)

        self.btn_help = QPushButton("💡 Help")
        self.btn_help.clicked.connect(self.show_help)

        tool_layout.addWidget(self.chk_follow)
        tool_layout.addWidget(self.btn_auto)
        tool_layout.addSpacing(15)
        tool_layout.addWidget(QLabel("Rate:"))
        tool_layout.addWidget(self.spin_freq)
        tool_layout.addWidget(self.btn_apply)

        spacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding,
                             QSizePolicy.Policy.Minimum)
        tool_layout.addItem(spacer)

        tool_layout.addWidget(self.btn_help)
        tool_layout.addWidget(self.btn_export)
        tool_layout.addWidget(self.btn_clear)
        tool_layout.addWidget(self.btn_pause)

        layout.addLayout(tool_layout)

        self.scope = ModernScopeWidget()
        layout.addWidget(self.scope)
        self.scope.sig_state_changed.connect(self.on_scope_state_changed)

        self.receiver = ScopeDataReceiver(data_q)
        self.receiver.sig_batch.connect(self.scope.add_data_batch)
        self.receiver.sig_symbols.connect(self.scope.update_symbols)
        self.receiver.sig_theme.connect(self.update_theme)
        self.receiver.start()

        self.update_theme(init_dark)

    def show_help(self):
        msg = (
            "<h3>Scope Controls & Shortcuts</h3>"
            "<ul>"
            "<li><b>Left Click + Drag:</b> Pan the canvas freely (Disables Follow/Auto-Range).</li>"
            "<li><b>Mouse Wheel:</b> Zoom In/Out on the Y-Axis Amplitude.</li>"
            "<li><b>Shift + Mouse Wheel:</b> Zoom In/Out on the X-Axis Time Base.</li>"
            "<li><b>Double Click:</b> Instantly snap back to 'Follow Latest' & 'Auto Range' mode.</li>"
            "</ul><hr>"
            "<i>Note: USB reading combines closely spaced memory addresses into single block reads. Maximum frequency is physically limited by 6Mbps bandwidth.</i>"
        )
        QMessageBox.information(self, "Oscilloscope Guide", msg)

    def on_follow_toggled(self, state):
        self.scope.follow_latest = bool(state)
        self.chk_follow.setChecked(bool(state))
        self.scope.update()

    def force_auto_range(self):
        self.scope.auto_range = True
        self.scope.update()

    def on_scope_state_changed(self, follow, auto_y):
        self.chk_follow.blockSignals(True)
        self.chk_follow.setChecked(follow)
        self.chk_follow.blockSignals(False)

    def on_pause(self, checked):
        self.scope.paused = checked
        self.btn_pause.setText("▶ Resume" if checked else "⏸ Pause")

    def apply_freq(self):
        freq = self.spin_freq.value()
        addr_size_list = [(addr, info['size']) for addr, info in
                          self.scope.symbols_info.items()]

        # 频率拦截防护
        if not check_bandwidth_feasibility(addr_size_list, freq):
            QMessageBox.warning(self, "Bandwidth Limit Exceeded",
                                "This frequency exceeds the 6Mbps USB physical bandwidth limit for the current variables.\n\n"
                                "Tip: Try removing some distantly allocated variables first.")
            self.spin_freq.setValue(self.current_freq)
            return

        self.current_freq = freq
        self.cmd_q.put(('SET_FREQ', freq))

    def clear_data(self):
        self.scope.timestamps.clear()
        self.scope.curves.clear()
        self.scope.exact_view_offset = 0.0
        self.scope.update()

    def export_csv(self):
        if not self.scope.timestamps: return
        was_paused = self.scope.paused
        self.scope.paused = True

        try:
            path, _ = QFileDialog.getSaveFileName(self,
                                                  "Export Oscilloscope Data",
                                                  "", "CSV Files (*.csv)")
            if not path: return

            try:
                addrs = list(self.scope.curves.keys())
                names = [
                    self.scope.symbols_info.get(a, {}).get('name', f"0x{a:X}")
                    for a in addrs]

                with open(path, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    header = ["Timestamp", "Time(s)"] + names
                    writer.writerow(header)

                    ts_list = list(self.scope.timestamps)
                    curves_lists = {a: list(self.scope.curves[a]) for a in
                                    addrs}

                    if not ts_list: return
                    t0 = ts_list[0]

                    for i in range(len(ts_list)):
                        t = ts_list[i]
                        seconds = int(t)
                        fraction = t - seconds
                        dt_str = datetime.fromtimestamp(seconds).strftime(
                            '%Y-%m-%d %H:%M:%S') + f"{fraction:.8f}"[1:]

                        row = [dt_str, f"{t - t0:.8f}"]

                        for a in addrs:
                            if i < len(curves_lists[a]):
                                val = curves_lists[a][i]
                                row.append(
                                    f"{val:.8g}" if not math.isnan(val) else "")
                            else:
                                row.append("")
                        writer.writerow(row)

                QMessageBox.information(self, "Success",
                                        f"Data exported successfully to:\n{path}")
            except PermissionError:
                QMessageBox.warning(self, "Permission Denied",
                                    "Cannot write to file.\nPlease ensure it is not open in Excel or another program.")
            except Exception as e:
                QMessageBox.critical(self, "Export Error",
                                     f"Failed to export CSV:\n{str(e)}")
        finally:
            self.scope.paused = was_paused

    def update_theme(self, is_dark):
        ThemeManager.apply_theme(self, is_dark)
        app = QApplication.instance()
        if app: app.setProperty("is_dark_mode", is_dark)
        self.scope.update()

    def closeEvent(self, event):
        self.receiver.stop()
        self.receiver.wait()
        self.cmd_q.put(('CLOSED', None))
        super().closeEvent(event)


def run_scope_app(data_q, cmd_q, is_dark):
    # 注入基础路径防崩
    import sys
    import os
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)

    if hasattr(Qt.HighDpiScaleFactorRoundingPolicy, 'PassThrough'):
        os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = ScopeWindow(data_q, cmd_q, is_dark)
    window.show()
    sys.exit(app.exec())
