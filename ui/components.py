from PyQt6.QtWidgets import QTableWidget, QHeaderView
from PyQt6.QtCore import Qt


class AutoTableWidget(QTableWidget):
    def __init__(self, rows, cols, proportions=None):
        super().__init__(rows, cols)
        # 彻底关闭水平滚动条
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)

        # 比例分配
        if proportions:
            self._proportions = list(proportions)
        else:
            self._proportions = [1.0 / cols] * cols
            
        self._is_resizing = False
        header.sectionResized.connect(self._on_section_resized)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._is_resizing: return
        self._is_resizing = True

        w = self.viewport().width()
        if w <= 0:
            self._is_resizing = False
            return
            
        total = 0
        for i in range(self.columnCount() - 1):
            cw = int(w * self._proportions[i])
            self.setColumnWidth(i, cw)
            total += cw

        # 最后一列填充剩余宽度以消除像素取整误差
        last_col = self.columnCount() - 1
        if last_col >= 0:
            self.setColumnWidth(last_col, max(30, w - total))
        self._is_resizing = False

    def _on_section_resized(self, logicalIndex, oldSize, newSize):
        if self._is_resizing: return
        w = self.viewport().width()
        if w <= 0: return

        self._is_resizing = True

        # 防护边界，给其他列留出生存空间
        min_other_width = 30 * (self.columnCount() - 1)
        max_width = w - min_other_width
        if newSize > max_width:
            newSize = max_width
            self.setColumnWidth(logicalIndex, newSize)

        # 扣除调整列后的空间，等比分摊到其他列
        available_for_others = w - newSize
        old_prop_others = sum(
            self._proportions[i] for i in range(self.columnCount()) if
            i != logicalIndex)
        if old_prop_others <= 0: old_prop_others = 1.0

        for i in range(self.columnCount()):
            if i == logicalIndex:
                self._proportions[i] = newSize / w
            else:
                normalized_prop = self._proportions[i] / old_prop_others
                new_other_size = int(available_for_others * normalized_prop)
                self.setColumnWidth(i, new_other_size)
                self._proportions[i] = new_other_size / w

        # 误差微调
        remainder = w - sum(
            self.columnWidth(i) for i in range(self.columnCount()))
        if remainder != 0:
            last_idx = self.columnCount() - 1
            if last_idx == logicalIndex and last_idx > 0:
                last_idx -= 1
            final_w = max(30, self.columnWidth(last_idx) + remainder)
            self.setColumnWidth(last_idx, final_w)
            self._proportions[last_idx] = final_w / w

        self._is_resizing = False
