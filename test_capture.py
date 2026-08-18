import os
import sys
import mss
import mss.tools
from PIL import Image

def test_screen_capture():
    print("Testing Screen Capture Engine...")
    
    with mss.mss() as sct:
        monitors = sct.monitors
        print(f"Detected {len(monitors) - 1} monitor(s):")
        for idx, mon in enumerate(monitors[1:], 1):
            print(f"  Monitor {idx}: {mon['width']}x{mon['height']} at ({mon['left']}, {mon['top']})")
        
        # Capture main monitor top-left 500x500 area as proof
        primary = monitors[1]
        region = {
            "top": primary["top"],
            "left": primary["left"],
            "width": 500,
            "height": 500
        }
        
        sct_img = sct.grab(region)
        output_filename = "test_capture_output.png"
        mss.tools.to_png(sct_img.rgb, sct_img.size, output=output_filename)
        
        if os.path.exists(output_filename):
            img = Image.open(output_filename)
            print(f"SUCCESS: Captured test region ({img.width}x{img.height}) -> {output_filename}")
            return True
        else:
            print("ERROR: Failed to save test capture output file.")
            return False

if __name__ == "__main__":
    success = test_screen_capture()
    sys.exit(0 if success else 1)
