from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget

class CropMonitorOverlay(QWidget):
    """
    Non-interactive, click-through floating red border box that highlights
    the currently monitored screen region so the user can see what's being recorded.
    """
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput  # Click-through so user can interact with window underneath!
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.border_pen = QPen(QColor(255, 60, 60, 220), 3, Qt.PenStyle.SolidLine)

    def set_monitored_region(self, region: dict):
        if not region:
            self.hide()
            return
        
        # Add padding for the border width
        x = region['left'] - 2
        y = region['top'] - 2
        w = region['width'] + 4
        h = region['height'] + 4
        
        self.setGeometry(QRect(x, y, w, h))
        self.show()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(self.border_pen)
        painter.drawRect(1, 1, self.width() - 2, self.height() - 2)
