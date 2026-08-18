import sys
from PySide6.QtCore import Qt, QRect, QPoint, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QScreen, QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget, QPushButton, QHBoxLayout, QVBoxLayout, QLabel

class AreaSelectorWidget(QWidget):
    """
    Transparent full-screen overlay for clicking and dragging to crop a screen region.
    Emits region_selected(dict) with {'left': x, 'top': y, 'width': w, 'height': h}.
    """
    region_selected = Signal(dict)
    canceled = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)

        self.begin_point = QPoint()
        self.end_point = QPoint()
        self.is_selecting = False
        self.selection_rect = QRect()
        self.selection_done = False

        # Semi-transparent dark background overlay
        self.dim_color = QColor(0, 0, 0, 100)
        self.border_pen = QPen(QColor(255, 60, 60), 2, Qt.PenStyle.SolidLine)
        self.fill_brush = QBrush(QColor(0, 0, 0, 0))  # Clear inside selection

    def start_selection(self):
        # Cover all connected screens
        geometry = QRect()
        for screen in QGuiApplication.screens():
            geometry = geometry.united(screen.geometry())
        self.setGeometry(geometry)
        self.selection_done = False
        self.is_selecting = False
        self.selection_rect = QRect()
        self.show()
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.begin_point = event.globalPosition().toPoint()
            self.end_point = self.begin_point
            self.is_selecting = True
            self.selection_done = False
            self.selection_rect = QRect(self.begin_point, self.end_point)
            self.update()

    def mouseMoveEvent(self, event):
        if self.is_selecting:
            self.end_point = event.globalPosition().toPoint()
            self.selection_rect = QRect(self.begin_point, self.end_point).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.is_selecting:
            self.end_point = event.globalPosition().toPoint()
            self.selection_rect = QRect(self.begin_point, self.end_point).normalized()
            self.is_selecting = False
            
            # Ensure minimum size (at least 20x20)
            if self.selection_rect.width() >= 20 and self.selection_rect.height() >= 20:
                self.selection_done = True
                self.confirm_and_emit()
            else:
                self.selection_rect = QRect()
            self.update()

    def confirm_and_emit(self):
        region = {
            "left": int(self.selection_rect.x()),
            "top": int(self.selection_rect.y()),
            "width": int(self.selection_rect.width()),
            "height": int(self.selection_rect.height())
        }
        self.hide()
        self.region_selected.emit(region)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.canceled.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Draw dark overlay overall
        painter.fillRect(self.rect(), self.dim_color)

        if not self.selection_rect.isEmpty():
            # Clear out the selected crop area so it's transparent
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(self.selection_rect, Qt.GlobalColor.transparent)
            
            # Draw red border around the selected area
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(self.border_pen)
            painter.drawRect(self.selection_rect)
