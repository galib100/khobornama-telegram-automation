"""Builds the animated 9:16 Khobornama Reels scene (see reels_scene.html)."""
import json
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
SCENE_FILE = ASSETS / "reels_scene.html"
FONT_FILE = ASSETS / "assets" / "fonts" / "AnekBangla.ttf"


def build_scene_html(data: dict) -> str:
    # "</" is escaped so a headline can never close the <script> block it is embedded in
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (
        SCENE_FILE.read_text(encoding="utf-8")
        .replace("__FONT_URL__", FONT_FILE.as_uri())
        .replace("__DATA__", payload)
    )
