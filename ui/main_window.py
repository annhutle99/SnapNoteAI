import os
import sys
import math
import subprocess
from PySide6.QtCore import Qt, QSize, QTimer, QRect
from PySide6.QtGui import QFont, QPixmap, QIcon, QColor, QClipboard, QShortcut, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFileDialog, QFrame, QMessageBox, QComboBox,
    QDialog, QGraphicsDropShadowEffect, QApplication, QListView
)

from capture.area_selector import AreaSelectorWidget
from capture.crop_monitor import CropMonitorOverlay
from capture.capture_engine import CaptureEngine

try:
    from Quartz import (
        CGWindowListCopyWindowInfo,
        kCGWindowListOptionOnScreenOnly,
        kCGWindowListExcludeDesktopElements,
        kCGNullWindowID
    )
    QUARTZ_AVAILABLE = True
except ImportError:
    QUARTZ_AVAILABLE = False


ICONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "icons")


class ClickableComboBox(QComboBox):
    """QComboBox that auto-refreshes window titles whenever clicked."""
    def __init__(self, parent=None, refresh_callback=None):
        super().__init__(parent)
        self.refresh_callback = refresh_callback
        view = QListView(self)
        view.setFrameShape(QFrame.NoFrame)
        self.setView(view)

    def showPopup(self):
        if self.refresh_callback:
            self.refresh_callback()
        super().showPopup()


