import os
import sys
import json
import time
import base64
import urllib.request
import urllib.error

def get_gemini_api_key():
    """Retrieves Gemini API Key from environment, .env file, or ~/.snapnote_config.json."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key

    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("GEMINI_API_KEY="):
                        k = line.split("=", 1)[1].strip()
                        if k:
                            return k
        except Exception:
            pass

    config_path = os.path.expanduser("~/.snapnote_config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                k = data.get("gemini_api_key", "").strip()
                if k:
                    return k
        except Exception:
            pass

    return ""


def call_gemini_api(prompt, image_path=None, api_key=None):
    """Sends prompt and optional slide image to Google AI Studio Gemini API via urllib REST.
    Includes automatic retry with exponential backoff for HTTP 429 rate limit errors."""
    if not api_key:
        api_key = get_gemini_api_key()

    if not api_key:
        print("[AI Notes] No Gemini API Key configured.")
        return ""

    # Primary models with fallbacks (prioritizing gemini-3.6-flash and gemini-3.5-flash)
    models = [
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.5-pro"
    ]
    
    parts = []
    if image_path and os.path.exists(image_path):
        try:
            with open(image_path, "rb") as f:
                img_b64 = base64.b64encode(f.read()).decode("utf-8")
            parts.append({
                "inline_data": {
                    "mime_type": "image/png",
                    "data": img_b64
                }
            })
        except Exception as e:
            print(f"[AI Notes] Error reading image {image_path}: {e}")

    parts.append({"text": prompt})

    payload = {
        "contents": [{"parts": parts}]
    }
    data_bytes = json.dumps(payload).encode("utf-8")

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        
        # Retry with exponential backoff for rate limits (429)
        max_retries = 3
        for attempt in range(max_retries):
            req = urllib.request.Request(
                url,
                data=data_bytes,
                headers={"Content-Type": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                    candidates = result.get("candidates", [])
                    if candidates:
                        parts_out = candidates[0].get("content", {}).get("parts", [])
                        if parts_out:
                            return parts_out[0].get("text", "").strip()
            except urllib.error.HTTPError as he:
                if he.code == 429 and attempt < max_retries - 1:
                    wait_secs = 2 ** (attempt + 1)
                    print(f"[AI Notes] Rate limited (429) on {model}, retrying in {wait_secs}s... (attempt {attempt+1}/{max_retries})")
                    time.sleep(wait_secs)
                    continue
                elif he.code == 404:
                    # Model not found — skip to next model
                    break
                else:
                    print(f"[AI Notes] Model {model} HTTP {he.code}: {he.reason}")
                    break
            except Exception as e:
                print(f"[AI Notes] Error calling model {model}: {e}")
                break

    return ""


def call_gemini_api_batch(prompt, image_paths, api_key=None):
    """Sends prompt and multiple slide images in a single batch request to Gemini."""
    if not api_key:
        api_key = get_gemini_api_key()

    if not api_key:
        return ""

    models = [
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.5-pro"
    ]

    parts = []
    for idx, img_path in enumerate(image_paths, 1):
        if img_path and os.path.exists(img_path):
            try:
                with open(img_path, "rb") as f:
                    img_b64 = base64.b64encode(f.read()).decode("utf-8")
                parts.append({"text": f"--- SLIDE {idx} ---"})
                parts.append({
                    "inline_data": {
                        "mime_type": "image/png",
                        "data": img_b64
                    }
                })
            except Exception as e:
                print(f"[AI Notes] Error reading slide {idx} ({img_path}): {e}")

    parts.append({"text": prompt})

    payload = {"contents": [{"parts": parts}]}
    data_bytes = json.dumps(payload).encode("utf-8")

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                candidates = result.get("candidates", [])
                if candidates:
                    parts_out = candidates[0].get("content", {}).get("parts", [])
                    if parts_out:
                        return parts_out[0].get("text", "").strip()
        except Exception as e:
            print(f"[AI Notes] Batch call error on {model}: {e}")
            continue

    return ""


def extract_slide_raw_transcript(image_path, slide_num, api_key=None):
    """Uses Gemini Vision to transcribe verbatim slide contents (text, code, math formulas)."""
    prompt = (
        f"You are extracting raw content from Slide #{slide_num}.\n"
        "Transcribe all visible text, bullet points, headers, code snippets, and math equations verbatim.\n"
        "Do not alter or edit the content. Format cleanly in Markdown under header '### Slide {slide_num}'."
    )
    res = call_gemini_api(prompt, image_path=image_path, api_key=api_key)
    if not res:
        res = f"### Slide #{slide_num}\n*(Slide screenshot captured)*"
    return res


def generate_organized_study_guide(raw_transcripts, session_name, api_key=None):
    """Synthesizes raw transcripts into a structured, textbook-style student AI Study Guide."""
    combined_raw = "\n\n".join(raw_transcripts)
    prompt = f"""You are an expert AI Study Assistant for university students.
Synthesize the following lecture/meeting slides for '{session_name}' into a structured, highly organized Student Study Guide.

Format your output in clean Markdown with the following exact section headers (do not use emojis):

# PART 2: ORGANIZED AI STUDY GUIDE

## EXECUTIVE SUMMARY
- Provide a clear, high-level summary of the main topic, context, and core takeaways.

## KEY CONCEPTS & DEFINITIONS
- Define key vocabulary terms, formulas, jargon, and principles for exam preparation.

## DETAILED LECTURE BREAKDOWN
- Group topics logically into structured subheadings with bullet points, explanations, code blocks, or math formulas.

