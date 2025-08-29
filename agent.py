import random
from scenes import BACKGROUNDS, CHARACTERS, GIFS

class VideoAgent:
    def __init__(self, language="English"):
        self.language = language

    def set_language(self, lang: str):
        self.language = lang

    def generate_scene(self, prompt_line: str, idx: int):
        background = random.choice(BACKGROUNDS)
        character = random.choice(CHARACTERS)
        motion = random.choice(GIFS)

        dialogue = f"[{self.language}] {prompt_line}"

        return {
            "index": idx,
            "duration": 5,  # seconds per scene
            "background": background,
            "character": character,
            "motion": motion,  # optional gif overlay
            "dialogue": dialogue,
            "resolution": [1280, 720],
        }

    def generate_video_plan(self, script: str):
        scenes = []
        # split by line or period
        raw_parts = [p.strip() for p in script.replace("\n", ".").split(".") if p.strip()]
        if not raw_parts:
            raw_parts = ["Intro", "Middle", "End"]
        for i, part in enumerate(raw_parts, start=1):
            scenes.append(self.generate_scene(part, i))
        return scenes
from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route("/generate", methods=["POST"])
def generate_video():
    data = request.get_json()
    scene = data.get("scene")
    language = data.get("language", "en")  # default English

    # ⚡ Yahan AI video generation ka code hoga
    # Example: agar Urdu select hai tu Urdu voiceover + subtitles bano
    video_url = f"http://yourserver.com/videos/{language}_video.mp4"

    return jsonify({"videoUrl": video_url})

if __name__ == "__main__":
    app.run(debug=True)
