from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import QHeaderView, QTableWidget


class ProportionalColumnController(QObject):
    def __init__(self, view, proportions=None, min_width=44):
        super().__init__(view)
        self.view = view
        self.min_width = int(min_width)
        self._syncing = False
        self._fit_pending = False
        self._viewport_resize_pending = False
        self._last_resized = -1
        self._proportions = self._normalized_proportions(proportions)

        header = self.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.setHighlightSections(False)
        header.sectionResized.connect(self._on_section_resized)
        try:
            header.sectionHandleDoubleClicked.connect(self.fit_section_to_contents)
        except Exception:
            pass
        view.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.view and event.type() in {QEvent.Type.Resize, QEvent.Type.Show}:
            self.resize_to_viewport()
            self.schedule_resize_to_viewport()
        return False

    def header(self):
        if hasattr(self.view, "horizontalHeader"):
            return self.view.horizontalHeader()
        return self.view.header()

    def column_count(self):
        if hasattr(self.view, "columnCount"):
            return int(self.view.columnCount())
        return int(self.header().count())

    def column_width(self, index):
        if hasattr(self.view, "columnWidth"):
            return int(self.view.columnWidth(index))
        return int(self.header().sectionSize(index))

    def set_column_width(self, index, width):
        self.view.setColumnWidth(index, max(self.min_width, int(width)))

    def viewport_width(self):
        return max(0, int(self.view.viewport().width()))

    def _normalized_proportions(self, proportions=None):
        count = max(1, self.column_count())
        values = list(proportions or [])
        if len(values) != count:
            values = [1.0 / count] * count
        total = sum(max(0.01, float(value)) for value in values)
        if total <= 0:
            return [1.0 / count] * count
        return [max(0.01, float(value)) / total for value in values]

    def resize_to_viewport(self):
        self._viewport_resize_pending = False
        count = self.column_count()
        width = self.viewport_width()
        if count <= 0 or width <= 0 or self._syncing:
            return
        self._proportions = self._normalized_proportions(self._proportions)
        usable = max(width, self.min_width * count)

        self._syncing = True
        try:
            total = 0
            for index in range(count - 1):
                column_width = max(self.min_width, int(usable * self._proportions[index]))
                self.set_column_width(index, column_width)
                total += column_width
            self.set_column_width(count - 1, max(self.min_width, usable - total))
        finally:
            self._syncing = False
        self.capture_current_widths()

    def schedule_resize_to_viewport(self):
        if self._viewport_resize_pending:
            return
        self._viewport_resize_pending = True
        QTimer.singleShot(0, self.resize_to_viewport)

    def capture_current_widths(self):
        count = self.column_count()
        if count <= 0:
            return
        widths = [max(self.min_width, self.column_width(index)) for index in range(count)]
        total = sum(widths)
        if total <= 0:
            return
        self._proportions = [value / total for value in widths]

    def _on_section_resized(self, logical_index, _old_size, _new_size):
        if self._syncing:
            return
        self._last_resized = int(logical_index)
        if self._fit_pending:
            return
        self._fit_pending = True
        QTimer.singleShot(0, self.fit_after_user_resize)

    def fit_after_user_resize(self):
        self._fit_pending = False
        count = self.column_count()
        width = self.viewport_width()
        resized = self._last_resized
        if count <= 0 or width <= 0 or resized < 0 or resized >= count:
            self.capture_current_widths()
            return

        widths = [max(self.min_width, self.column_width(index)) for index in range(count)]
        fixed = min(widths[resized], max(self.min_width, width - self.min_width * (count - 1)))
        remaining = max(self.min_width * (count - 1), width - fixed)
        other_indexes = [index for index in range(count) if index != resized]
        other_total = sum(widths[index] for index in other_indexes) or 1

        self._syncing = True
        try:
            self.set_column_width(resized, fixed)
            used = fixed
            for index in other_indexes[:-1]:
                column_width = max(self.min_width, int(remaining * widths[index] / other_total))
                self.set_column_width(index, column_width)
                used += column_width
            if other_indexes:
                self.set_column_width(other_indexes[-1], max(self.min_width, width - used))
        finally:
            self._syncing = False
        self.capture_current_widths()

    def fit_section_to_contents(self, logical_index):
        index = int(logical_index)
        if index < 0 or index >= self.column_count():
            return
        self._syncing = True
        try:
            if hasattr(self.view, "resizeColumnToContents"):
                self.view.resizeColumnToContents(index)
            else:
                self.header().resizeSection(index, self.header().sectionSizeHint(index))
        finally:
            self._syncing = False
        self._last_resized = index
        self.fit_after_user_resize()


class AutoTableWidget(QTableWidget):
    def __init__(self, rows, cols, proportions=None):
        super().__init__(rows, cols)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._column_controller = ProportionalColumnController(self, proportions, min_width=44)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._column_controller.resize_to_viewport()
        self._column_controller.schedule_resize_to_viewport()

    def showEvent(self, event):
        super().showEvent(event)
        self._column_controller.resize_to_viewport()
        self._column_controller.schedule_resize_to_viewport()