## EXAM REVIEW & PRACTICE Q&A
- Provide 5 practice questions and detailed answers to help students test their knowledge.

Here is the raw content from all slides:
{combined_raw}
"""
    res = call_gemini_api(prompt, api_key=api_key)
    if not res:
        res = f"# PART 2: ORGANIZED AI STUDY GUIDE\n\n## EXECUTIVE SUMMARY\nSummary generated for {session_name}."
    return res


def process_session_ai_notes(image_paths, session_name, save_dir, api_key=None, progress_callback=None, cancel_check=None):
    """
    Main background entry point for generating AI Notes.
    Uses fast batch processing to transcribe slides and generate AI study guide in a single fast call.
    Returns (raw_transcripts, organized_guide, md_file_path).
    """
    if not api_key:
        api_key = get_gemini_api_key()

    if not api_key:
        print("[AI Notes] No API Key provided; skipping AI notes generation.")
        return [], "", ""

    if cancel_check and cancel_check():
        print("[AI Notes] Generation cancelled before start; skipping.")
        return [], "", ""

    total_slides = len(image_paths)
    print(f"[AI Notes] Starting Gemini processing for {total_slides} slides in '{session_name}'...")

    if progress_callback:
        try:
            progress_callback(1, total_slides, f"Analyzing {total_slides} slides")
        except (InterruptedError, Exception) as cb_err:
            if isinstance(cb_err, InterruptedError):
                raise

    # 1. High-Speed Batch Call for ALL slides
    batch_prompt = f"""You are analyzing a set of {total_slides} presentation/lecture slide screenshots for '{session_name}'.

Perform the following tasks:
1. Provide a verbatim text transcription for each slide under '### Slide 1', '### Slide 2', etc. (Include all headers, body text, code snippets, and math formulas).
2. Synthesize a structured, textbook-quality Student AI Study Guide.

Format your output in clean Markdown with the exact section headers below:

# PART 1: RAW SLIDE TRANSCRIPTS

[Verbatim slide transcriptions here]

---

# PART 2: ORGANIZED AI STUDY GUIDE

## EXECUTIVE SUMMARY
- Summary of the main topic and core takeaways.

## KEY CONCEPTS & DEFINITIONS
- Key vocabulary, formulas, principles, and jargon.

## DETAILED LECTURE BREAKDOWN
- Structured topic break-down with explanations and code/math blocks.

## EXAM REVIEW & PRACTICE Q&A
- 5 practice questions and answers.
"""

    batch_result = call_gemini_api_batch(batch_prompt, image_paths, api_key=api_key)

    if cancel_check and cancel_check():
        print("[AI Notes] Generation cancelled after batch call; skipping file save.")
        return [], "", ""

    raw_transcripts = []
    organized_guide = ""

    if batch_result and "PART 2:" in batch_result:
        # Successfully generated combined transcripts and study guide in 1 request!
        parts = batch_result.split("# PART 2:", 1)
        part1_str = parts[0].strip()
        part2_str = "# PART 2:" + parts[1].strip()

        # Parse slide transcripts
        slide_chunks = part1_str.split("### Slide")
        for chunk in slide_chunks:
            chunk_str = chunk.strip()
            if chunk_str:
                raw_transcripts.append("### Slide " + chunk_str)
        if not raw_transcripts:
            raw_transcripts = [part1_str]
        organized_guide = part2_str
    else:
        # Fallback to slide-by-slide transcription if batch call failed
        for idx, img_path in enumerate(image_paths, 1):
            if cancel_check and cancel_check():
                print("[AI Notes] Generation cancelled during slide loop; skipping file save.")
                return [], "", ""
            if progress_callback:
                try:
                    progress_callback(idx, total_slides, f"Scanning Slide {idx}")
                except (InterruptedError, Exception) as cb_err:
                    if isinstance(cb_err, InterruptedError):
                        raise
            tx = extract_slide_raw_transcript(img_path, idx, api_key=api_key)
            raw_transcripts.append(tx)
            if idx < total_slides:
                time.sleep(1.0)

        if progress_callback:
            try:
                progress_callback(total_slides, total_slides, "Writing Study Guide & Review Q&A")
            except Exception:
                pass
        organized_guide = generate_organized_study_guide(raw_transcripts, session_name, api_key=api_key)

    if cancel_check and cancel_check():
        print("[AI Notes] Generation cancelled before save; aborting.")
        return [], "", ""

    if progress_callback:
        try:
            progress_callback(total_slides, total_slides, "Completed")
        except Exception:
            pass

    # Combine Part 1 and Part 2 into a single master Markdown note
    full_md_content = f"# {session_name} — AI Study Guide & Notes\n\n"
    if raw_transcripts and "PART 1: RAW SLIDE TRANSCRIPTS" not in raw_transcripts[0]:
        full_md_content += "# PART 1: RAW SLIDE TRANSCRIPTS\n\n"
    full_md_content += "\n\n---\n\n".join(raw_transcripts)
    full_md_content += "\n\n---\n\n"
    full_md_content += organized_guide

    clean_name = session_name.replace(" ", "_").replace("/", "_")
    md_filename = f"{clean_name}_Notes.md"
    md_file_path = os.path.join(save_dir, md_filename)

    try:
        with open(md_file_path, "w", encoding="utf-8") as f:
            f.write(full_md_content)
        print(f"[AI Notes] Saved Markdown notes to: {md_file_path}")
    except Exception as e:
        print(f"[AI Notes] Error saving Markdown notes: {e}")

    return raw_transcripts, organized_guide, md_file_path
