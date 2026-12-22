#!/usr/bin/env python3
"""
Khobornama Automated Top 20 Reels Video Generator (9:16 / 1080x1920)

reels_scene.html draws the whole reel as a function of time. Headless Chrome renders it frame by
frame (several browsers in parallel), ffmpeg encodes it, and reels_audio.py supplies a score whose
beats line up with the cuts.
"""

import argparse
import asyncio
import base64
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

try:
    from .generator_core import fetch_image_bytes, get_browser_path
    from .reels_audio import build_soundtrack
    from .reels_templates import build_scene_html
except ImportError:
    from generator_core import fetch_image_bytes, get_browser_path
    from reels_audio import build_soundtrack
    from reels_templates import build_scene_html

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("reels-generator")

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LOGO_PATH = SCRIPT_DIR / "assets" / "logo.png"
OUTPUT_DIR = SCRIPT_DIR / "output"

API_BASE_URL = (os.getenv("API_BASE_URL") or "https://api.khobornama.info.bd/api/").rstrip("/") + "/"
NEWS_ENDPOINT = (os.getenv("NEWS_ENDPOINT") or "news/").lstrip("/")

WIDTH = 1080
HEIGHT = 1920
FPS = int(os.getenv("REELS_FPS") or "30")
# One browser per two cores: each Chrome already spreads its painting over several threads
WORKERS = int(os.getenv("REELS_WORKERS") or max(2, min(4, (os.cpu_count() or 2) // 2)))

LEAD = 0.30  # seconds a transition starts before the beat it lands on
TRANSITIONS = ["push", "wipe", "zoom", "lift", "pull"]
OUTRO_TAP = 1.35  # when the follow button is pressed, seconds into the outro

BD_TZ = timezone(timedelta(hours=6))
BN_MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট",
             "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
GENERIC_CATEGORY = "breaking-news"  # attached to every article, so it says nothing about the story


def _bn(value):
    return str(value).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))


def _bn_time(now):
    h = now.hour
    part = ("রাত" if h < 4 else "ভোর" if h < 6 else "সকাল" if h < 12 else "দুপুর" if h < 15
            else "বিকাল" if h < 18 else "সন্ধ্যা" if h < 20 else "রাত")
    return _bn(f"{part} {h % 12 or 12}:{now.minute:02d}")


class ReelsGenerator:
    def __init__(self, logo_path=None, music_path=None):
        self.logo_path = Path(logo_path or DEFAULT_LOGO_PATH)
        # Optional licensed track; without one the built-in beat-synced score is used
        music_path = music_path or os.getenv("REELS_MUSIC_PATH")
        self.music_path = Path(music_path) if music_path else None
        if self.music_path and not self.music_path.exists():
            raise RuntimeError(f"Music file not found: {self.music_path}")
        self.browser_path = get_browser_path()
        if not self.browser_path:
            raise RuntimeError("Headless browser (Chrome or Edge) not found for rendering.")
        if not shutil.which("ffmpeg"):
            raise RuntimeError("ffmpeg not found in PATH. Please install ffmpeg.")

    # ---------- content ----------
    def _fallback_photo(self):
        """Branded stand-in for stories whose photo cannot be fetched."""
        small = Image.new("RGB", (62, 52), (20, 22, 34))
        draw = ImageDraw.Draw(small)
        draw.ellipse((-14, -20, 38, 28), fill=(170, 18, 36))
        draw.ellipse((34, 24, 78, 70), fill=(40, 48, 96))
        im = small.filter(ImageFilter.GaussianBlur(9)).resize((1240, 1040), Image.Resampling.BICUBIC)
        with Image.open(self.logo_path) as src:
            logo = src.convert("RGBA").resize((300, 300), Image.Resampling.LANCZOS)
        mask = Image.new("L", (1200, 1200), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 1199, 1199), 330, fill=255)
        im.paste(logo, (470, 260), mask.resize((300, 300), Image.Resampling.LANCZOS))
        return im

    def _prepare_photo(self, image_url, stem: Path):
        photo = None
        data, _ = fetch_image_bytes(image_url) if image_url else (None, "")
        if data:
            try:
                with Image.open(io.BytesIO(data)) as src:
                    rgba = ImageOps.exif_transpose(src).convert("RGBA")
                photo = Image.new("RGB", rgba.size, (16, 18, 27))
                photo.paste(rgba, mask=rgba.getchannel("A"))
                photo = ImageOps.fit(photo, (1240, 1040), Image.Resampling.LANCZOS, centering=(0.5, 0.28))
            except Exception as exc:
                log.warning("Could not process photo %s (%s); using branded fallback.", image_url, exc)
                photo = None
        photo = photo or self._fallback_photo()
        photo.save(stem.with_suffix(".jpg"), "JPEG", quality=92)
        amb = ImageOps.fit(photo, (136, 220), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(13))
        amb = ImageEnhance.Brightness(ImageEnhance.Color(amb).enhance(1.7)).enhance(0.72)
        amb.save(stem.with_name(stem.name + "_amb.png"))

    @staticmethod
    def _data_uri(url):
        data, mime = fetch_image_bytes(url) if url else (None, "")
        return f"data:{mime};base64,{base64.b64encode(data).decode()}" if data else ""

    @staticmethod
    def _source(article):
        src = article.get("source") or {}
        if isinstance(src, dict):
            return src.get("name") or "খবরনামা", src.get("logo") or ""
        return str(src), ""

    @staticmethod
    def _category(article):
        cats = article.get("category") or []
        cats = cats if isinstance(cats, list) else [cats]
        for cat in cats:
            if isinstance(cat, dict) and cat.get("name") and cat.get("slug") != GENERIC_CATEGORY:
                return cat["name"]
        return "সর্বশেষ"

    def _build_scene(self, articles, tmp: Path, intro, slide, outro):
        def image_url(a):
            url = a.get("image") or a.get("featured_image") or a.get("thumbnail") or ""
            return url.get("url", "") if isinstance(url, dict) else url

        logo_urls = sorted({self._source(a)[1] for a in articles} - {""})
        with ThreadPoolExecutor(8) as pool:
            photos = [pool.submit(self._prepare_photo, image_url(a), tmp / f"p{i:02d}") for i, a in enumerate(articles)]
            logos = dict(zip(logo_urls, pool.map(self._data_uri, logo_urls)))
            for job in photos:
                job.result()

        slides = []
        for i, a in enumerate(articles):
            name, logo_url = self._source(a)
            slides.append({
                "title": re.sub(r"\s+", " ", str(a.get("title") or "")).strip() or "খবরনামা",
                "category": self._category(a),
                "source": name,
                "logo": logos.get(logo_url, ""),
                "photo": f"p{i:02d}.jpg",
                "amb": f"p{i:02d}_amb.png",
            })
        now = datetime.now(BD_TZ)
        kinds = [TRANSITIONS[i % len(TRANSITIONS)] for i in range(len(slides))]
        kinds[0] = "zoom"  # the intro flies through the photo wall into story one
        html = build_scene_html({
            "slides": slides, "kinds": kinds, "logo": self._data_uri(self.logo_path),
            "intro": intro, "slide": slide, "outro": outro, "lead": LEAD, "tap": OUTRO_TAP,
            "dateLabel": f"{_bn(now.day)} {BN_MONTHS[now.month - 1]} {_bn(now.year)}  •  {_bn_time(now)}",
            "timeLabel": f"{_bn(now.day)} {BN_MONTHS[now.month - 1]}",
        })
        scene = tmp / "scene.html"
        scene.write_text(html, encoding="utf-8")
        return scene, kinds

    # ---------- rendering ----------
    async def _open_scene(self, pw, scene):
        browser = await pw.chromium.launch(
            executable_path=self.browser_path,
            # Software rendering everywhere, so a laptop and a CI runner produce the same picture
            args=["--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-color-profile=srgb",
                  "--allow-file-access-from-files", "--disable-dev-shm-usage"],
        )
        page = await browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.on("pageerror", lambda e: log.error("[Reels] Scene error: %s", e))
        await page.goto(scene.as_uri())
        info = await page.evaluate("window.ready")
        if not info["fontOk"]:
            raise RuntimeError("Bengali font failed to load in the scene.")
        return browser, page, await page.context.new_cdp_session(page)

    @staticmethod
    async def _frame(page, cdp, t):
        await page.evaluate("t => window.seek(t)", t)
        shot = await cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 95, "optimizeForSpeed": True})
        return base64.b64decode(shot["data"])

    async def _render_segment(self, pw, scene, first, last, out: Path):
        browser, page, cdp = await self._open_scene(pw, scene)
        enc = None
        try:
            enc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
                "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-threads", "2", "-g", str(FPS * 2),
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-video_track_timescale", "90000", str(out),
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            for f in range(first, last):
                enc.stdin.write(await self._frame(page, cdp, f / FPS))
                await enc.stdin.drain()
            _, err = await enc.communicate()
            if enc.returncode:
                raise RuntimeError(f"FFmpeg failed: {err.decode()}")
        finally:
            if enc and enc.returncode is None:
                enc.kill()
            await browser.close()

    async def _render_video(self, scene, frames, tmp: Path):
        from playwright.async_api import async_playwright

        # Short chunks keep every browser busy to the end and make a retry cheap
        size = max(FPS, min(FPS * 4, -(-frames // WORKERS)))
        chunks = [(a, min(a + size, frames), tmp / f"seg_{a:05d}.mp4") for a in range(0, frames, size)]
        queue = list(reversed(chunks))
        done = 0

        async with async_playwright() as pw:
            async def worker():
                nonlocal done
                while queue:
                    first, last, out = queue.pop()
                    for attempt in (1, 2):
                        try:
                            await self._render_segment(pw, scene, first, last, out)
                            break
                        except Exception as exc:
                            if attempt == 2:
                                raise
                            log.warning("[Reels] Frames %d-%d failed (%s); retrying.", first, last, exc)
                    done += last - first
                    log.info("[Reels] Rendered %d/%d frames", done, frames)

            await asyncio.gather(*(worker() for _ in range(WORKERS)))
        return [c[2] for c in chunks]

    async def _render_stills(self, scene, times, out_dir: Path):
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser, page, cdp = await self._open_scene(pw, scene)
            for t in times:
                (out_dir / f"still_{t:06.2f}.jpg").write_bytes(await self._frame(page, cdp, t))
            await browser.close()

    @staticmethod
    def _run_ffmpeg(args):
        res = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg failed: {res.stderr}")

    def generate_reels(self, articles, output_path=None, slide_duration: float = 2.3, intro_duration: float = None,
                       outro_duration: float = 3.2, stills=None):
        """Render the reel. With `stills` (a list of seconds) only those frames are written, for design checks."""
        if not articles:
            raise ValueError("No articles provided for Reels generation.")
        if slide_duration < 1.2:
            raise ValueError("slide_duration must be at least 1.2s for the transitions to fit.")
        intro_duration = intro_duration or max(2.0, slide_duration)

        if output_path is None:
            output_path = OUTPUT_DIR / f"reels_top_{len(articles)}_{datetime.now(BD_TZ):%Y%m%d_%H%M%S}.mp4"
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        total = intro_duration + slide_duration * len(articles) + outro_duration
        frames = round(total * FPS)
        started = time.monotonic()

        with tempfile.TemporaryDirectory(prefix="khobornama_reels_") as tmp_name:
            tmp = Path(tmp_name).resolve()
            log.info("[Reels] Preparing %d stories...", len(articles))
            scene, kinds = self._build_scene(articles, tmp, intro_duration, slide_duration, outro_duration)
            if stills:
                asyncio.run(self._render_stills(scene, stills, output_path.parent))
                return output_path.parent

            log.info("[Reels] Rendering %d frames at %dfps with %d browsers...", frames, FPS, WORKERS)
            segments = asyncio.run(self._render_video(scene, frames, tmp))

            log.info("[Reels] Building soundtrack (%.2fs)...", total)
            audio = build_soundtrack(tmp / "audio.wav", kinds, intro_duration, slide_duration, outro_duration,
                                     OUTRO_TAP, LEAD, self.music_path)
            playlist = tmp / "segments.txt"
            playlist.write_text("".join(f"file '{s.name}'\n" for s in segments), encoding="utf-8")
            self._run_ffmpeg([
                "-f", "concat", "-safe", "0", "-i", str(playlist), "-i", str(audio),
                "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                "-af", "loudnorm=I=-14:TP=-1.5:LRA=9", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", "-t", f"{frames / FPS:.3f}", str(output_path),
            ])

        log.info("[Reels] Generated Top %d Reels video: %s (%.2fs, took %.0fs)",
                 len(articles), output_path, total, time.monotonic() - started)
        return output_path


def fetch_articles_from_api(limit=20, excluded_sources=None):
    url = urljoin(API_BASE_URL, NEWS_ENDPOINT)
    excluded = {s.strip().lower() for s in (excluded_sources or ["কালবেলা", "kalbela"]) if s.strip()}
    collected = []
    next_url = url
    seen = set()

    while next_url and len(collected) < limit:
        if next_url in seen:
            break
        seen.add(next_url)
        r = requests.get(next_url, params={"page_size": max(limit * 2, 40)} if next_url == url else None, timeout=20)
        r.raise_for_status()
        data = r.json()
        items = data.get("results") or (data if isinstance(data, list) else [])
        for item in items:
            src = item.get("source") or {}
            src_name = (src.get("name", "") if isinstance(src, dict) else str(src)).strip().lower()
            if src_name and any(ex in src_name for ex in excluded):
                continue
            collected.append(item)
            if len(collected) >= limit:
                break
        next_raw = data.get("next") if isinstance(data, dict) else None
        next_url = urljoin(API_BASE_URL, next_raw) if next_raw else None

    return collected[:limit]


def main():
    parser = argparse.ArgumentParser(description="Khobornama Top 20 Reels Video Generator")
    parser.add_argument("--count", type=int, default=20, help="Number of top news items to include")
    parser.add_argument("--output", default=None, help="Output MP4 path")
    parser.add_argument("--slide-duration", type=float, default=2.3, help="Seconds per news slide")
    parser.add_argument("--stills", default="", help="Comma-separated seconds: write only these frames as JPEGs")
    args = parser.parse_args()

    articles = fetch_articles_from_api(limit=args.count)
    if not articles:
        log.error("No articles fetched from API.")
        sys.exit(1)

    generator = ReelsGenerator()
    out = generator.generate_reels(articles, output_path=args.output, slide_duration=args.slide_duration,
                                   stills=[float(x) for x in args.stills.split(",") if x])
    print(f"Reels generated: {out}")


if __name__ == "__main__":
    main()
