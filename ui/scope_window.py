import math
import csv
import sys
import os
from datetime import datetime
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QSpinBox, QLabel, QApplication, QSpacerItem, QSizePolicy, QCheckBox,
    QFileDialog, QMessageBox, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QHeaderView, QFrame, QSplitter, QGridLayout
)
from PyQt6.QtCore import Qt, QTimer, QRectF, pyqtSignal, QPointF, QThread
from PyQt6.QtGui import QPainter, QPen, QColor, QPainterPath, QFont, QBrush, QFontMetrics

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
    sig_reset = pyqtSignal()

    def __init__(self, data_q, session_id=0):
        super().__init__()
        self.data_q = data_q
        self._running = True
        try:
            self.session_id = int(session_id)
        except (TypeError, ValueError):
            self.session_id = 0

    def _unpack_message(self, message):
        if not isinstance(message, tuple) or not message:
            return None, None, None
        if len(message) == 2:
            return message[0], None, message[1]
        if len(message) >= 3:
            return message[0], message[1], message[2]
        return None, None, None

    def run(self):
        while self._running:
            try:
                msg_type, session_id, payload = self._unpack_message(
                    self.data_q.get(timeout=0.1)
                )
                if msg_type is None:
                    continue
                if session_id is not None:
                    try:
                        if int(session_id) != self.session_id:
                            continue
                    except (TypeError, ValueError):
                        continue
                if msg_type == 'DATA':
                    self.sig_batch.emit(payload)
                elif msg_type == 'SYMBOLS':
                    self.sig_symbols.emit(payload)
                elif msg_type == 'THEME':
                    self.sig_theme.emit(payload)
                elif msg_type == 'RESET':
                    self.sig_reset.emit()
            except Exception:
                pass

    def stop(self):
        self._running = False


