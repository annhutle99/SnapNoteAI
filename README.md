# SnapNote AI

SnapNote AI is a native macOS application designed to automatically capture lecture and presentation slides during live meetings or online videos. It detects slide transitions using computer vision, compiles high-resolution PDF slide decks, and leverages Gemini Vision models to synthesize textbook-quality AI study guides with zero manual note-taking.

![SnapNote AI Interface](assets/app_preview.png)

## Core Capabilities

- **Automated Slide Capture**: Real-time OpenCV image analysis detects slide changes and ignores redundant content.
- **Smart Duplicate Suppression**: Perceptual hashing algorithms filter out repetitive frames to keep slide decks clean.
- **Instant Vector PDF Compilation**: Automatically generates a structured PDF containing high-quality screenshots from your recording session.
- **Gemini Vision AI Study Guide Synthesis**: Uses Google Gemini multimodal APIs to extract verbatim slide text, code blocks, and mathematical formulas, followed by a structured study guide with key definitions and practice Q&As.
- **Window Target & Crop Overlays**: Seamlessly target specific browser windows or define custom presentation crop areas with interactive screen overlays.
- **Asynchronous Pipeline**: Background processing thread ensures the graphical interface remains responsive throughout recording and AI note generation.

## System Architecture

```
+------------------+     +-------------------+     +--------------------+
|  Screen & Window | --> |   Slide Detector  | --> |   Vector PDF Engine|
|     Capture      |     |  (OpenCV Hashing) |     | (ReportLab Output) |
+------------------+     +-------------------+     +--------------------+
                                                             |
                                                             v
                                                   +--------------------+
                                                   | Gemini Vision API  |
                                                   | AI Note Synthesis  |
                                                   +--------------------+
```

## Getting Started

### Prerequisites

- macOS 12.0 or later
- Python 3.10+
- Google Gemini API Key (optional, required for AI study guide features)

### Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/annhutle99/SnapNoteAI.git
   cd SnapNoteAI
   ```

2. Set up a Python virtual environment:
   ```bash
   python3 -m venv env312
   source env312/bin/activate
   ```

3. Install required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Launch SnapNote AI:
   ```bash
   ./run_app.sh
   ```

## Configuration

SnapNote AI retrieves your Gemini API key from environment variables or local configuration files:

- Environment Variable: `export GEMINI_API_KEY="your_api_key_here"`
- Configuration File: `~/.snapnote_config.json`

## Keyboard Shortcuts

- **Ctrl+S**: Finish recording session and export slide PDF immediately.

## Output Files

Captured sessions are stored in your selected output directory:

- `SessionName_Slides.pdf`: High-resolution compiled slide presentation PDF.
- `SessionName_AI_Study_Guide.pdf`: Synthesized AI study guide and verbatim slide transcriptions.
- `SessionName_Notes.md`: Markdown file containing verbatim transcriptions and organized study notes.
- `SessionName_slide_XXX.png`: Individual slide screen captures.

## License

Distributed under the MIT License. See `LICENSE` for more information.
