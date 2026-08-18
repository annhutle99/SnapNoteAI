import os
import threading
import subprocess
import tempfile
import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from capture.slide_detector import SlideDetector
from export.pdf_generator import PDFGenerator

try:
    import Quartz
    QUARTZ_AVAILABLE = True
except ImportError:
    QUARTZ_AVAILABLE = False


class CaptureEngine(QObject):
    """
    MeetNote AI Capture Engine.

    Uses Quartz CGWindowListCreateImage with kCGWindowListOptionIncludingWindow and exact CGImageGetBytesPerRow
    stride handling to extract crystal-clear 100% un-distorted window images directly from macOS Window Server.
    """

    slide_captured       = Signal(int, str, bytes)   # (count, path, png_bytes)
    duplicate_skipped    = Signal(int)               # cumulative skips
    capture_status_changed = Signal(str)             # "Recording" | "Paused" | "Stopped"
    elapsed_updated      = Signal(str)               # "HH:MM:SS" elapsed session time
    session_completed    = Signal(str, int, int)     # (pdf_path, saved, skipped)
    ai_status_updated    = Signal(str, str)          # (status_text, color_hex)

    def __init__(self, check_interval_ms: int = 500):
        super().__init__()
        self.check_interval_ms = check_interval_ms
        self.detector = SlideDetector(change_threshold=0.008, duplicate_threshold=0.004)

        # Set by configure()
        self.screen_region: dict  = None   # {left, top, width, height} abs screen coords
        self.target_window_id: int = None  # macOS Window ID for direct capture
        self.target_app: str      = None   # App name e.g. "Microsoft Edge"
        self.save_dir:   str      = None
        self.session_name: str    = "Meeting"

        # Runtime
        self.is_running  = False
        self.is_paused   = False
        self._first_frame = True

        self.previous_frame    = None
        self.saved_frames      = []
        self.saved_image_paths = []
        self.slides_count      = 0
        self.skipped_count     = 0
        self.session_seconds   = 0
        self._ai_cancelled     = False
        self._ai_thread        = None

        self._timer = QTimer(self)
        self._timer.setInterval(self.check_interval_ms)
        self._timer.timeout.connect(self._process_frame)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._tick_clock)

    def configure(self, screen_region: dict, save_dir: str,
                  session_name: str = "Meeting",
                  target_app: str   = None,
                  window_id: int    = None,
                  owner_name: str   = None,
                  **kwargs):
        self.screen_region    = screen_region
        self.save_dir         = save_dir
        self.session_name     = session_name
        self.target_app       = target_app or owner_name
        self.target_window_id = window_id
        os.makedirs(self.save_dir, exist_ok=True)

    def start(self) -> bool:
        if not self.save_dir:
            print("[Engine] ERROR: no save_dir configured.")
            return False
        if not self.screen_region and not self.target_window_id and not self.target_app:
            print("[Engine] ERROR: no capture target configured.")
            return False

        if self.is_running and not self.is_paused:
            return False

        if self.is_paused:
            self.is_paused = False
            self.capture_status_changed.emit("Recording")
            self._timer.start()
            self._clock_timer.start()
            return True

        # Fresh start
        self.is_running    = True
        self.is_paused     = False
        self._first_frame  = True
        self.slides_count  = 0
        self.skipped_count = 0
        self.session_seconds = 0
        self.saved_frames  = []
        self.saved_image_paths = []
        self.previous_frame = None

        self.capture_status_changed.emit("Recording")
        self.elapsed_updated.emit("00:00:00")

        # Resolve live main window ID for target application
        self._refresh_window_id()

        # Capture first frame immediately
        self._process_frame()
        self._timer.start()
        self._clock_timer.start()
        print(f"[Engine] Started — target_app={self.target_app} win_id={self.target_window_id} region={self.screen_region}")
        return True

    def pause(self):
        if self.is_running and not self.is_paused:
            self.is_paused = True
            self._timer.stop()
            self._clock_timer.stop()
            self.capture_status_changed.emit("Paused")

    def stop(self) -> str:
        if not self.is_running:
            return ""
        self.is_running = False
        self.is_paused  = False
        self._timer.stop()
        self._clock_timer.stop()
        self.capture_status_changed.emit("Stopped")

        pdf_path = ""
        if self.saved_image_paths:
            safe_name = self.session_name.replace(" ", "_")
            pdf_path  = os.path.join(self.save_dir, f"{safe_name}_Slides.pdf")
            PDFGenerator.generate_pdf(self.saved_image_paths, pdf_path)

            # Trigger AI Study Notes processing asynchronously in background thread (0 UI delay)
            try:
                from utils.ai_note_generator import get_gemini_api_key, process_session_ai_notes
                api_key = get_gemini_api_key()
                if api_key:
                    saved_paths_copy = list(self.saved_image_paths)
                    sess_name = self.session_name
                    s_dir = self.save_dir
                    self._ai_cancelled = False

                    def _run_ai_background():
                        try:
                            print(f"[Engine] Starting background AI Study Guide generation for {len(saved_paths_copy)} slides...")
                            self.ai_status_updated.emit(f"AI Notes: Analyzing {len(saved_paths_copy)} slides", "#ff9500")

                            def _on_ai_progress(curr, total, msg):
                                if self._ai_cancelled:
                                    raise InterruptedError("AI generation cancelled by user")
                                self.ai_status_updated.emit(f"AI Notes: {msg}", "#ff9500")

                            raw_txs, org_guide, md_path = process_session_ai_notes(
                                saved_paths_copy,
                                sess_name,
                                s_dir,
                                api_key=api_key,
                                progress_callback=_on_ai_progress,
                                cancel_check=lambda: self._ai_cancelled
                            )
                            if self._ai_cancelled:
                                print("[Engine] AI generation was cancelled by user. No AI Notes (.md) or AI Study Guide saved.")
                                if md_path and os.path.exists(md_path):
                                    try:
                                        os.remove(md_path)
                                    except Exception:
                                        pass
                                return
                            if raw_txs and org_guide:
                                guide_pdf_path = os.path.join(s_dir, f"{safe_name}_AI_Study_Guide.pdf")
                                PDFGenerator.generate_study_guide_pdf(
                                    raw_txs,
                                    org_guide,
                                    sess_name,
                                    guide_pdf_path
                                )
                                print(f"[Engine] SUCCESS: AI Study Guide PDF generated -> {guide_pdf_path}")
                                self.ai_status_updated.emit("AI Study Guide & Notes Ready", "#34c759")
                            else:
                                self.ai_status_updated.emit("AI Note Generation Failed", "#ff3b30")
                        except InterruptedError:
                            print("[Engine] AI generation cancelled by user. Cleaned up AI files.")
                            clean_md = os.path.join(s_dir, f"{safe_name}_Notes.md")
                            if os.path.exists(clean_md):
                                try:
                                    os.remove(clean_md)
                                except Exception:
                                    pass
                        except Exception as background_err:
                            if not self._ai_cancelled:
                                print(f"[Engine] Background AI generation error: {background_err}")
                                self.ai_status_updated.emit("AI Note Generation Error", "#ff3b30")

                    self._ai_thread = threading.Thread(target=_run_ai_background, daemon=True)
                    self._ai_thread.start()
            except Exception as ai_err:
                print(f"[Engine] AI Study Guide setup error: {ai_err}")

        self.session_completed.emit(pdf_path, self.slides_count, self.skipped_count)
        return pdf_path

    def cancel_ai_generation(self):
        """Cancel the background AI Study Guide generation."""
        self._ai_cancelled = True
        print("[Engine] AI generation cancel requested by user.")

    @Slot()
    def force_capture_slide(self) -> bool:
        """Manually forces a slide snapshot on demand."""
        if not self.is_running:
            return False
        try:
            img = self._grab_image()
            if img is None:
                return False
            frame = np.array(img)
            self._save_slide(img, frame)
            print("[Engine] Manually forced slide capture!")
            return True
        except Exception as exc:
            print(f"[Engine] Manual capture error: {exc}")
            return False

    @Slot()
    def _tick_clock(self):
        if not self.is_running or self.is_paused:
            return
        self.session_seconds += 1
        hrs = self.session_seconds // 3600
        mins = (self.session_seconds % 3600) // 60
        secs = self.session_seconds % 60
        str_time = f"{hrs:02d}:{mins:02d}:{secs:02d}"
        self.elapsed_updated.emit(str_time)

    def _get_live_window_info(self) -> tuple:
        """Prioritizes the locked target_window_id so capture stays 100% focused on chosen app window."""
        if not QUARTZ_AVAILABLE:
            return (self.target_window_id, None)

        raw = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID
        )

        # 1. Prioritize stored target_window_id if it remains valid
        if self.target_window_id:
            for w in raw:
                if w.get('kCGWindowNumber') == int(self.target_window_id):
                    b = w.get('kCGWindowBounds', {})
                    bounds = {
                        'left': int(b.get('X', 0)),
                        'top': int(b.get('Y', 0)),
                        'width': int(b.get('Width', 0)),
                        'height': int(b.get('Height', 0))
                    }
                    return (int(self.target_window_id), bounds)

        # 2. Fallback to searching by target owner name (main window: width > 500, height > 400)
        best_id = None
        best_bounds = None
        max_area = 0

        if self.target_app:
            for w in raw:
                owner = w.get('kCGWindowOwnerName', '')
                win_id = w.get('kCGWindowNumber', 0)
                layer = w.get('kCGWindowLayer', 99)
                b = w.get('kCGWindowBounds', {})
                w_val = int(b.get('Width', 0))
                h_val = int(b.get('Height', 0))

                if owner == self.target_app and layer == 0 and w_val > 500 and h_val > 400:
                    area = w_val * h_val
                    if area > max_area:
                        max_area = area
                        best_id = win_id
                        best_bounds = {
                            'left': int(b.get('X', 0)),
                            'top': int(b.get('Y', 0)),
                            'width': w_val,
                            'height': h_val
                        }

        if best_id:
            return (best_id, best_bounds)

        return (self.target_window_id, None)

    def _refresh_window_id(self):
        win_id, _ = self._get_live_window_info()
        if win_id:
            self.target_window_id = win_id
            print(f"[Engine] Resolved live Window ID for '{self.target_app}': {win_id}")

    def _grab_image(self) -> Image.Image:
        """
        Guaranteed Isolated Window Capture:
        Uses Quartz CGWindowListCreateImage with kCGWindowListOptionIncludingWindow and exact CGImageGetBytesPerRow
        stride handling to extract crystal-clear 100% un-distorted window images directly from macOS Window Server.
        """
        win_id, win_bounds = self._get_live_window_info()

        if win_id and QUARTZ_AVAILABLE:
            img = None
            try:
                # Primary: Quartz CGWindowListCreateImage with kCGWindowListOptionIncludingWindow
                cg_img = Quartz.CGWindowListCreateImage(
                    Quartz.CGRectNull,
                    Quartz.kCGWindowListOptionIncludingWindow,
                    win_id,
                    Quartz.kCGWindowImageBoundsIgnoreFraming
                )
                if cg_img:
                    w_px = Quartz.CGImageGetWidth(cg_img)
                    h_px = Quartz.CGImageGetHeight(cg_img)
                    bpr  = Quartz.CGImageGetBytesPerRow(cg_img)
                    raw_bytes = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg_img))
                    img = Image.frombytes("RGBA", (w_px, h_px), raw_bytes, "raw", "BGRA", bpr, 1).convert("RGB")
            except Exception as e:
                print(f"[Engine] Quartz window isolation error: {e}")

            # Secondary: macOS screencapture CLI fallback
            if img is None:
                try:
                    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
                        tmp = f.name
                    result = subprocess.run(
                        ['screencapture', '-x', '-l', str(win_id), tmp],
                        capture_output=True, timeout=4
                    )
                    if result.returncode == 0 and os.path.exists(tmp):
                        img = Image.open(tmp).convert('RGB')
                        os.unlink(tmp)
                    else:
                        if os.path.exists(tmp):
                            os.unlink(tmp)
                except Exception as e:
                    print(f"[Engine] screencapture error: {e}")

            if img is not None:
                # Sub-crop inside window if user drew a presentation crop box
                if self.screen_region and 'left' in self.screen_region and win_bounds and win_bounds['width'] > 0:
                    win_x = win_bounds['left']
                    win_y = win_bounds['top']
                    win_w = win_bounds['width']
                    win_h = win_bounds['height']

                    scale_x = img.width / win_w
                    scale_y = img.height / win_h

                    r = self.screen_region
                    rel_x = max(0, r['left'] - win_x)
                    rel_y = max(0, r['top'] - win_y)

                    x1 = int(rel_x * scale_x)
                    y1 = int(rel_y * scale_y)
                    x2 = int((rel_x + r['width']) * scale_x)
                    y2 = int((rel_y + r['height']) * scale_y)

                    if x2 > x1 and y2 > y1:
                        img = img.crop((x1, y1, min(img.width, x2), min(img.height, y2)))
                return img

        # Fallback to screen mss capture ONLY if NO window was targeted at all
        if not self.target_app and not self.target_window_id and self.screen_region:
            try:
                import mss
                r = self.screen_region
                region = {'left': int(r['left']), 'top': int(r['top']),
                          'width': int(r['width']), 'height': int(r['height'])}
                with mss.MSS() as sct:
                    shot = sct.grab(region)
                    return Image.frombytes('RGB', shot.size, shot.rgb)
            except Exception as e:
                print(f"[Engine] mss error: {e}")

        return None

    @Slot()
    def _process_frame(self):
        if not self.is_running or self.is_paused:
            return
        try:
            img = self._grab_image()
            if img is None:
                return

            frame = np.array(img)

            if self._first_frame:
                self._first_frame = False
                self._save_slide(img, frame)
                return

            if self.detector.is_slide_changed(frame, self.previous_frame):
                if not self.detector.is_duplicate_of_saved(frame, self.saved_frames):
                    self._save_slide(img, frame)
                else:
                    self.skipped_count += 1
                    self.previous_frame = frame
                    self.duplicate_skipped.emit(self.skipped_count)
            else:
                self.previous_frame = frame

        except Exception as exc:
            print(f"[Engine] Frame error: {exc}")

    def _save_slide(self, img: Image.Image, frame: np.ndarray):
        self.slides_count += 1
        safe_name = self.session_name.strip().replace(" ", "_").replace("/", "_") if self.session_name else "Meeting"
        filename  = f"{safe_name}_slide_{self.slides_count:03d}.png"
        file_path = os.path.join(self.save_dir, filename)
        img.save(file_path, 'PNG')

        self.saved_frames.append(frame)
        self.saved_image_paths.append(file_path)
        self.previous_frame = frame

        with open(file_path, 'rb') as fh:
            preview_bytes = fh.read()

        print(f"[Engine] Saved slide {self.slides_count} → {file_path}")
        self.slide_captured.emit(self.slides_count, file_path, preview_bytes)
