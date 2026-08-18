import numpy as np
import pytest
from capture.slide_detector import SlideDetector

def test_slide_detector_identical():
    detector = SlideDetector()
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    diff = detector.calculate_difference(img, img)
    assert diff == 0.0
    assert not detector.is_slide_changed(img, img)

def test_slide_detector_different():
    detector = SlideDetector()
    img1 = np.zeros((100, 100, 3), dtype=np.uint8)
    img2 = np.full((100, 100, 3), 255, dtype=np.uint8)
    diff = detector.calculate_difference(img1, img2)
    assert diff > 0.9
    assert detector.is_slide_changed(img2, img1)

def test_duplicate_check():
    detector = SlideDetector()
    img1 = np.zeros((100, 100, 3), dtype=np.uint8)
    img2 = np.zeros((100, 100, 3), dtype=np.uint8)
    assert detector.is_duplicate_of_saved(img2, [img1])
