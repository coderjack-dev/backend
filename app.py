import os
import io
import uuid
import tempfile
import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import (
    ImageClip,
    VideoFileClip,
    CompositeVideoClip,
)
from agent import VideoAgent

app = Flask(__name__)
CORS(app)

# Output dir
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)

TEMP_DIR = os.path.join(os.path.dirname(__file__), "tmp")
os.makedirs(TEMP_DIR, exist_ok=True)


def download_to_temp(url: str) -> str:
    """
    Download remote asset (image/gif) to a temp file and return local path.
    """
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        ext = ".gif" if "gif" in url.lower() else ".png"
        path = os.path.join(TEMP_DIR, f"{uuid.uuid4().hex}{ext}")
        with open(path, "wb") as f:
            f.write(r.content)
        return path
    except Exception:
        return ""


def text_image(dialogue: str, width: int, padding=30, font_size=36):
    """
    Render dialogue text to a transparent PNG using PIL (no ImageMagick needed).
    """
    # Try a default font
    try:
        font = ImageFont.truetype("arial.ttf", font_size)
    except Exception:
        font = ImageFont.load_default()

    # Create a temp large image to measure text
    temp_img = Image.new("RGBA", (width, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(temp_img)

    # Word-wrap
    words = dialogue.split()
    lines = []
    line = ""
    for w in words:
        test = (line + " " + w).strip()
        w_width, _ = draw.textsize(test, font=font)
        if w_width <= (width - 2 * padding):
            line = test
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)

    line_height = font_size + 8
    h = padding * 2 + line_height * len(lines)
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # text box background (semi-transparent)
    draw.rounded_rectangle(
        [(0, 0), (width, h)],
        radius=18,
        fill=(0, 0, 0, 150),
        outline=(255, 255, 255, 60),
        width=2,
    )

    y = padding
    for ln in lines:
        tw, th = draw.textsize(ln, font=font)
        x = (width - tw) // 2
        draw.text((x, y), ln, fill=(255, 255, 255, 230), font=font)
        y += line_height

    # save to temp
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    out_path = os.path.join(TEMP_DIR, f"text_{uuid.uuid4().hex}.png")
    with open(out_path, "wb") as f:
        f.write(buf.read())
    return out_path, h


def build_scene_clip(scene: dict):
    """
    Build a single scene clip with background, optional character PNG and optional GIF motion,
    plus dialogue subtitle box at bottom.
    """
    W, H = scene.get("resolution", [1280, 720])
    duration = float(scene.get("duration", 5))

    # Background
    bg_url = scene.get("background", "")
    bg_path = download_to_temp(bg_url) if bg_url else ""
    if not bg_path:
        # Solid color fallback
        img = Image.new("RGB", (W, H), (20, 20, 28))
        fallback = os.path.join(TEMP_DIR, f"bg_{uuid.uuid4().hex}.png")
        img.save(fallback)
        bg_path = fallback

    bg_clip = ImageClip(bg_path).set_duration(duration).resize((W, H))

    # Character (optional PNG)
    overlays = [bg_clip]
    char_url = scene.get("character", "")
    if char_url:
        char_path = download_to_temp(char_url)
        if char_path:
            char_clip = ImageClip(char_path).set_duration(duration)
            # scale character to 35% height
            ch = int(H * 0.5)
            char_clip = char_clip.resize(height=ch)
            # position bottom-left with margin
            char_clip = char_clip.set_position((int(W * 0.05), int(H * 0.45)))
            overlays.append(char_clip)

    # Motion GIF (optional)
    gif_url = scene.get("motion", "")
    if gif_url:
        gif_path = download_to_temp(gif_url)
        if gif_path:
            try:
                gif_clip = VideoFileClip(gif_path).loop(duration=duration)
                # resize to smaller overlay
                gif_clip = gif_clip.resize(height=int(H * 0.25))
                gif_clip = gif_clip.set_position((W - int(W * 0.35), int(H * 0.1)))
                overlays.append(gif_clip)
            except Exception:
                pass

    # Dialogue text image at bottom
    dialogue = scene.get("dialogue", "")
    if dialogue:
        text_png, text_h = text_image(dialogue, width=int(W * 0.9))
        text_clip = ImageClip(text_png).set_duration(duration)
        text_clip = text_clip.set_position(("center", H - text_h - int(H * 0.05)))
        overlays.append(text_clip)

    return CompositeVideoClip(overlays).set_duration(duration)


def render_video(plan: list, outfile: str):
    """
    Compose all scene clips and write final MP4.
    """
    clips = []
    for sc in plan:
        clips.append(build_scene_clip(sc))
    final = sum(clips)  # concatenate
    out_path = os.path.join(OUTPUT_DIR, outfile)
    # bitrate low to be CPU-friendly
    final.write_videofile(
        out_path,
        fps=24,
        codec="libx264",
        audio=False,   # voice-over add later if needed
        preset="veryfast",
        bitrate="1500k",
        threads=2
    )
    # close clips
    for c in clips:
        c.close()
    final.close()
    return out_path


@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(force=True)
    language = data.get("language", "English")
    script = data.get("script", "")

    agent = VideoAgent(language)
    plan = agent.generate_video_plan(script)

    return jsonify({"ok": True, "video_plan": plan})


@app.route("/render", methods=["POST"])
def render():
    """
    Body:
    {
      "language": "English",
      "script": "Your story here. Split by sentences for scenes."
    }
    -> returns { ok, file, download_url }
    """
    data = request.get_json(force=True)
    language = data.get("language", "English")
    script = data.get("script", "")

    agent = VideoAgent(language)
    plan = agent.generate_video_plan(script)

    filename = f"video_{uuid.uuid4().hex}.mp4"
    try:
        out_path = render_video(plan, filename)
        return jsonify({
            "ok": True,
            "file": filename,
            "download_url": f"/download/{filename}",
            "scenes": plan
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/download/<path:fname>", methods=["GET"])
def download(fname):
    return send_from_directory(OUTPUT_DIR, fname, as_attachment=True)


if __name__ == "__main__":
    # Local dev
    app.run(host="0.0.0.0", port=5000, debug=True)
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
