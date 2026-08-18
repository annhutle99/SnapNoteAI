import cv2
import numpy as np

class SlideDetector:
    """
    OpenCV-powered engine to detect slide transitions and filter out duplicate slides.
    Designed for high sensitivity to capture even subtle slide updates, bullet points, and diagram changes.
    """
    def __init__(self, change_threshold: float = 0.008, duplicate_threshold: float = 0.004):
        """
        :param change_threshold: Minimum difference ratio (0.0 to 1.0) to register a new slide change.
        :param duplicate_threshold: Difference ratio below which two images are considered duplicates.
        """
        self.change_threshold = change_threshold
        self.duplicate_threshold = duplicate_threshold

    @staticmethod
    def _preprocess(frame: np.ndarray) -> np.ndarray:
        """Convert BGR/RGB to grayscale and apply slight blur to ignore minor noise."""
        if len(frame.shape) == 3 and frame.shape[2] == 4:
            # RGBA to GRAY
            gray = cv2.cvtColor(frame, cv2.COLOR_RGBA2GRAY)
        elif len(frame.shape) == 3:
            # RGB/BGR to GRAY
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        else:
            gray = frame
        
        # Resize to standard analysis resolution (640x360) for fast comparison
        resized = cv2.resize(gray, (640, 360))
        blurred = cv2.GaussianBlur(resized, (3, 3), 0)
        return blurred

    def calculate_difference(self, frame1: np.ndarray, frame2: np.ndarray) -> float:
        """
        Calculates normalized mean absolute difference between two frames.
        Returns a float between 0.0 (identical) and 1.0 (completely different).
        """
        p1 = self._preprocess(frame1)
        p2 = self._preprocess(frame2)
        diff = cv2.absdiff(p1, p2)
        score = np.mean(diff) / 255.0
        return float(score)

    def is_slide_changed(self, current_frame: np.ndarray, previous_frame: np.ndarray) -> bool:
        """Checks if current frame differs significantly from the immediate previous frame."""
        if previous_frame is None:
            return True
        diff = self.calculate_difference(current_frame, previous_frame)
        return diff >= self.change_threshold

    def is_duplicate_of_saved(self, current_frame: np.ndarray, saved_frames: list) -> bool:
        """Checks if current frame is a duplicate of any previously saved slide."""
        if not saved_frames:
            return False
        
        for saved_frame in saved_frames:
            diff = self.calculate_difference(current_frame, saved_frame)
            if diff < self.duplicate_threshold:
                return True
        return False
