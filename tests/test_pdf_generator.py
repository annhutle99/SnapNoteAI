import os
import tempfile
from PIL import Image
from export.pdf_generator import PDFGenerator

def test_pdf_generation():
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create 2 test PNG images
        img1_path = os.path.join(tmpdir, "slide_001.png")
        img2_path = os.path.join(tmpdir, "slide_002.png")
        pdf_path = os.path.join(tmpdir, "Slides.pdf")

        Image.new("RGB", (800, 600), color="blue").save(img1_path)
        Image.new("RGB", (800, 600), color="red").save(img2_path)

        success = PDFGenerator.generate_pdf([img1_path, img2_path], pdf_path)
        assert success
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0