class ModernScopeWidget(QWidget):
    sig_state_changed = pyqtSignal(bool, bool)
    sig_cursor_changed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setMouseTracking(True)

        self.max_buffer = 50000
        self.view_width_pts = 1000.0

        self.timestamps = []
        self.curves = {}
        self.symbols_info = {}
        self.latest_values = {}
        self.curve_visibility = {}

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
        self._hover_pos = None
        self._hover_state = None
        self._render_pending = True

        self.render_timer = QTimer(self)
        self.render_timer.timeout.connect(self._flush_render)
        self.render_timer.start(33)

    def request_render(self):
        self._render_pending = True

    def _flush_render(self):
        if not self._render_pending:
            return
        self._render_pending = False
        self.update()

    def _plot_rect(self):
        return QRectF(
            self.margin_left,
            self.margin_top,
            max(0, self.width() - self.margin_left - self.margin_right),
            max(0, self.height() - self.margin_top - self.margin_bottom),
        )

    def _clamp(self, value, low, high):
        return max(low, min(value, high))

    def _format_timestamp(self, ts):
        try:
            return datetime.fromtimestamp(float(ts)).strftime("%H:%M:%S.%f")[:-3]
        except Exception:
            return "-"

    def _build_view_state(self):
        w = self.width()
        h = self.height()
        plot_w = w - self.margin_left - self.margin_right
        plot_h = h - self.margin_top - self.margin_bottom
        if plot_w <= 0 or plot_h <= 0:
            return None

        total_pts = len(self.timestamps)
        if total_pts < 1:
            return None

        if self.follow_latest:
            self.exact_view_offset = 0.0

        max_offset = float(total_pts) + self.view_width_pts
        min_offset = -self.view_width_pts
        self.exact_view_offset = self._clamp(self.exact_view_offset, min_offset, max_offset)

        end_idx_float = float(total_pts) - self.exact_view_offset
        start_idx_float = end_idx_float - self.view_width_pts

        start_idx = max(0, int(math.floor(start_idx_float)))
        end_idx = max(0, min(total_pts, int(math.ceil(end_idx_float))))
        if start_idx > end_idx:
            start_idx = end_idx

        visible_data = {}
        has_visible_value = False
        auto_min = 0.0
        auto_max = 0.0
        for addr, values in self._visible_curves():
            sliced = values[start_idx:end_idx]
            visible_data[addr] = sliced
            for value in sliced:
                if math.isnan(value):
                    continue
                if not has_visible_value:
                    auto_min = auto_max = value
                    has_visible_value = True
                else:
                    auto_min = min(auto_min, value)
                    auto_max = max(auto_max, value)

        if self.auto_range:
            if not has_visible_value:
                v_min, v_max = 0.0, 100.0
            else:
                v_min, v_max = auto_min, auto_max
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
        if range_y < 1e-9:
            range_y = 1.0

        if total_pts >= 2:
            dt = self.timestamps[-1] - self.timestamps[0]
            avg_rate = total_pts / dt if dt > 0 else 50.0
        else:
            avg_rate = 50.0

        return {
            "w": w,
            "h": h,
            "plot_w": plot_w,
            "plot_h": plot_h,
            "total_pts": total_pts,
            "start_idx_float": start_idx_float,
            "end_idx_float": end_idx_float,
            "start_idx": start_idx,
            "end_idx": end_idx,
            "visible_data": visible_data,
            "v_min": v_min,
            "v_max": v_max,
            "range_y": range_y,
            "scale_y": plot_h / range_y,
            "avg_rate": avg_rate,
            "time_start": (start_idx_float - total_pts) / avg_rate,
            "time_end": (end_idx_float - total_pts) / avg_rate,
            "step_x": plot_w / self.view_width_pts if self.view_width_pts > 0 else 1.0,
        }

    def _build_hover_state(self, view, pos):
        if view is None or pos is None:
            return None

        plot_rect = self._plot_rect()
        if not plot_rect.contains(pos):
            return None

        rel_x = pos.x() - self.margin_left
        sample_idx_float = view["start_idx_float"] + (
            (rel_x / max(1.0, view["plot_w"])) * self.view_width_pts
        )
        sample_idx = int(round(sample_idx_float))
        sample_idx = self._clamp(sample_idx, 0, view["total_pts"] - 1)

        ts = self.timestamps[sample_idx]
        sample_x = self.margin_left + (
            (sample_idx - view["start_idx_float"]) * view["step_x"]
        )

        series = []
        for addr in view["visible_data"].keys():
            curve = self.curves.get(addr)
            value = float("nan")
            if curve is not None and sample_idx < len(curve):
                try:
                    value = float(curve[sample_idx])
                except Exception:
                    value = float("nan")

            info = self.symbols_info.get(addr, {})
            name = info.get("name", f"0x{addr:X}")
            color = QColor(self.color_map.get(addr, QColor("#ffffff")))
            series.append({
                "addr": addr,
                "name": name,
                "value": value,
                "color": color,
            })

        return {
            "index": sample_idx,
            "timestamp": ts,
            "time_text": self._format_timestamp(ts),
            "delta_text": f"+{float(ts - self.timestamps[0]):.6f}s" if self.timestamps else "",
            "cursor_pos": QPointF(pos),
            "sample_x": sample_x,
            "sample_y": pos.y(),
            "series": series,
        }

    def _emit_hover_state(self):
        view = self._build_view_state()
        self._hover_state = self._build_hover_state(view, self._hover_pos)
        self.sig_cursor_changed.emit(self._hover_state)

    def _clear_hover_state(self):
        self._hover_pos = None
        self._hover_state = None
        self.sig_cursor_changed.emit(None)
        self.request_render()

    def update_symbols(self, sym_dict):
        normalized = {}
        for addr, info in (sym_dict or {}).items():
            try:
                normalized[int(addr)] = info or {}
            except (TypeError, ValueError):
                continue

        self.symbols_info = normalized
        active_addrs = set(normalized.keys())

        for addr in list(self.curves.keys()):
            if addr not in active_addrs:
                self.curves.pop(addr, None)
                self.color_map.pop(addr, None)
                self.latest_values.pop(addr, None)
                self.curve_visibility.pop(addr, None)

        for addr in active_addrs:
            self.curve_visibility.setdefault(addr, True)

        if not active_addrs:
            self.timestamps.clear()
            self.curves.clear()
            self.color_map.clear()
            self.latest_values.clear()
            self.curve_visibility.clear()
            self.exact_view_offset = 0.0

        self.request_render()

    def _visible_curves(self):
        for addr, values in self.curves.items():
            if self.curve_visibility.get(addr, True):
                yield addr, values

    def is_curve_visible(self, addr):
        return self.curve_visibility.get(int(addr), True)

    def set_curve_visible(self, addr, visible):
        addr = int(addr)
        self.curve_visibility[addr] = bool(visible)
        if not visible and self._hover_state is not None:
            self._emit_hover_state()
        self.request_render()

    def add_data_batch(self, batch_list):
        if self.paused: return
        new_count = len(batch_list)
        if new_count == 0: return

        for ts, data_dict in batch_list:
            self.timestamps.append(ts)
            for addr in data_dict.keys():
                if addr not in self.curves:
                    self.curves[addr] = [float('nan')] * (len(self.timestamps) - 1)
                    self.color_map[addr] = self.colors[
                        len(self.curves) % len(self.colors)]
                    self.curve_visibility.setdefault(addr, True)

            for addr in list(self.curves.keys()):
                val = data_dict.get(addr, float('nan'))
                try:
                    v = float(val)
                    if math.isinf(v): v = float('nan')
                    self.curves[addr].append(v)
                    self.latest_values[addr] = v
                except:
                    self.curves[addr].append(float('nan'))
                    self.latest_values[addr] = float('nan')

        excess = len(self.timestamps) - self.max_buffer
        if excess > 0:
            del self.timestamps[:excess]
            for values in self.curves.values():
                del values[:excess]

        if not self.follow_latest:
            self.exact_view_offset += new_count

        if self._hover_pos is not None and not self.is_dragging:
            self._emit_hover_state()
        self.request_render()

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
            self._hover_pos = None
            self._hover_state = None
        else:
            self._hover_pos = event.position()
            self._emit_hover_state()
            if self._plot_rect().contains(event.position()):
                self.setCursor(Qt.CursorShape.CrossCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        self.request_render()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = False
            self._hover_pos = event.position()
            self._emit_hover_state()
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.request_render()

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
        if self._hover_pos is not None and not self.is_dragging:
            self._emit_hover_state()
        self.request_render()

    def mouseDoubleClickEvent(self, event):
        self.auto_range = True
        self.follow_latest = True
        self.exact_view_offset = 0.0
        self.sig_state_changed.emit(self.follow_latest, self.auto_range)
        if self._hover_pos is not None:
            self._emit_hover_state()
        self.request_render()

    def leaveEvent(self, event):
        self._clear_hover_state()
        self.setCursor(Qt.CursorShape.ArrowCursor)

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

                if is_dark and step <= 2 and data_len <= 700:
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
                status_text.append("Follow Latest")
            else:
                status_text.append("Manual Pan (X)")

            if self.auto_range:
                status_text.append("Auto Range")
            else:
                status_text.append("Manual Zoom (Y)")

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

    # Newer paint path overrides the legacy implementation above.
    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

            app = QApplication.instance()
            is_dark = bool(app.property("is_dark_mode")) if app else True

            bg_color = QColor("#181a1f") if is_dark else QColor("#f7f8fb")
            major_grid = QColor(255, 255, 255, 20) if is_dark else QColor("#dbe2ee")
            minor_grid = QColor(255, 255, 255, 10) if is_dark else QColor("#edf1f7")
            axis_color = QColor("#626a78") if is_dark else QColor("#9aa4b2")
            text_color = QColor("#c0c7d2") if is_dark else QColor("#4b5565")

            painter.fillRect(self.rect(), bg_color)

            view = self._build_view_state()
            if view is None:
                painter.setPen(text_color)
                painter.setFont(QFont("Segoe UI", 11))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No scope data")
                return

            w = view["w"]
            h = view["h"]
            plot_w = view["plot_w"]
            plot_h = view["plot_h"]
            v_min = view["v_min"]
            v_max = view["v_max"]
            scale_y = view["scale_y"]
            start_idx = view["start_idx"]
            start_idx_float = view["start_idx_float"]
            visible_data = view["visible_data"]

            painter.setFont(QFont("Consolas", 8))

            h_divs = 8
            for i in range(h_divs + 1):
                y_pos = self.margin_top + (i * plot_h / h_divs)
                val = v_max - (i * view["range_y"] / h_divs)
                painter.setPen(QPen(major_grid if i in (0, h_divs) else minor_grid, 1))
                painter.drawLine(self.margin_left, int(y_pos), w - self.margin_right, int(y_pos))
                painter.setPen(text_color)
                painter.drawText(
                    QRectF(0, y_pos - 10, self.margin_left - 8, 20),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    self._format_value(val),
                )

            v_divs = 10
            time_span = view["time_end"] - view["time_start"]
            for i in range(v_divs + 1):
                x_pos = self.margin_left + (i * plot_w / v_divs)
                painter.setPen(QPen(major_grid if i in (0, v_divs) else minor_grid, 1))
                painter.drawLine(int(x_pos), self.margin_top, int(x_pos), h - self.margin_bottom)
                t_val = view["time_start"] + i * (time_span / v_divs)
                painter.setPen(text_color)
                painter.drawText(
                    QRectF(x_pos - 34, h - self.margin_bottom + 4, 68, 18),
                    Qt.AlignmentFlag.AlignCenter,
                    f"{t_val:+.2f}s",
                )

            if v_min <= 0.0 <= v_max:
                zero_y = self.margin_top + plot_h - ((0.0 - v_min) * scale_y)
                painter.setPen(QPen(QColor(120, 130, 150, 120) if is_dark else QColor("#cfd7e4"), 1))
                painter.drawLine(self.margin_left, int(zero_y), w - self.margin_right, int(zero_y))

            painter.setPen(QPen(axis_color, 1.2))
            painter.drawLine(self.margin_left, self.margin_top, self.margin_left, h - self.margin_bottom)
            painter.drawLine(self.margin_left, h - self.margin_bottom, w - self.margin_right, h - self.margin_bottom)

            painter.save()
            painter.setClipRect(self.margin_left, self.margin_top, plot_w, plot_h)
            step_x = view["step_x"]

            for addr, data in visible_data.items():
                data_len = len(data)
                if data_len < 2:
                    continue

                raw_color = self.color_map.get(addr, QColor("#ffffff"))
                base_color = QColor(raw_color)
                if not is_dark:
                    base_color = base_color.darker(135)

                path = QPainterPath()
                first_pt = True
                step = max(1, int(data_len / max(1.0, plot_w * 1.7)))

                if step <= 1:
                    for i, val in enumerate(data):
                        if math.isnan(val):
                            first_pt = True
                            continue
                        global_idx = start_idx + i
                        x = self.margin_left + ((global_idx - start_idx_float) * step_x)
                        y_calc = self.margin_top + plot_h - ((val - v_min) * scale_y)
                        y = int(max(-5000, min(plot_h + 5000, y_calc))) if math.isfinite(y_calc) else 0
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
                        x = self.margin_left + ((global_idx - start_idx_float) * step_x)
                        y1_calc = self.margin_top + plot_h - ((b_min - v_min) * scale_y)
                        y2_calc = self.margin_top + plot_h - ((b_max - v_min) * scale_y)
                        y1 = int(max(-5000, min(plot_h + 5000, y1_calc))) if math.isfinite(y1_calc) else 0
                        y2 = int(max(-5000, min(plot_h + 5000, y2_calc))) if math.isfinite(y2_calc) else 0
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
                    painter.setPen(QPen(glow_color, 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                    painter.drawPath(path)

                painter.setPen(QPen(base_color, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.drawPath(path)

            painter.restore()

            status_text = [
                "Follow Latest" if self.follow_latest else "Manual Pan (X)",
                "Auto Range" if self.auto_range else "Manual Zoom (Y)",
            ]
            status_bg = QColor(0, 0, 0, 110) if is_dark else QColor(255, 255, 255, 210)
            status_border = QColor(255, 255, 255, 28) if is_dark else QColor("#c9d2e3")
            status_rect = QRectF(self.margin_left + plot_w - 220, self.margin_top - 2, 210, 20)
            painter.setPen(QPen(status_border, 1))
            painter.setBrush(status_bg)
            painter.drawRoundedRect(status_rect, 6, 6)
            painter.setPen(QColor("#ffcb6b") if not (self.auto_range and self.follow_latest) else text_color)
            painter.drawText(
                status_rect.adjusted(8, 0, -8, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                " | ".join(status_text),
            )

            hover_state = self._hover_state
            if hover_state is None and self._hover_pos is not None and not self.is_dragging:
                hover_state = self._build_hover_state(view, self._hover_pos)
            if hover_state is not None:
                self._draw_hover_overlay(painter, view, hover_state, is_dark)

        finally:
            painter.end()

    def _draw_hover_overlay(self, painter, view, hover_state, is_dark):
        pos = hover_state.get("cursor_pos")
        if pos is None:
            return

        plot_left = self.margin_left
        plot_top = self.margin_top
        plot_right = self.margin_left + view["plot_w"]
        plot_bottom = self.margin_top + view["plot_h"]
        cursor_x = self._clamp(pos.x(), plot_left, plot_right)
        cursor_y = self._clamp(pos.y(), plot_top, plot_bottom)

        cross_color = QColor(170, 180, 195, 150) if is_dark else QColor(100, 112, 128, 165)
        painter.setPen(QPen(cross_color, 1))
        painter.drawLine(int(cursor_x), plot_top, int(cursor_x), plot_bottom)
        painter.drawLine(plot_left, int(cursor_y), plot_right, int(cursor_y))

        painter.save()
        painter.setClipRect(plot_left, plot_top, view["plot_w"], view["plot_h"])
        for item in hover_state.get("series", []):
            value = item.get("value", float("nan"))
            if not math.isfinite(value):
                continue
            sample_y = plot_top + view["plot_h"] - ((value - view["v_min"]) * view["scale_y"])
            if not math.isfinite(sample_y):
                continue
            color = QColor(item.get("color", QColor("#ffffff")))
            painter.setPen(QPen(color, 1.2))
            painter.setBrush(QBrush(color))
            painter.drawEllipse(QPointF(hover_state.get("sample_x", cursor_x), sample_y), 3.0, 3.0)
        painter.restore()

        font = QFont("Segoe UI", 9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetrics(font)

        lines = [
            f"Time: {hover_state.get('time_text', '-')}",
            f"Delta: {hover_state.get('delta_text', '-')}",
        ]
        series = hover_state.get("series", [])
        for item in series:
            value = item.get("value", float("nan"))
            text = f"{item.get('name', '')}: {self._format_value(value) if math.isfinite(value) else 'NaN'}"
            lines.append(text)

        widths = [fm.horizontalAdvance(line) for line in lines] if lines else [120]
        box_w = min(max(widths) + 26, 320)
        line_h = fm.height() + 4
        box_h = max(44, 18 + len(lines) * line_h)

        anchor_x = cursor_x + 18
        anchor_y = cursor_y + 18
        if anchor_x + box_w > plot_right:
            anchor_x = cursor_x - box_w - 18
        if anchor_y + box_h > plot_bottom:
            anchor_y = cursor_y - box_h - 18
        anchor_x = self._clamp(anchor_x, plot_left + 6, plot_right - box_w - 6)
        anchor_y = self._clamp(anchor_y, plot_top + 6, plot_bottom - box_h - 6)

        box_rect = QRectF(anchor_x, anchor_y, box_w, box_h)
        bg = QColor(20, 22, 28, 230) if is_dark else QColor(255, 255, 255, 235)
        border = QColor(255, 255, 255, 34) if is_dark else QColor("#c9d2e3")
        painter.setPen(QPen(border, 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(box_rect, 8, 8)

        x = anchor_x + 10
        y = anchor_y + 8
        for idx, line in enumerate(lines):
            if idx < 2:
                painter.setPen(QColor("#d7dce4") if is_dark else QColor("#4b5565"))
            else:
                item = series[idx - 2]
                painter.setPen(item.get("color", QColor("#ffffff")))
            painter.drawText(
                QRectF(x, y, box_w - 20, line_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                line,
            )
            y += line_h


class ScopeWindow(QMainWindow):
    def __init__(self, data_q, cmd_q, init_dark, session_id=0):
        super().__init__()
        self.cmd_q = cmd_q
        try:
            self.session_id = int(session_id)
        except (TypeError, ValueError):
            self.session_id = 0
        self.setWindowTitle("Embedded Tool - Oscilloscope")
        self.resize(1000, 650)
        self.default_palette = QApplication.palette()
        self.current_freq = 50
        self._updating_symbols_table = False

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QVBoxLayout(main_widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        tool_layout = QHBoxLayout()

        self.chk_follow = QCheckBox("Follow Latest (X)")
        self.chk_follow.setChecked(True)
        self.chk_follow.stateChanged.connect(self.on_follow_toggled)

        self.btn_auto = QPushButton("Auto Range (Y)")
        self.btn_auto.clicked.connect(self.force_auto_range)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setCheckable(True)
        self.btn_pause.clicked.connect(self.on_pause)

        self.spin_freq = QSpinBox()
        self.spin_freq.setRange(10, 1000)
        self.spin_freq.setValue(50)
        self.spin_freq.setSuffix(" Hz")
        self.spin_freq.setSingleStep(50)
        self.btn_apply = QPushButton("Set Freq")
        self.btn_apply.clicked.connect(self.apply_freq)

        self.btn_clear = QPushButton("Clear Plot")
        self.btn_clear.clicked.connect(self.clear_data)

        self.btn_export = QPushButton("Export CSV")
        self.btn_export.clicked.connect(self.export_csv)

        self.btn_help = QPushButton("Help")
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

        self._cursor_values = {}
        self._cursor_time_text = "-"
        self._cursor_delta_text = "-"

        self.scope_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.scope_splitter.setObjectName("ScopeSplitter")
        self.scope_splitter.setChildrenCollapsible(False)
        self.scope_splitter.setHandleWidth(8)
        layout.addWidget(self.scope_splitter, 1)

        plot_frame = QFrame()
        plot_frame.setObjectName("ScopePlotPane")
        plot_layout = QVBoxLayout(plot_frame)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.setSpacing(0)

        self.scope = ModernScopeWidget()
        self.scope.setObjectName("ScopePlot")
        self.scope.sig_state_changed.connect(self.on_scope_state_changed)
        self.scope.sig_cursor_changed.connect(self.on_cursor_changed)
        plot_layout.addWidget(self.scope, 1)
        self.scope_splitter.addWidget(plot_frame)

        sidebar = QFrame()
        sidebar.setObjectName("ScopeSidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(8, 8, 8, 8)
        sidebar_layout.setSpacing(8)

        inspector = QFrame()
        inspector.setObjectName("ScopeInspector")
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(10, 10, 10, 10)
        inspector_layout.setSpacing(6)

        inspector_title = QLabel("Cursor")
        inspector_title.setObjectName("ScopeInspectorTitle")
        inspector_layout.addWidget(inspector_title)

        self.lbl_cursor_time = QLabel("-")
        self.lbl_cursor_time.setObjectName("ScopeInspectorValue")
        self.lbl_cursor_delta = QLabel("-")
        self.lbl_cursor_delta.setObjectName("ScopeInspectorSecondary")
        inspector_layout.addWidget(self.lbl_cursor_time)
        inspector_layout.addWidget(self.lbl_cursor_delta)
        sidebar_layout.addWidget(inspector)

        symbols_header = QHBoxLayout()
        symbols_header.setContentsMargins(0, 0, 0, 0)
        self.lbl_symbols = QLabel("Scope Variables")
        self.lbl_symbols.setObjectName("ScopeSectionLabel")
        self.btn_clear_symbols = QPushButton("Clear All")
        self.btn_clear_symbols.clicked.connect(self.request_clear_symbols)
        symbols_header.addWidget(self.lbl_symbols)
        symbols_header.addStretch()
        symbols_header.addWidget(self.btn_clear_symbols)
        sidebar_layout.addLayout(symbols_header)

        self.tbl_symbols = QTableWidget(0, 7)
        self.tbl_symbols.setObjectName("ScopeSignalsTable")
        self.tbl_symbols.setHorizontalHeaderLabels(["Show", "Name", "Type", "Address", "Last", "Cursor", ""])
        self.tbl_symbols.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_symbols.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_symbols.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl_symbols.verticalHeader().setVisible(False)
        self.tbl_symbols.setAlternatingRowColors(True)
        self.tbl_symbols.setShowGrid(False)
        self.tbl_symbols.setMinimumHeight(110)
        self.tbl_symbols.itemChanged.connect(self.on_symbol_item_changed)
        header = self.tbl_symbols.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        sidebar_layout.addWidget(self.tbl_symbols, 1)
        self.scope_splitter.addWidget(sidebar)
        self.scope_splitter.setStretchFactor(0, 4)
        self.scope_splitter.setStretchFactor(1, 1)
        self.scope_splitter.setSizes([820, 300])

        self.receiver = ScopeDataReceiver(data_q, self.session_id)
        self.receiver.sig_batch.connect(self.on_data_batch)
        self.receiver.sig_symbols.connect(self.on_symbols_updated)
        self.receiver.sig_theme.connect(self.update_theme)
        self.receiver.sig_reset.connect(self.clear_data)
        self.receiver.start()

        self.value_timer = QTimer(self)
        self.value_timer.timeout.connect(self.refresh_symbol_values)
        self.value_timer.start(250)

        self.update_theme(init_dark)

    def on_data_batch(self, batch_list):
        self.scope.add_data_batch(batch_list)

    def on_symbols_updated(self, sym_dict):
        self.scope.update_symbols(sym_dict)
        self.refresh_symbol_table()

    def on_cursor_changed(self, hover_state):
        if not hover_state:
            self._cursor_values = {}
            self._cursor_time_text = "-"
            self._cursor_delta_text = "-"
        else:
            self._cursor_values = {
                int(item.get("addr")): item.get("value")
                for item in hover_state.get("series", [])
                if item.get("addr") is not None
            }
            self._cursor_time_text = hover_state.get("time_text", "-")
            self._cursor_delta_text = hover_state.get("delta_text", "-")

        self.lbl_cursor_time.setText(self._cursor_time_text)
        self.lbl_cursor_delta.setText(self._cursor_delta_text)
        self.refresh_symbol_values()

    def _table_item(self, text, addr=None, align=None):
        item = QTableWidgetItem(text)
        if addr is not None:
            item.setData(Qt.ItemDataRole.UserRole, int(addr))
        if align is not None:
            item.setTextAlignment(align)
        return item

    def _format_display_value(self, value, empty="-"):
        if value is None:
            return empty
        try:
            value = float(value)
        except (TypeError, ValueError):
            return str(value)

        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Inf" if value > 0 else "-Inf"
        return self.scope._format_value(value)

    def refresh_symbol_table(self):
        symbols = self.scope.symbols_info
        self._updating_symbols_table = True
        self.tbl_symbols.setRowCount(0)

        try:
            for row, (addr, info) in enumerate(
                    sorted(symbols.items(), key=lambda item: item[1].get('name', str(item[0])))):
                self.tbl_symbols.insertRow(row)
                name = info.get('name', f"0x{addr:X}")
                type_name = info.get('type_name') or f"{info.get('size', 0)} bytes"

                show_item = QTableWidgetItem("")
                show_item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                show_item.setData(Qt.ItemDataRole.UserRole, int(addr))
                show_item.setCheckState(
                    Qt.CheckState.Checked if self.scope.is_curve_visible(addr) else Qt.CheckState.Unchecked
                )
                show_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl_symbols.setItem(row, 0, show_item)

                name_item = self._table_item(name, addr)
                color = self.scope.color_map.get(addr)
                if color is not None:
                    name_item.setForeground(QBrush(color))

                self.tbl_symbols.setItem(row, 1, name_item)
                self.tbl_symbols.setItem(row, 2, self._table_item(type_name, addr))
                self.tbl_symbols.setItem(
                    row, 3,
                    self._table_item(f"0x{addr:08X}", addr, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                )
                self.tbl_symbols.setItem(
                    row, 4,
                    self._table_item(self._format_latest_value(addr), addr, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                )
                self.tbl_symbols.setItem(
                    row, 5,
                    self._table_item(self._format_cursor_value(addr), addr, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                )

                btn_remove = QPushButton("Remove")
                btn_remove.setObjectName("ScopeRemoveButton")
                btn_remove.clicked.connect(lambda checked=False, a=addr: self.request_remove_symbol(a))
                self.tbl_symbols.setCellWidget(row, 6, btn_remove)
                self.tbl_symbols.setRowHeight(row, 28)
        finally:
            self._updating_symbols_table = False

        self.btn_clear_symbols.setEnabled(bool(symbols))

    def on_symbol_item_changed(self, item):
        if self._updating_symbols_table or item is None or item.column() != 0:
            return
        addr = item.data(Qt.ItemDataRole.UserRole)
        if addr is None:
            return
        self.scope.set_curve_visible(int(addr), item.checkState() == Qt.CheckState.Checked)
        self.refresh_symbol_values()

    def refresh_symbol_values(self):
        for row in range(self.tbl_symbols.rowCount()):
            item = self.tbl_symbols.item(row, 1)
            value_item = self.tbl_symbols.item(row, 4)
            cursor_item = self.tbl_symbols.item(row, 5)
            if not item or not value_item or not cursor_item:
                continue
            addr = item.data(Qt.ItemDataRole.UserRole)
            if addr is None:
                continue
            addr = int(addr)
            value_item.setText(self._format_latest_value(addr))
            cursor_item.setText(self._format_cursor_value(addr))

    def _format_latest_value(self, addr):
        return self._format_display_value(self.scope.latest_values.get(addr))

    def _format_cursor_value(self, addr):
        return self._format_display_value(self._cursor_values.get(addr))

    def request_remove_symbol(self, addr):
        self.cmd_q.put(('REMOVE_SYMBOL', self.session_id, int(addr)))

    def request_clear_symbols(self):
        self.cmd_q.put(('CLEAR_SYMBOLS', self.session_id, None))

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
        self.scope.request_render()

    def force_auto_range(self):
        self.scope.auto_range = True
        self.scope.request_render()

    def on_scope_state_changed(self, follow, auto_y):
        self.chk_follow.blockSignals(True)
        self.chk_follow.setChecked(follow)
        self.chk_follow.blockSignals(False)

    def on_pause(self, checked):
        self.scope.paused = checked
        self.btn_pause.setText("Resume" if checked else "Pause")

    def apply_freq(self):
        freq = self.spin_freq.value()
        addr_size_list = [(addr, info.get('size', 4)) for addr, info in
                          self.scope.symbols_info.items()]

        # 频率拦截防护
        if not check_bandwidth_feasibility(addr_size_list, freq):
            QMessageBox.warning(self, "Bandwidth Limit Exceeded",
                                "This frequency exceeds the 6Mbps USB physical bandwidth limit for the current variables.\n\n"
                                "Tip: Try removing some distantly allocated variables first.")
            self.spin_freq.setValue(self.current_freq)
            return

        self.current_freq = freq
        self.cmd_q.put(('SET_FREQ', self.session_id, freq))

    def clear_data(self):
        self.scope.timestamps.clear()
        self.scope.curves.clear()
        self.scope.latest_values.clear()
        self.scope.exact_view_offset = 0.0
        self.scope.request_render()
        self.on_cursor_changed(None)
        self.refresh_symbol_values()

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
        self.scope.request_render()

    def closeEvent(self, event):
        self.receiver.stop()
        self.receiver.wait()
        self.cmd_q.put(('CLOSED', self.session_id, None))
        super().closeEvent(event)


def run_scope_app(data_q, cmd_q, is_dark, session_id=0):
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
    window = ScopeWindow(data_q, cmd_q, is_dark, session_id)
    window.show()
    sys.exit(app.exec())