class StatCardWidget(QFrame):
    """
    Clean Apple Stat Card Widget.
    Single flat surface with zero inner input boxes or sunken borders.
    """
    def __init__(self, title: str, initial_val: str, val_color: str = "#1d1d1f"):
        super().__init__()
        self.setStyleSheet("""
            QFrame {
                background-color: #f9f9fb;
                border: 1px solid #e5e5ea;
                border-radius: 12px;
            }
            QLabel {
                border: none;
                background: transparent;
                font-family: -apple-system, 'SF Pro Display', 'Segoe UI', sans-serif;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        self.lbl_title = QLabel(title.upper())
        self.lbl_title.setStyleSheet("color: #86868b; font-size: 11px; font-weight: 700; letter-spacing: 0.5px;")

        self.lbl_val = QLabel(initial_val)
        self.lbl_val.setStyleSheet(f"color: {val_color}; font-size: 24px; font-weight: 700;")

        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_val)

    def set_value(self, val: str, color: str = None):
        self.lbl_val.setText(str(val))
        if color:
            self.lbl_val.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: 700;")

    def set_value_small(self, val: str, color: str = None):
        """Set a smaller text value for status messages that are long."""
        self.lbl_val.setText(str(val))
        if color:
            self.lbl_val.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 600;")


class CaptureCompleteDialog(QDialog):
    """
    Apple-styled macOS completion modal — NON-BLOCKING (show() not exec())
    so the main window and outline toggle stay fully responsive.
    """
    cancel_ai_requested = None  # Will be set by parent to a callable

    def __init__(self, parent, pdf_path: str, total_saved: int, total_skipped: int, save_dir: str):
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.save_dir = save_dir
        self.setWindowTitle("Capture Complete — SnapNote AI")
        self.setFixedSize(460, 440)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(False)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(15, 15, 15, 15)

        card = QFrame()
        card.setObjectName("dialog_card")
        card.setStyleSheet("""
            QFrame#dialog_card {
                background-color: #ffffff;
                border: 1px solid #e5e5ea;
                border-radius: 16px;
            }
            QLabel {
                font-family: -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif;
            }
            QPushButton {
                font-family: -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif;
                font-weight: 600;
                font-size: 13px;
                border-radius: 8px;
                padding: 8px 16px;
            }
        """)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(25)
        shadow.setColor(QColor(0, 0, 0, 30))
        shadow.setOffset(0, 8)
        card.setGraphicsEffect(shadow)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)

        # Header Badge
        header_row = QHBoxLayout()
        check_badge = QLabel("✓")
        check_badge.setFixedSize(36, 36)
        check_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        check_badge.setStyleSheet("""
            background-color: #e5f9e7;
            color: #34c759;
            font-size: 18px;
            font-weight: bold;
            border-radius: 18px;
        """)

        title_lbl = QLabel("Capture Complete")
        title_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #1d1d1f;")
        
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(26, 26)
        close_btn.setStyleSheet("""
            background-color: #f2f2f7;
            color: #8e8e93;
            border: none;
            border-radius: 13px;
            padding: 0;
            font-size: 11px;
        """)
        close_btn.clicked.connect(self._dismiss)

        header_row.addWidget(check_badge)
        header_row.addSpacing(10)
        header_row.addWidget(title_lbl, 1)
        header_row.addWidget(close_btn)
        layout.addLayout(header_row)

        # Stats Card
        stats_bg = QWidget()
        stats_bg.setStyleSheet("background-color: #f9f9fb; border: 1px solid #f0f0f3; border-radius: 10px;")
        stats_layout = QVBoxLayout(stats_bg)
        stats_layout.setContentsMargins(14, 12, 14, 12)
        stats_layout.setSpacing(8)

        r1 = QLabel(f"Slides Saved:  <b>{total_saved}</b>")
        r1.setStyleSheet("color: #1d1d1f; font-size: 13px;")

        r2 = QLabel(f"Duplicates Skipped:  <b>{total_skipped}</b>")
        r2.setStyleSheet("color: #1d1d1f; font-size: 13px;")

        r3 = QLabel("Slides PDF exported successfully")
        r3.setStyleSheet("color: #34c759; font-size: 13px; font-weight: 600;")

        # AI Status Row with Cancel button
        ai_row = QHBoxLayout()
        self.lbl_ai_status = QLabel("AI Notes: Processing slides...")
        self.lbl_ai_status.setStyleSheet("color: #ff9500; font-size: 12px; font-weight: 600;")
        self.lbl_ai_status.setWordWrap(True)

        self.btn_cancel_ai = QPushButton("Skip")
        self.btn_cancel_ai.setFixedSize(52, 24)
        self.btn_cancel_ai.setStyleSheet("background-color: #f2f2f7; color: #ff3b30; border: 1px solid #ffd6d6; border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 600;")
        self.btn_cancel_ai.setToolTip("Cancel AI Study Guide generation (slides PDF is already saved)")
        self.btn_cancel_ai.clicked.connect(self._on_cancel_ai)

        ai_row.addWidget(self.lbl_ai_status, 1)
        ai_row.addWidget(self.btn_cancel_ai)

        stats_layout.addWidget(r1)
        stats_layout.addWidget(r2)
        stats_layout.addWidget(r3)
        stats_layout.addLayout(ai_row)
        layout.addWidget(stats_bg)

        # Path Box with Copy Button
        path_box = QWidget()
        path_box.setStyleSheet("background-color: #f2f2f7; border-radius: 8px;")
        path_layout = QHBoxLayout(path_box)
        path_layout.setContentsMargins(10, 8, 10, 8)

        path_lbl = QLabel(os.path.basename(pdf_path) if pdf_path else "Slides.pdf")
        path_lbl.setToolTip(pdf_path)
        path_lbl.setStyleSheet("color: #1d1d1f; font-size: 12px; font-family: monospace;")
        
        copy_btn = QPushButton("Copy Path")
        copy_btn.setStyleSheet("background-color: #ffffff; color: #1d1d1f; border: 1px solid #d1d1d6; border-radius: 6px; padding: 4px 8px; font-size: 11px;")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(pdf_path))

        path_layout.addWidget(path_lbl, 1)
        path_layout.addWidget(copy_btn)
        layout.addWidget(path_box)

        # Action Buttons Footer
        footer_layout = QHBoxLayout()
        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setStyleSheet("background-color: #ffffff; color: #1d1d1f; border: 1px solid #d1d1d6;")
        dismiss_btn.clicked.connect(self._dismiss)

        folder_btn = QPushButton("Open Folder")
        folder_btn.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_folder.png")))
        folder_btn.setStyleSheet("background-color: #ffffff; color: #007aff; border: 1px solid #007aff;")
        folder_btn.clicked.connect(self._open_folder)

        pdf_btn = QPushButton("Open PDF")
        pdf_btn.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_pdf.png")))
        pdf_btn.setStyleSheet("background-color: #007aff; color: #ffffff; border: none;")
        pdf_btn.clicked.connect(self._open_pdf)

        footer_layout.addWidget(dismiss_btn)
        footer_layout.addStretch()
        footer_layout.addWidget(folder_btn)
        footer_layout.addWidget(pdf_btn)
        layout.addLayout(footer_layout)

        outer_layout.addWidget(card)

    def update_ai_status(self, text: str, color: str):
        self.lbl_ai_status.setText(text)
        self.lbl_ai_status.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600;")
        # Hide cancel button when AI is done (green) or errored (red)
        if color == "#34c759" or color == "#ff3b30":
            self.btn_cancel_ai.hide()

    def _on_cancel_ai(self):
        if self.cancel_ai_requested:
            self.cancel_ai_requested()
        self.lbl_ai_status.setText("AI Study Guide skipped")
        self.lbl_ai_status.setStyleSheet("color: #86868b; font-size: 12px; font-weight: 600;")
        self.btn_cancel_ai.hide()

    def _dismiss(self):
        self.close()

    def _open_folder(self):
        if self.save_dir and os.path.exists(self.save_dir):
            subprocess.Popen(["open", self.save_dir])
        self.close()

    def _open_pdf(self):
        if self.pdf_path and os.path.exists(self.pdf_path):
            subprocess.Popen(["open", self.pdf_path])
        self.close()


class FloatingControlBar(QWidget):
    """
    Apple-styled white floating pill widget with vector icons and drag grip.
    """
    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag_pos = None

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(6, 6, 6, 6)

        pill = QFrame()
        pill.setObjectName("pill_card")
        pill.setStyleSheet("""
            QFrame#pill_card {
                background-color: #ffffff;
                border: 1px solid #e5e5ea;
                border-radius: 20px;
            }
            QLabel {
                color: #1d1d1f;
                font-family: -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif;
                font-weight: 600;
                font-size: 13px;
                border: none;
            }
            QPushButton {
                font-family: -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif;
                font-weight: 600;
                font-size: 12px;
                border-radius: 12px;
                padding: 7px 14px;
            }
            QPushButton#btn_mini_pause {
                background-color: #f2f2f7;
                color: #007aff;
                border: 1px solid #e5e5ea;
            }
            QPushButton#btn_mini_pause:hover {
                background-color: #e5e5ea;
            }
            QPushButton#btn_mini_stop {
                background-color: #007aff;
                color: #ffffff;
                border: none;
            }
            QPushButton#btn_mini_stop:hover {
                background-color: #0062cc;
            }
        """)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 25))
        shadow.setOffset(0, 4)
        pill.setGraphicsEffect(shadow)

        layout = QHBoxLayout(pill)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(12)

        # Drag Grip Icon
        self.lbl_grip = QLabel("⠿")
        self.lbl_grip.setStyleSheet("color: #8e8e93; font-size: 15px; border: none;")
        self.lbl_grip.setToolTip("Click & Drag to move this bar anywhere on screen")
        self.lbl_grip.setCursor(Qt.CursorShape.OpenHandCursor)

        # Status badge
        self.lbl_status = QLabel("● Recording")
        self.lbl_status.setStyleSheet("color: #ff3b30; border: none;")
        
        self.lbl_count = QLabel("0 Slides")
        self.lbl_count.setStyleSheet("color: #1d1d1f; border: none;")

        self.lbl_timer = QLabel("00:00:00")
        self.lbl_timer.setStyleSheet("color: #86868b; font-family: monospace; font-size: 12px;")

        self.btn_snap = QPushButton("Snap Slide")
        self.btn_snap.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_snap.png")))
        self.btn_snap.setToolTip("Click to manually force-capture current slide immediately")
        self.btn_snap.clicked.connect(self.main_win._on_manual_snap_click)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setObjectName("btn_mini_pause")
        self.btn_pause.clicked.connect(self.main_win._on_pause_click)

        self.btn_stop = QPushButton("Finish and Export")
        self.btn_stop.setObjectName("btn_mini_stop")
        self.btn_stop.clicked.connect(self.main_win._on_stop_click)

        # Global Cmd+S Shortcut on Floating Pill as well
        self.shortcut_mini_stop = QShortcut(QKeySequence("Ctrl+S"), self)
        self.shortcut_mini_stop.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self.shortcut_mini_stop.activated.connect(self.main_win._on_stop_click)

        layout.addWidget(self.lbl_grip)
        layout.addWidget(self.lbl_status)
        layout.addWidget(self.lbl_count)
        layout.addWidget(self.lbl_timer)
        layout.addWidget(self.btn_snap)
        layout.addWidget(self.btn_pause)
        layout.addWidget(self.btn_stop)

        outer_layout.addWidget(pill)
        self.resize(520, 58)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.lbl_grip.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.lbl_grip.setCursor(Qt.CursorShape.OpenHandCursor)
        self._drag_pos = None

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def update_count(self, count):
        self.lbl_count.setText(f"{count} Slides")

    def update_timer(self, str_time):
        self.lbl_timer.setText(str_time)

    def update_status(self, is_paused):
        if is_paused:
            self.lbl_status.setText("● Paused")
            self.lbl_status.setStyleSheet("color: #ffcc00; border: none;")
            self.btn_pause.setText("Resume")
        else:
            self.lbl_status.setText("● Recording")
            self.lbl_status.setStyleSheet("color: #ff3b30; border: none;")
            self.btn_pause.setText("Pause")


class AnimatedLogoWidget(QWidget):
    """
    Sleek 60 FPS interactive header logo widget.
    Features hardware-accelerated sine-wave floating animation and high-DPI scaling.
    """
    def __init__(self, icon_path: str, size: int = 56, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size + 8)
        self.icon_size = size
        self.pixmap = QPixmap(icon_path)
        if not self.pixmap.isNull():
            self.pixmap = self.pixmap.scaled(
                size * 2, size * 2,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
        self.t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)  # 60 FPS
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

    def _on_tick(self):
        self.t += 0.04
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        # Smooth organic sine-wave floating offset (-3.5px to +3.5px)
        y_offset = math.sin(self.t) * 3.5
        draw_y = int(4 + y_offset)
        
        if not self.pixmap.isNull():
            painter.drawPixmap(0, draw_y, self.icon_size, self.icon_size, self.pixmap)


class MeetNoteMainWindow(QMainWindow):
    """
    SnapNote macOS Native UI Architecture.
    Includes high-res vector PNG icons, clean stat cards, animated header logo, and Cmd+S shortcut support.
    """
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SnapNote AI — Instant Slide Capture & PDF")
        self.resize(960, 740)
        self.setMinimumSize(900, 700)

        # Core State
        self.crop_region = None
        self.target_window_id = None
        self.target_owner_name = ""
        self.save_dir = os.path.expanduser("~/Downloads")
        
        self.capture_engine = CaptureEngine()
        self.area_selector = AreaSelectorWidget()
        self.crop_monitor = CropMonitorOverlay()
        self.floating_bar = FloatingControlBar(self)

        # Connect Signals
        self.area_selector.region_selected.connect(self._on_region_selected)
        self.area_selector.canceled.connect(self._on_selector_canceled)
        
        self.capture_engine.slide_captured.connect(self._on_slide_captured)
        self.capture_engine.duplicate_skipped.connect(self._on_duplicate_skipped)
        self.capture_engine.capture_status_changed.connect(self._on_status_changed)
        self.capture_engine.elapsed_updated.connect(self._on_elapsed_updated)
        self.capture_engine.session_completed.connect(self._on_session_completed)
        self.capture_engine.ai_status_updated.connect(self._on_ai_status_updated)

        self.active_complete_dialog = None
        self.pdf_path = ""

        # Smooth AI loading trailing dots animation timer (every 350ms)
        self.dot_counter = 0
        self.current_ai_base_text = ""
        self.current_ai_color = "#ff9500"
        self.ai_anim_timer = QTimer(self)
        self.ai_anim_timer.setInterval(350)
        self.ai_anim_timer.timeout.connect(self._animate_ai_dots)

        # Global Cmd+S Shortcut to Stop Recording & Export PDF
        self.shortcut_stop = QShortcut(QKeySequence("Ctrl+S"), self)
        self.shortcut_stop.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self.shortcut_stop.activated.connect(self._on_stop_click)

        # Build UI
        self._setup_styles()
        self._build_ui()
        self._refresh_window_list()

    def _setup_styles(self):
        chevron_path = os.path.join(ICONS_DIR, "chevron_down.png").replace("\\", "/")
        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: #f5f5f7;
            }}
            QLabel {{
                color: #1d1d1f;
                font-family: -apple-system, 'SF Pro Display', 'Segoe UI', sans-serif;
            }}
            QFrame.apple_card {{
                background-color: #ffffff;
                border: 1px solid #e5e5ea;
                border-radius: 14px;
            }}
            QLineEdit {{
                background-color: #ffffff;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 6px 12px;
                min-height: 24px;
                color: #1d1d1f;
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border: 1px solid #007aff;
            }}
            QComboBox {{
                background-color: #ffffff;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 6px 12px;
                padding-right: 32px;
                min-height: 24px;
                color: #1d1d1f;
                font-size: 13px;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: center right;
                width: 30px;
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                image: url("{chevron_path}");
                width: 12px;
                height: 12px;
            }}
            QComboBox:focus {{
                border: 1px solid #007aff;
            }}
            QComboBox QAbstractItemView {{
                background-color: #ffffff;
                color: #1d1d1f;
                selection-background-color: #007aff;
                selection-color: #ffffff;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 0px;
                margin: 0px;
                outline: 0px;
            }}
            QComboBox QAbstractItemView::item {{
                border: none;
                outline: 0px;
                padding: 8px 12px;
                min-height: 22px;
                background-color: #ffffff;
                color: #1d1d1f;
            }}
            QComboBox QAbstractItemView::item:hover,
            QComboBox QAbstractItemView::item:selected {{
                background-color: #007aff;
                color: #ffffff;
                border: none;
                outline: 0px;
            }}
            QComboBox QFrame {{
                border: none;
                background: transparent;
            }}
            QPushButton {{
                background-color: #ffffff;
                color: #1d1d1f;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #f2f2f7;
            }}
            QPushButton#btn_primary {{
                background-color: #007aff;
                color: #ffffff;
                border: none;
                font-size: 13px;
            }}
            QPushButton#btn_primary:hover {{
                background-color: #0062cc;
            }}
            QPushButton#btn_secondary {{
                background-color: #f2f2f7;
                color: #007aff;
                border: 1px solid #e5e5ea;
            }}
            QPushButton#btn_secondary:hover {{
                background-color: #e5e5ea;
            }}
        """)

    def _build_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_vbox = QVBoxLayout(central_widget)
        main_vbox.setSpacing(16)
        main_vbox.setContentsMargins(24, 20, 24, 20)

        # ----------------------------------------------------
        # 1. Header Section
        # ----------------------------------------------------
        header_row = QHBoxLayout()

        header_logo_path = os.path.join(ICONS_DIR, "app_header_logo.png")
        if not os.path.exists(header_logo_path):
            header_logo_path = os.path.join(ICONS_DIR, "app_logo.png")

        logo_lbl = AnimatedLogoWidget(header_logo_path)

        header_info = QVBoxLayout()
        header_info.setSpacing(2)
        header_info.setContentsMargins(0, 0, 0, 0)

        title_label = QLabel("SnapNote AI")
        title_label.setFont(QFont("Arial", 22, QFont.Weight.Bold))
        title_label.setStyleSheet("color: #1d1d1f; margin-bottom: 0px;")

        subtitle_label = QLabel("Auto-capture slides and export clean lecture notes")
        subtitle_label.setFont(QFont("Arial", 12))
        subtitle_label.setStyleSheet("color: #86868b; margin-top: 0px;")

        header_info.addWidget(title_label)
        header_info.addWidget(subtitle_label)

        header_row.addWidget(logo_lbl)
        header_row.addSpacing(12)
        header_row.addLayout(header_info)
        header_row.addStretch()

        main_vbox.addLayout(header_row)

        # ----------------------------------------------------
        # 2. Main Content Grid (Two Columns)
        # ----------------------------------------------------
        grid_layout = QHBoxLayout()
        grid_layout.setSpacing(16)

        # ── LEFT COLUMN ──────────────────────────────────────────────────────
        left_vbox = QVBoxLayout()
        left_vbox.setSpacing(16)

        # Card 1: Capture Setup
        setup_card = QFrame()
        setup_card.setProperty("class", "apple_card")
        setup_layout = QVBoxLayout(setup_card)
        setup_layout.setSpacing(12)
        setup_layout.setContentsMargins(18, 16, 18, 16)

        card1_title = QLabel("Capture Setup")
        card1_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #1d1d1f;")
        setup_layout.addWidget(card1_title)

        # Meeting Name
        name_row = QHBoxLayout()
        name_lbl = QLabel("Meeting Name")
        name_lbl.setFixedWidth(130)
        self.txt_session = QLineEdit()
        self.txt_session.setFixedHeight(34)
        self.txt_session.setPlaceholderText("Type your subject or meeting name...")
        self.txt_session.setClearButtonEnabled(True)
        name_row.addWidget(name_lbl)
        name_row.addWidget(self.txt_session)
        setup_layout.addLayout(name_row)

        # Save Location
        folder_row = QHBoxLayout()
        folder_row.setContentsMargins(0, 2, 0, 2)
        folder_lbl = QLabel("Save Location")
        folder_lbl.setFixedWidth(130)

        self.lbl_save_dir = QLabel(self.save_dir)
        self.lbl_save_dir.setStyleSheet("color: #1d1d1f; font-family: -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif; font-size: 13px; font-weight: 500; border: none; background: transparent;")

        self.btn_browse = QPushButton("Choose")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.setFixedHeight(34)
        self.btn_browse.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #1d1d1f;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 6px 14px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f2f2f7;
                border-color: #b0b0b8;
            }
        """)
        self.btn_browse.clicked.connect(self._on_browse_folder)

        folder_row.addWidget(folder_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        folder_row.addWidget(self.lbl_save_dir, 1, Qt.AlignmentFlag.AlignVCenter)
        folder_row.addWidget(self.btn_browse, 0, Qt.AlignmentFlag.AlignVCenter)
        setup_layout.addLayout(folder_row)

        # Target Window
        win_row = QHBoxLayout()
        win_lbl = QLabel("Target Window")
        win_lbl.setFixedWidth(130)
        self.combo_windows = ClickableComboBox(refresh_callback=self._refresh_window_list)
        self.combo_windows.setFixedHeight(34)
        self.combo_windows.currentIndexChanged.connect(self._on_window_dropdown_changed)
        win_row.addWidget(win_lbl)
        win_row.addWidget(self.combo_windows, 1)
        setup_layout.addLayout(win_row)

        # Pro Tip Hint
        self.lbl_page_title = QLabel("Tip: To browse other tabs while recording, drag your Meet tab into a separate window.")
        self.lbl_page_title.setStyleSheet("color: #86868b; font-size: 11px;")
        setup_layout.addWidget(self.lbl_page_title)

        # Presentation Area Actions
        area_row = QHBoxLayout()
        area_lbl = QLabel("Presentation Area")
        area_lbl.setFixedWidth(130)

        self.lbl_area_status = QLabel("Window Targeted")
        self.lbl_area_status.setStyleSheet("color: #34c759; font-weight: 600; background-color: #e5f9e7; padding: 4px 10px; border-radius: 6px; font-size: 11px;")

        btn_style = """
            QPushButton {
                background-color: #ffffff;
                color: #1d1d1f;
                border: 1px solid #d1d1d6;
                border-radius: 8px;
                padding: 7px 14px;
                min-height: 22px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f2f2f7;
            }
        """

        area_actions = QHBoxLayout()
        self.btn_auto_detect = QPushButton("Auto Detect")
        self.btn_auto_detect.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_target.png")))
        self.btn_auto_detect.setStyleSheet(btn_style)
        self.btn_auto_detect.clicked.connect(self._auto_detect_target)

        self.btn_select_area = QPushButton("Crop Area")
        self.btn_select_area.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_crop.png")))
        self.btn_select_area.setStyleSheet(btn_style)
        self.btn_select_area.clicked.connect(self._on_select_area_click)

        self.btn_toggle_outline = QPushButton("Outline")
        self.btn_toggle_outline.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_outline.png")))
        self.btn_toggle_outline.setStyleSheet(btn_style)
        self.btn_toggle_outline.setCheckable(True)
        self.btn_toggle_outline.toggled.connect(self._on_toggle_outline)

        area_actions.addWidget(self.btn_auto_detect, 1)
        area_actions.addWidget(self.btn_select_area, 1)
        area_actions.addWidget(self.btn_toggle_outline, 1)

        area_row.addWidget(area_lbl)
        area_row.addWidget(self.lbl_area_status)
        area_row.addStretch()
        setup_layout.addLayout(area_row)
        setup_layout.addLayout(area_actions)

        left_vbox.addWidget(setup_card)

        # Card 2: Capture Session
        session_card = QFrame()
        session_card.setProperty("class", "apple_card")
        session_layout = QVBoxLayout(session_card)
        session_layout.setSpacing(14)
        session_layout.setContentsMargins(18, 16, 18, 16)

        card2_title = QLabel("Capture Session")
        card2_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #1d1d1f;")
        session_layout.addWidget(card2_title)

        # Session Header: Status (Ready) + Clock Counter
        status_row = QHBoxLayout()
        self.lbl_status = QLabel("● Ready")
        self.lbl_status.setStyleSheet("color: #34c759; font-weight: 700; font-size: 13px;")

        self.lbl_timer = QLabel("00:00:00")
        self.lbl_timer.setStyleSheet("color: #1d1d1f; font-family: monospace; font-size: 15px; font-weight: 700;")

        status_row.addWidget(self.lbl_status)
        status_row.addStretch()
        status_row.addWidget(QLabel("Elapsed Time:"))
        status_row.addWidget(self.lbl_timer)
        session_layout.addLayout(status_row)

        # Clean Apple Stat Cards (Slides, Duplicates, PDF Export)
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)

        self.card_slides = StatCardWidget("Slides", "0", "#1d1d1f")
        self.card_duplicates = StatCardWidget("Duplicates", "0", "#1d1d1f")
        self.card_pdf = StatCardWidget("PDF Export", "Pending", "#ff9500")

        stats_row.addWidget(self.card_slides)
        stats_row.addWidget(self.card_duplicates)
        stats_row.addWidget(self.card_pdf)
        session_layout.addLayout(stats_row)

        # AI Status Label (separate from stat cards so numbers stay visible)
        self.lbl_ai_progress = QLabel("")
        self.lbl_ai_progress.setStyleSheet("color: #86868b; font-size: 12px; font-weight: 600;")
        sp = self.lbl_ai_progress.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.lbl_ai_progress.setSizePolicy(sp)
        self.lbl_ai_progress.setVisible(False)
        session_layout.addWidget(self.lbl_ai_progress)

        # Primary Controls Row
        ctrl_row = QHBoxLayout()
        self.btn_start = QPushButton("Start Capture")
        self.btn_start.setObjectName("btn_primary")
        self.btn_start.clicked.connect(self._on_start_click)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setObjectName("btn_secondary")
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self._on_pause_click)

        self.btn_stop = QPushButton("Finish and Export")
        self.btn_stop.setObjectName("btn_primary")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop_click)

        ctrl_row.addWidget(self.btn_start)
        ctrl_row.addWidget(self.btn_pause)
        ctrl_row.addWidget(self.btn_stop)
        session_layout.addLayout(ctrl_row)

        left_vbox.addWidget(session_card)
        grid_layout.addLayout(left_vbox, 1)

        # ── RIGHT COLUMN: Latest Slide Card ──────────────────────────────────
        preview_card = QFrame()
        preview_card.setProperty("class", "apple_card")
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(18, 16, 18, 16)
        preview_layout.setSpacing(14)

        # Header Row with Title + Horizontal Pill Live Badge
        prev_head = QHBoxLayout()
        prev_title = QLabel("Latest Slide")
        prev_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #1d1d1f;")
        
        live_badge = QLabel("Live")
        live_badge.setStyleSheet("color: #34c759; background-color: #e5f9e7; padding: 3px 10px; border-radius: 10px; font-size: 11px; font-weight: 700;")
        
        prev_head.addWidget(prev_title)
        prev_head.addStretch()
        prev_head.addWidget(live_badge)
        preview_layout.addLayout(prev_head)

        # Preview Container Frame
        self.preview_frame = QFrame()
        self.preview_frame.setStyleSheet("background-color: #fafafa; border: 1px solid #e5e5ea; border-radius: 10px;")
        self.preview_frame.setMinimumHeight(240)
        p_layout = QVBoxLayout(self.preview_frame)
        p_layout.setContentsMargins(8, 8, 8, 8)

        self.lbl_preview = QLabel("No slides captured yet")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setStyleSheet("color: #86868b; font-size: 13px; border: none; background: transparent;")
        p_layout.addWidget(self.lbl_preview)

        preview_layout.addWidget(self.preview_frame, 1)

        # Open Utility Buttons
        open_row = QHBoxLayout()
        self.btn_open_folder = QPushButton("Open Folder")
        self.btn_open_folder.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_folder.png")))
        self.btn_open_folder.clicked.connect(self._open_save_folder)

        self.btn_open_pdf = QPushButton("Open PDF")
        self.btn_open_pdf.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_pdf.png")))
        self.btn_open_pdf.setEnabled(False)
        self.btn_open_pdf.clicked.connect(self._open_pdf)

        open_row.addWidget(self.btn_open_folder)
        open_row.addWidget(self.btn_open_pdf)
        preview_layout.addLayout(open_row)

        grid_layout.addWidget(preview_card, 1)
        main_vbox.addLayout(grid_layout)

        # ----------------------------------------------------
        # 3. Footer Status Bar
        # ----------------------------------------------------
        footer = QFrame()
        footer.setObjectName("footer_bar")
        footer.setStyleSheet("""
            QFrame#footer_bar {
                background-color: transparent;
                border-top: 1px solid #e5e5ea;
            }
            QLabel#foot_note {
                color: #86868b;
                font-size: 12px;
                border: none;
                background: transparent;
            }
            QLabel#author_lbl {
                color: #007aff;
                font-size: 11px;
                font-weight: 600;
                border: none;
                background: transparent;
            }
            QLabel#shortcut_lbl {
                color: #86868b;
                font-size: 11px;
                font-family: monospace;
                background-color: #e8e8ed;
                border: none;
                border-radius: 5px;
                padding: 3px 9px;
            }
        """)
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(4, 12, 4, 4)

        foot_note = QLabel("Slides are saved automatically while recording.")
        foot_note.setObjectName("foot_note")

        author_lbl = QLabel("Made with ♥ by DaVibes (An & Manuel)")
        author_lbl.setObjectName("author_lbl")

        shortcut_lbl = QLabel("Cmd+S Stop Recording")
        shortcut_lbl.setObjectName("shortcut_lbl")

        foot_lay.addWidget(foot_note)
        foot_lay.addStretch(1)
        foot_lay.addWidget(author_lbl)
        foot_lay.addStretch(1)
        foot_lay.addWidget(shortcut_lbl)

        main_vbox.addWidget(footer)

    def _bring_app_to_front(self, app_name: str):
        """Uses non-blocking Popen to bring target app to front without lagging GUI."""
        if not app_name:
            return
        try:
            script = f'tell application "{app_name}" to activate'
            subprocess.Popen(["osascript", "-e", script])
        except Exception as e:
            print(f"Failed to activate app {app_name}: {e}")

    def _detect_owner_at_region(self, left, top, width, height):
        """Query Quartz to find which main app window sits under (left, top, width, height)."""
        if not QUARTZ_AVAILABLE:
            return None, None, None
        raw = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
            kCGNullWindowID
        )
        for w in raw:
            owner = w.get('kCGWindowOwnerName', '')
            win_id = w.get('kCGWindowNumber', 0)
            b = w.get('kCGWindowBounds', {})
            w_val = int(b.get('Width', 0))
            h_val = int(b.get('Height', 0))
            x_val = int(b.get('X', 0))
            y_val = int(b.get('Y', 0))

            if owner and owner not in ['SnapNote', 'MeetNote AI', 'Dock', 'Window Server', 'Control Center', 'Spotlight', 'Finder'] and w_val > 500 and h_val > 400:
                if not (x_val + w_val < left or x_val > left + width or y_val + h_val < top or y_val > top + height):
                    return owner, win_id, b
        return None, None, None

    def _smart_detect_presentation_content(self, win_region):
        """
        Uses OpenCV & screenshot analysis to detect presentation slides, YouTube video stream,
        or Google Meet / Zoom presentation canvas inside the target window.
        Trims browser URL bar, tab bar, and side controls for clean slide/video capture.
        """
        try:
            import mss
            import cv2
            import numpy as np

            with mss.mss() as sct:
                sct_img = sct.grab({
                    "left": int(win_region["left"]),
                    "top": int(win_region["top"]),
                    "width": int(win_region["width"]),
                    "height": int(win_region["height"])
                })
                frame = np.array(sct_img)

            h, w, _ = frame.shape
            if h > 200 and w > 200:
                # 1. Trim top ~80px browser tab & URL bar
                top_offset = min(int(h * 0.12), 85)
                content_crop = frame[top_offset:h, 0:w]

                # 2. Convert to grayscale & edges
                gray = cv2.cvtColor(content_crop, cv2.COLOR_BGRA2GRAY)
                blurred = cv2.GaussianBlur(gray, (5, 5), 0)
                edges = cv2.Canny(blurred, 30, 150)

                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
                dilated = cv2.dilate(edges, kernel, iterations=2)

                contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                best_rect = None
                best_area = 0
                min_area = (w * h) * 0.20

                for cnt in contours:
                    x, y, cw, ch = cv2.boundingRect(cnt)
                    area = cw * ch
                    aspect = float(cw) / float(ch) if ch > 0 else 0

                    # Presentation slides and videos usually have aspect ratio between 1.15 (4:3) and 2.4 (21:9)
                    if area > min_area and 1.15 <= aspect <= 2.4:
                        if area > best_area:
                            best_area = area
                            best_rect = (x, y + top_offset, cw, ch)

                if best_rect:
                    bx, by, bw, bh = best_rect
                    print(f"Smart Content Detector found video/presentation area: {bw}x{bh} at offset ({bx}, {by})")
                    return {
                        "left": win_region["left"] + bx,
                        "top": win_region["top"] + by,
                        "width": bw,
                        "height": bh
                    }
        except Exception as e:
            print(f"Smart content detection fallback: {e}")

        # Fallback: Trim browser tab/URL header (top ~70px) if window is large
        if win_region["height"] > 450:
            return {
                "left": win_region["left"],
                "top": win_region["top"] + 70,
                "width": win_region["width"],
                "height": win_region["height"] - 70
            }

        return win_region

    def _auto_detect_target(self):
        """Smart auto-detects the presentation / video stream area in the target window."""
        self._refresh_window_list()
        
        excluded_apps = ["SnapNote", "MeetNote", "MeetNote AI", "Python", "python", "Dock", "Window Server", "Control Center", "Spotlight", "System Settings", "System Preferences"]

        # 1. If user already chose a target window in the dropdown, preserve their selection!
        current_data = self.combo_windows.currentData()
        target_index = -1
        if isinstance(current_data, dict) and current_data.get("owner"):
            owner = current_data.get("owner", "")
            title = current_data.get("title", "")
            is_self = owner in excluded_apps or "SnapNote" in title or "MeetNote" in title or "Antigravity" in title or owner.lower() == "python"
            if not is_self:
                for i in range(self.combo_windows.count()):
                    if self.combo_windows.itemData(i) == current_data:
                        target_index = i
                        break

        # 2. If no target selected yet, pick top active non-self browser / app window
        if target_index == -1:
            for i in range(self.combo_windows.count()):
                data = self.combo_windows.itemData(i)
                if isinstance(data, dict) and data.get("owner"):
                    owner = data.get("owner", "")
                    title = data.get("title", "")
                    is_self = owner in excluded_apps or "SnapNote" in title or "MeetNote" in title or "Antigravity" in title or owner.lower() == "python"
                    if not is_self:
                        target_index = i
                        break

        if target_index != -1:
            self.combo_windows.blockSignals(True)
            self.combo_windows.setCurrentIndex(target_index)
            self.combo_windows.blockSignals(False)

            data = self.combo_windows.itemData(target_index)
            self.target_window_id = data["win_id"]
            self.target_owner_name = data.get("owner", "")
            window_region = data["region"]

            # Perform Smart OpenCV Presentation Content Detection
            smart_region = self._smart_detect_presentation_content(window_region)
            self.crop_region = smart_region

            self.lbl_area_status.setText("Smart Content Detected")
            self.lbl_area_status.setStyleSheet("color: #34c759; font-weight: 600; background-color: #e5f9e7; padding: 4px 10px; border-radius: 6px; font-size: 11px;")

            # Show outline overlay on detected region automatically
            self.btn_toggle_outline.setChecked(True)
            self.crop_monitor.set_monitored_region(self.crop_region)

    # ----------------------------------------------------
    # Window Detection Logic
    # ----------------------------------------------------
    def _refresh_window_list(self):
        current_data = self.combo_windows.currentData()
        self.combo_windows.blockSignals(True)
        self.combo_windows.clear()
        self.combo_windows.addItem("-- Select Target Window / Web Browser --", None)

        excluded_apps = ["SnapNote", "MeetNote", "MeetNote AI", "Python", "python", "Dock", "Window Server", "Control Center", "Spotlight", "System Settings", "System Preferences"]

        if QUARTZ_AVAILABLE:
            raw_windows = CGWindowListCopyWindowInfo(
                kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
                kCGNullWindowID
            )
            for w in raw_windows:
                owner = w.get('kCGWindowOwnerName', '')
                title = w.get('kCGWindowName', '')
                win_id = w.get('kCGWindowNumber', 0)
                bounds = w.get('kCGWindowBounds', {})

                w_val = int(bounds.get('Width', 0))
                h_val = int(bounds.get('Height', 0))
                x_val = int(bounds.get('X', 0))
                y_val = int(bounds.get('Y', 0))

                title_str = title.strip() if title else ""
                is_self = owner in excluded_apps or "SnapNote" in title_str or "MeetNote" in title_str or "Antigravity" in title_str or owner.lower() == "python"

                if owner and w_val > 400 and h_val > 300 and not is_self:
                    display_name = f"{owner} — {title_str}" if title_str else owner

                    win_data = {
                        "win_id": win_id,
                        "owner": owner,
                        "title": title_str,
                        "region": {"left": x_val, "top": y_val, "width": w_val, "height": h_val}
                    }
                    self.combo_windows.addItem(f"{display_name} ({w_val}x{h_val})", win_data)

        self.combo_windows.addItem("Custom Drag-to-Crop Region...", "CUSTOM")
        
        if current_data:
            for i in range(self.combo_windows.count()):
                if self.combo_windows.itemData(i) == current_data:
                    self.combo_windows.setCurrentIndex(i)
                    break

        self.combo_windows.blockSignals(False)

    def _on_window_dropdown_changed(self, index):
        data = self.combo_windows.currentData()
        if isinstance(data, dict):
            self.target_window_id = data["win_id"]
            self.target_owner_name = data.get("owner", "")
            window_region = {
                "left":   data["region"]["left"],
                "top":    data["region"]["top"],
                "width":  data["region"]["width"],
                "height": data["region"]["height"],
            }
            # Perform Smart OpenCV Presentation Content Detection
            self.crop_region = self._smart_detect_presentation_content(window_region)
            
            self.lbl_area_status.setText("Smart Content Detected")
            self.lbl_area_status.setStyleSheet("color: #34c759; font-weight: 600; background-color: #e5f9e7; padding: 4px 10px; border-radius: 6px; font-size: 11px;")
            
            if self.btn_toggle_outline.isChecked():
                self.crop_monitor.set_monitored_region(self.crop_region)
        elif data == "CUSTOM":
            self.target_window_id = None
            self.target_owner_name = ""
            self._on_select_area_click()

    def _on_toggle_outline(self, checked):
        if checked and self.crop_region:
            self.btn_toggle_outline.setStyleSheet("""
                QPushButton {
                    background-color: #007aff;
                    color: #ffffff;
                    border: 1px solid #007aff;
                    border-radius: 8px;
                    padding: 7px 14px;
                    min-height: 22px;
                    font-size: 13px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #0062cc;
                }
            """)
            self.btn_toggle_outline.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_outline_white.png")))
            self.crop_monitor.set_monitored_region(self.crop_region)
        else:
            self.btn_toggle_outline.setStyleSheet("""
                QPushButton {
                    background-color: #ffffff;
                    color: #1d1d1f;
                    border: 1px solid #d1d1d6;
                    border-radius: 8px;
                    padding: 7px 14px;
                    min-height: 22px;
                    font-size: 13px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #f2f2f7;
                }
            """)
            self.btn_toggle_outline.setIcon(QIcon(os.path.join(ICONS_DIR, "icon_outline.png")))
            self.crop_monitor.hide()

    # ----------------------------------------------------
    # Crop Area Overlay Logic
    # ----------------------------------------------------
    def _on_select_area_click(self):
        # Hide crop monitor overlay first to prevent window focus lag/crash
        self.crop_monitor.hide()
        if self.target_owner_name:
            self._bring_app_to_front(self.target_owner_name)
        self.hide()
        QTimer.singleShot(400, self.area_selector.start_selection)

    def _on_region_selected(self, region):
        self.show()
        self.crop_region = {
            "left":   region["left"],
            "top":    region["top"],
            "width":  region["width"],
            "height": region["height"],
        }

        # Auto-detect target app under crop region if no window selected yet
        if not self.target_owner_name and QUARTZ_AVAILABLE:
            detected_owner, detected_id, _ = self._detect_owner_at_region(
                region["left"], region["top"], region["width"], region["height"]
            )
            if detected_owner:
                self.target_owner_name = detected_owner
                self.target_window_id = detected_id

        self.lbl_area_status.setText("Area Selected")
        self.lbl_area_status.setStyleSheet("color: #34c759; font-weight: 600; background-color: #e5f9e7; padding: 4px 10px; border-radius: 6px; font-size: 11px;")
        
        if self.btn_toggle_outline.isChecked():
            self.crop_monitor.set_monitored_region(self.crop_region)

    def _on_selector_canceled(self):
        self.show()

    # ----------------------------------------------------
    # Event Handlers & Recording Controls
    # ----------------------------------------------------
    def _on_browse_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Select Save Folder", self.save_dir)
        if chosen:
            self.save_dir = chosen
            self.lbl_save_dir.setText(self.save_dir)

    def _on_start_click(self):
        # Auto-select top active web browser / app window if nothing selected yet
        if not self.target_owner_name and QUARTZ_AVAILABLE:
            self._auto_detect_target()

        if not self.crop_region and not self.target_owner_name:
            QMessageBox.warning(self, "Missing Target",
                                "Please select a Target Window or draw a Crop Area first!")
            return

        # Reset session UI & stats for fresh recording
        self.card_slides.set_value("0", "#1d1d1f")
        self.card_duplicates.set_value("0", "#1d1d1f")
        self.card_pdf.set_value("Pending", "#ff9500")
        self.lbl_timer.setText("00:00:00")
        self.lbl_ai_progress.setText("")
        self.lbl_ai_progress.setVisible(False)
        self.lbl_preview.setPixmap(QPixmap())
        self.lbl_preview.setText("No slides captured yet")
        self.btn_open_pdf.setEnabled(False)

        session_name = self.txt_session.text().strip() or "Meeting"
        self.capture_engine.configure(
            screen_region=self.crop_region,
            save_dir=self.save_dir,
            session_name=session_name,
            target_app=self.target_owner_name,
            window_id=self.target_window_id,
        )

        if self.btn_toggle_outline.isChecked() and self.crop_region:
            self.crop_monitor.set_monitored_region(self.crop_region)

        if self.target_owner_name:
            self._bring_app_to_front(self.target_owner_name)

        if self.capture_engine.start():
            self.btn_start.setEnabled(False)
            self.btn_pause.setEnabled(True)
            self.btn_stop.setEnabled(True)
            self.card_pdf.set_value("Pending", "#ff9500")

            # Hide main window and show floating mini bar in top right corner
            self.hide()
            screen_geom = self.screen().geometry()
            self.floating_bar.move(screen_geom.width() - 440, 50)
            self.floating_bar.show()

    def _on_pause_click(self):
        if self.capture_engine.is_paused:
            self.capture_engine.start()
            self.btn_pause.setText("Pause")
            self.floating_bar.update_status(is_paused=False)
        else:
            self.capture_engine.pause()
            self.btn_pause.setText("Resume")
            self.floating_bar.update_status(is_paused=True)

    def _on_manual_snap_click(self):
        if self.capture_engine.force_capture_slide():
            self.floating_bar.lbl_status.setText("● Snapped!")
            self.floating_bar.lbl_status.setStyleSheet("color: #34c759; border: none;")
            QTimer.singleShot(1000, lambda: self.floating_bar.update_status(self.capture_engine.is_paused))

    def _on_stop_click(self):
        if not self.capture_engine.is_running:
            return
        self.floating_bar.hide()
        self.show()
        pdf_path = self.capture_engine.stop()
        self.btn_start.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("Pause")
        self.btn_stop.setEnabled(False)

    def _on_status_changed(self, status):
        if status == "Recording":
            self.lbl_status.setText("● Recording")
            self.lbl_status.setStyleSheet("color: #ff3b30; font-weight: 700; font-size: 13px;")
        elif status == "Paused":
            self.lbl_status.setText("● Paused")
            self.lbl_status.setStyleSheet("color: #ffcc00; font-weight: 700; font-size: 13px;")
        else:
            self.lbl_status.setText("● Ready")
            self.lbl_status.setStyleSheet("color: #34c759; font-weight: 700; font-size: 13px;")

    def _on_elapsed_updated(self, str_time):
        self.lbl_timer.setText(str_time)
        self.floating_bar.update_timer(str_time)

    def _on_slide_captured(self, count, file_path, preview_bytes):
        self.card_slides.set_value(str(count), "#1d1d1f")
        self.floating_bar.update_count(count)
        
        pixmap = QPixmap()
        pixmap.loadFromData(preview_bytes)
        scaled = pixmap.scaled(
            self.preview_frame.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        self.lbl_preview.setPixmap(scaled)

    def _on_duplicate_skipped(self, count):
        self.card_duplicates.set_value(str(count), "#1d1d1f")

    def _animate_ai_dots(self):
        if not self.current_ai_base_text or self.current_ai_color != "#ff9500":
            self.ai_anim_timer.stop()
            return
        self.dot_counter = (self.dot_counter % 3) + 1
        dots = "." * self.dot_counter
        anim_text = f"{self.current_ai_base_text}{dots}"
        self.lbl_ai_progress.setText(anim_text)
        if hasattr(self, "active_complete_dialog") and self.active_complete_dialog and self.active_complete_dialog.isVisible():
            try:
                self.active_complete_dialog.update_ai_status(anim_text, self.current_ai_color)
            except Exception:
                pass

    def _auto_hide_ai_progress(self):
        if self.current_ai_color != "#ff9500":
            self.lbl_ai_progress.setVisible(False)

    def _on_ai_status_updated(self, status_text, color_hex):
        # Update the small AI progress label under stat cards (does NOT touch card_pdf number)
        self.lbl_ai_progress.setVisible(True)
        base = status_text.rstrip(".")
        self.current_ai_base_text = base
        self.current_ai_color = color_hex
        self.lbl_ai_progress.setText(status_text)
        self.lbl_ai_progress.setStyleSheet(f"color: {color_hex}; font-size: 12px; font-weight: 600;")
        
        if color_hex == "#ff9500":
            # AI Scanning active: Disable Start Capture button until scanning finishes or user clicks Skip
            self.btn_start.setEnabled(False)
            self.btn_start.setToolTip("AI Study Guide generation in progress... Please wait or click Skip in the completion dialog.")
            if not self.ai_anim_timer.isActive():
                self.dot_counter = 0
                self.ai_anim_timer.start()
        else:
            # AI Scanning finished or error: Re-enable Start Capture button
            self.btn_start.setEnabled(True)
            self.btn_start.setToolTip("")
            self.ai_anim_timer.stop()
            # Auto-hide the AI progress label after 4 seconds when complete
            QTimer.singleShot(4000, self._auto_hide_ai_progress)

        if hasattr(self, "active_complete_dialog") and self.active_complete_dialog and self.active_complete_dialog.isVisible():
            try:
                self.active_complete_dialog.update_ai_status(status_text, color_hex)
            except Exception:
                pass

    def _cancel_ai_generation(self):
        """Cancel background AI generation thread immediately when user clicks Skip."""
        self.capture_engine.cancel_ai_generation()
        self.ai_anim_timer.stop()
        self.current_ai_color = "#86868b"
        self.lbl_ai_progress.setText("")
        self.lbl_ai_progress.setVisible(False)
        self.btn_start.setEnabled(True)
        self.btn_start.setToolTip("")
        if hasattr(self, "active_complete_dialog") and self.active_complete_dialog and self.active_complete_dialog.isVisible():
            try:
                self.active_complete_dialog.update_ai_status("AI Notes: Skipped", "#86868b")
            except Exception:
                pass

    def _on_session_completed(self, pdf_path, total_saved, total_skipped):
        self.floating_bar.hide()
        self.show()
        self.pdf_path = pdf_path
        if pdf_path and os.path.exists(pdf_path):
            self.btn_open_pdf.setEnabled(True)
            self.card_pdf.set_value("Exported", "#34c759")
            
            # Show NON-BLOCKING completion dialog (show() not exec()) so UI stays responsive
            dlg = CaptureCompleteDialog(self, pdf_path, total_saved, total_skipped, self.save_dir)
            dlg.cancel_ai_requested = self._cancel_ai_generation
            self.active_complete_dialog = dlg
            dlg.show()  # Non-blocking! User can toggle outline, interact with app normally
        else:
            QMessageBox.information(
                self,
                "Session Finished",
                f"Meeting finished. Total slides saved: {total_saved}"
            )

    def _open_save_folder(self):
        if os.path.exists(self.save_dir):
            if sys.platform == "darwin":
                subprocess.Popen(["open", self.save_dir])
            elif sys.platform == "win32":
                os.startfile(self.save_dir)
            else:
                subprocess.Popen(["xdg-open", self.save_dir])

    def _open_pdf(self):
        if self.pdf_path and os.path.exists(self.pdf_path):
            if sys.platform == "darwin":
                subprocess.Popen(["open", self.pdf_path])
            elif sys.platform == "win32":
                os.startfile(self.pdf_path)
            else:
                subprocess.Popen(["xdg-open", self.pdf_path])
