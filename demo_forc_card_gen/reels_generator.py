#!/usr/bin/env python3
"""
Khobornama Automated Top 20 Reels Video Generator (9:16 / 1080x1920)
Generates fast-paced broadcast motion-graphics Reels with background music & transition SFX.
"""

import argparse
import io
import logging
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageEnhance, ImageFilter

try:
    from .generator_core import fetch_image_bytes, get_browser_path, image_to_base64, render_html_to_image
    from .reels_templates import template_reels_intro, template_reels_outro, template_reels_overlay
except (ImportError, ValueError):
    from generator_core import fetch_image_bytes, get_browser_path, image_to_base64, render_html_to_image
    from reels_templates import template_reels_intro, template_reels_outro, template_reels_overlay

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("reels-generator")

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LOGO_PATH = SCRIPT_DIR / "assets" / "logo.png"
DEFAULT_MUSIC_PATH = SCRIPT_DIR / "music.wav"
OUTPUT_DIR = SCRIPT_DIR / "output"

API_BASE_URL = (os.getenv("API_BASE_URL") or "https://api.khobornama.info.bd/api/").rstrip("/") + "/"
NEWS_ENDPOINT = (os.getenv("NEWS_ENDPOINT") or "news/").lstrip("/")

WIDTH = 1080
HEIGHT = 1920
FPS = 30
TRANSITIONS = ["slideleft", "wipeleft", "smoothleft", "slidedown"]


def _generate_whoosh_wav(path: Path, duration: float = 0.28, sample_rate: int = 24000):
    """Synthesize a clean broadcast whoosh/swoosh transition SFX."""
    n_samples = int(duration * sample_rate)
    rng = random.Random(42)
    prev = 0.0
    frames = bytearray()
    for i in range(n_samples):
        t = i / n_samples
        # Bell-shaped envelope peaking around 45%
        env = math.sin(math.pi * t) ** 1.6
        # Low-pass filtered noise + subtle pitch sweep
        white = rng.uniform(-1.0, 1.0)
        cutoff = 0.12 + 0.35 * math.sin(math.pi * t)
        prev = prev + cutoff * (white - prev)
        sweep = 0.25 * math.sin(2.0 * math.pi * (160 + 280 * t) * (i / sample_rate))
        val = max(-0.95, min(0.95, (prev * 1.4 + sweep) * env * 0.55))
        frames.extend(struct.pack("<h", int(val * 32767)))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


def _generate_chime_wav(path: Path, duration: float = 0.75, sample_rate: int = 24000):
    """Synthesize a crisp broadcast intro/outro chime."""
    n_samples = int(duration * sample_rate)
    freqs = [523.25, 659.25, 783.99, 1046.50]  # C5 major chord
    frames = bytearray()
    for i in range(n_samples):
        t = i / sample_rate
        env = min(1.0, t / 0.02) * math.exp(-3.8 * t)
        sample = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
        val = max(-0.95, min(0.95, sample * env * 0.65))
        frames.extend(struct.pack("<h", int(val * 32767)))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


class ReelsGenerator:
    def __init__(self, logo_path=None, music_path=None):
        self.logo_path = Path(logo_path or DEFAULT_LOGO_PATH)
        if not self.logo_path.exists():
            self._download_default_logo()
        self.logo_b64 = image_to_base64(self.logo_path)
        self.music_path = Path(music_path or DEFAULT_MUSIC_PATH)
        self.browser_path = get_browser_path()
        if not self.browser_path:
            raise RuntimeError("Headless browser (Chrome or Edge) not found for rendering.")
        if not shutil.which("ffmpeg"):
            raise RuntimeError("ffmpeg not found in PATH. Please install ffmpeg.")

    def _download_default_logo(self):
        try:
            self.logo_path.parent.mkdir(parents=True, exist_ok=True)
            r = requests.get("https://khobornama.info.bd/khobornamaNewLogo-256.png", timeout=10)
            if r.status_code == 200:
                self.logo_path.write_bytes(r.content)
        except Exception as exc:
            log.warning("Could not download default logo: %s", exc)

    @staticmethod
    def _format_date(date_val):
        if not date_val:
            return datetime.now(timezone(timedelta(hours=6))).strftime("%Y-%m-%d")
        if isinstance(date_val, str):
            return date_val.split("T")[0]
        if isinstance(date_val, datetime):
            return date_val.strftime("%Y-%m-%d")
        return str(date_val)

    def _prepare_photo_bg(self, image_url: str, dest_path: Path):
        """
        Prepare a 1080x1920 background photo with blurred dark backdrop + sharp centered news image.
        Falls back to a branded Khobornama backdrop if the news image cannot be fetched.
        """
        canvas_w, canvas_h = WIDTH, HEIGHT
        img_bytes, _ = fetch_image_bytes(image_url) if image_url else (None, "")

        if img_bytes:
            try:
                with Image.open(io.BytesIO(img_bytes)) as src:
                    src = src.convert("RGB")

                    # 1. Blurred full-bleed backdrop
                    bg_scale = max(canvas_w / src.width, canvas_h / src.height)
                    bg = src.resize(
                        (int(src.width * bg_scale), int(src.height * bg_scale)),
                        Image.Resampling.LANCZOS,
                    )
                    left = (bg.width - canvas_w) // 2
                    top = (bg.height - canvas_h) // 2
                    bg = bg.crop((left, top, left + canvas_w, top + canvas_h))
                    bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
                    bg = ImageEnhance.Brightness(bg).enhance(0.45)

                    # 2. Sharp foreground photo in upper-middle window (y ~ 220..1240)
                    target_w = canvas_w
                    target_h = int(src.height * (target_w / src.width))
                    if target_h < 820:
                        fg_scale = 820 / src.height
                        fg = src.resize(
                            (int(src.width * fg_scale), 820),
                            Image.Resampling.LANCZOS,
                        )
                        crop_x = max(0, (fg.width - canvas_w) // 2)
                        fg = fg.crop((crop_x, 0, crop_x + canvas_w, 820))
                    elif target_h > 1120:
                        fg = src.resize((target_w, target_h), Image.Resampling.LANCZOS)
                        crop_y = max(0, (fg.height - 1120) // 2)
                        fg = fg.crop((0, crop_y, canvas_w, crop_y + 1120))
                    else:
                        fg = src.resize((target_w, target_h), Image.Resampling.LANCZOS)

                    paste_y = max(190, 210 + (980 - fg.height) // 2)
                    bg.paste(fg, (0, paste_y))
                    bg.save(dest_path, "JPEG", quality=92)
                    return dest_path
            except Exception as exc:
                log.warning("Could not process photo %s (%s); using logo fallback.", image_url, exc)

        # Fallback: dark branded backdrop with Khobornama logo centered in photo window
        fallback = Image.new("RGB", (canvas_w, canvas_h), (12, 18, 34))
        if self.logo_path.exists():
            try:
                with Image.open(self.logo_path) as logo_im:
                    logo_rgba = logo_im.convert("RGBA")
                    logo_rgba.thumbnail((360, 360), Image.Resampling.LANCZOS)
                    lx = (canvas_w - logo_rgba.width) // 2
                    ly = 540
                    fallback.paste(logo_rgba, (lx, ly), logo_rgba)
            except Exception:
                pass
        fallback.save(dest_path, "JPEG", quality=90)
        return dest_path

    def _run_ffmpeg(self, args):
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg failed: {res.stderr}")

    def _render_static_clip(self, image_path: Path, out_mp4: Path, duration: float, zoom_in: bool = True):
        frames = max(2, int(round(duration * FPS)))
        if zoom_in:
            z_expr = f"min(zoom+{0.08 / frames:.5f},1.08)"
        else:
            z_expr = f"if(eq(on,1),1.08,max(zoom-{0.08 / frames:.5f},1.0))"
        vf = (
            f"scale=1200:-1,"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"format=yuv420p"
        )
        self._run_ffmpeg([
            "-loop", "1",
            "-i", str(image_path),
            "-vf", vf,
            "-t", f"{duration:.3f}",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "22",
            "-r", str(FPS),
            str(out_mp4),
        ])

    def _render_slide_clip(self, bg_path: Path, overlay_path: Path, out_mp4: Path, duration: float, zoom_in: bool = True):
        frames = max(2, int(round(duration * FPS)))
        if zoom_in:
            z_expr = f"min(zoom+{0.10 / frames:.5f},1.10)"
        else:
            z_expr = f"if(eq(on,1),1.10,max(zoom-{0.10 / frames:.5f},1.0))"
        filter_complex = (
            f"[0:v]scale=1200:-1,"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}[bg];"
            f"[1:v]scale={WIDTH}:{HEIGHT}[ov];"
            f"[bg][ov]overlay=0:0:shortest=1,format=yuv420p[out]"
        )
        self._run_ffmpeg([
            "-loop", "1", "-i", str(bg_path),
            "-loop", "1", "-i", str(overlay_path),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "22",
            "-r", str(FPS),
            str(out_mp4),
        ])

    def generate_reels(
        self,
        articles,
        output_path=None,
        intro_duration: float = 1.6,
        slide_duration: float = 2.3,
        outro_duration: float = 1.8,
        transition_duration: float = 0.25,
    ):
        if not articles:
            raise ValueError("No articles provided for Reels generation.")

        if output_path is None:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone(timedelta(hours=6))).strftime("%Y%m%d_%H%M%S")
            output_path = OUTPUT_DIR / f"reels_top_{len(articles)}_{stamp}.mp4"
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        now_bd = datetime.now(timezone(timedelta(hours=6)))
        date_label = now_bd.strftime("%d %b %Y")
        time_label = now_bd.strftime("%I:%M %p")

        with tempfile.TemporaryDirectory(prefix="khobornama_reels_") as tmp:
            tmp_dir = Path(tmp)
            clips = []
            clip_durations = []

            # 1. Intro
            log.info("[Reels] Rendering Intro...")
            intro_png = tmp_dir / "intro.png"
            intro_mp4 = tmp_dir / "clip_000_intro.mp4"
            intro_html = template_reels_intro(
                logo_b64=self.logo_b64,
                total_count=len(articles),
                date_label=date_label,
                time_label=time_label,
            )
            render_html_to_image(intro_html, intro_png, width=WIDTH, height=HEIGHT)
            self._render_static_clip(intro_png, intro_mp4, intro_duration, zoom_in=True)
            clips.append(intro_mp4)
            clip_durations.append(intro_duration)

            # 2. News Slides
            total = len(articles)
            for idx, article in enumerate(articles, start=1):
                log.info("[Reels][%d/%d] Rendering slide for article=%s...", idx, total, article.get("id", idx))
                bg_jpg = tmp_dir / f"bg_{idx:03d}.jpg"
                ov_png = tmp_dir / f"ov_{idx:03d}.png"
                slide_mp4 = tmp_dir / f"clip_{idx:03d}.mp4"

                image_url = article.get("image") or article.get("featured_image") or article.get("thumbnail") or ""
                if isinstance(image_url, dict):
                    image_url = image_url.get("url", "")
                self._prepare_photo_bg(image_url, bg_jpg)

                source_data = article.get("source") or {}
                if isinstance(source_data, dict):
                    source_name = source_data.get("name", "খবরনামা")
                    source_logo_url = source_data.get("logo", "")
                else:
                    source_name = str(source_data or "খবরনামা")
                    source_logo_url = ""
                source_logo_b64 = image_to_base64(source_logo_url) if source_logo_url else ""

                raw_date = article.get("published_at") or article.get("created_at") or article.get("date")
                date_str = self._format_date(raw_date)

                ov_html = template_reels_overlay(
                    title=article.get("title", "খবরনামা"),
                    date_str=date_str,
                    logo_b64=self.logo_b64,
                    source_name=source_name,
                    source_logo_b64=source_logo_b64,
                    index=idx,
                    total=total,
                )
                render_html_to_image(ov_html, ov_png, width=WIDTH, height=HEIGHT, transparent=True)
                self._render_slide_clip(bg_jpg, ov_png, slide_mp4, slide_duration, zoom_in=(idx % 2 == 1))
                clips.append(slide_mp4)
                clip_durations.append(slide_duration)

            # 3. Outro
            log.info("[Reels] Rendering Outro...")
            outro_png = tmp_dir / "outro.png"
            outro_mp4 = tmp_dir / "clip_999_outro.mp4"
            outro_html = template_reels_outro(logo_b64=self.logo_b64)
            render_html_to_image(outro_html, outro_png, width=WIDTH, height=HEIGHT)
            self._render_static_clip(outro_png, outro_mp4, outro_duration, zoom_in=False)
            clips.append(outro_mp4)
            clip_durations.append(outro_duration)

            # 4. Concatenate clips with xfade transitions
            log.info("[Reels] Combining %d clips with xfade transitions...", len(clips))
            video_only = tmp_dir / "video_only.mp4"
            ffmpeg_inputs = []
            for c in clips:
                ffmpeg_inputs.extend(["-i", str(c)])

            filter_parts = []
            prev_label = "[0:v]"
            offset = 0.0
            transition_offsets = []
            for i in range(len(clips) - 1):
                offset += clip_durations[i] - transition_duration
                transition_offsets.append(offset)
                trans = TRANSITIONS[i % len(TRANSITIONS)]
                out_label = "[vout]" if i == len(clips) - 2 else f"[vx{i}]"
                filter_parts.append(
                    f"{prev_label}[{i + 1}:v]xfade=transition={trans}:duration={transition_duration:.3f}:offset={offset:.3f}{out_label}"
                )
                prev_label = out_label

            total_duration = sum(clip_durations) - (len(clips) - 1) * transition_duration

            self._run_ffmpeg([
                *ffmpeg_inputs,
                "-filter_complex", ";".join(filter_parts),
                "-map", "[vout]",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "21",
                "-pix_fmt", "yuv420p",
                "-r", str(FPS),
                str(video_only),
            ])

            # 5. Build Audio Track (Background Music + Intro/Outro Chimes + Transition Whooshes)
            log.info("[Reels] Mixing background beat and transition SFX (duration=%.2fs)...", total_duration)
            whoosh_wav = tmp_dir / "whoosh.wav"
            chime_wav = tmp_dir / "chime.wav"
            _generate_whoosh_wav(whoosh_wav)
            _generate_chime_wav(chime_wav)

            audio_inputs = []
            audio_filters = []
            mix_labels = []
            input_idx = 0

            if self.music_path.exists():
                audio_inputs.extend(["-stream_loop", "-1", "-i", str(self.music_path)])
                fade_start = max(0.0, total_duration - 1.2)
                audio_filters.append(
                    f"[{input_idx}:a]atrim=0:{total_duration:.3f},asetpts=PTS-STARTPTS,"
                    f"volume=0.28,afade=t=in:st=0:d=0.4,afade=t=out:st={fade_start:.3f}:d=1.2[music]"
                )
                mix_labels.append("[music]")
                input_idx += 1

            # Intro & Outro chimes
            audio_inputs.extend(["-i", str(chime_wav)])
            chime_in_idx = input_idx
            input_idx += 1

            # Single whoosh input reused via asplit
            audio_inputs.extend(["-i", str(whoosh_wav)])
            whoosh_in_idx = input_idx
            input_idx += 1

            # Chime at 0ms and at Outro start
            outro_ms = max(0, int(round(transition_offsets[-1] * 1000)))
            audio_filters.append(f"[{chime_in_idx}:a]asplit=2[ch0][ch1]")
            audio_filters.append(f"[ch0]adelay=0|0[ch_intro]")
            audio_filters.append(f"[ch1]adelay={outro_ms}|{outro_ms}[ch_outro]")
            mix_labels.extend(["[ch_intro]", "[ch_outro]"])

            # Whoosh at each slide transition
            n_whoosh = len(transition_offsets)
            if n_whoosh > 0:
                split_labels = "".join(f"[w{i}]" for i in range(n_whoosh))
                audio_filters.append(f"[{whoosh_in_idx}:a]asplit={n_whoosh}{split_labels}")
                for i, t_sec in enumerate(transition_offsets):
                    delay_ms = max(0, int(round(t_sec * 1000)))
                    audio_filters.append(f"[w{i}]adelay={delay_ms}|{delay_ms}[wd{i}]")
                    mix_labels.append(f"[wd{i}]")

            mixed_wav = tmp_dir / "mixed.wav"
            amix_str = "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]"
            audio_filters.append(amix_str)

            self._run_ffmpeg([
                *audio_inputs,
                "-filter_complex", ";".join(audio_filters),
                "-map", "[aout]",
                "-t", f"{total_duration:.3f}",
                "-ar", "44100",
                "-ac", "2",
                str(mixed_wav),
            ])

            # 6. Mux final MP4
            self._run_ffmpeg([
                "-i", str(video_only),
                "-i", str(mixed_wav),
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                "-shortest",
                str(output_path),
            ])

        log.info("[Reels] Generated Top %d Reels video: %s (%.2fs)", len(articles), output_path, total_duration)
        return output_path


def fetch_articles_from_api(limit=20, excluded_sources=None):
    url = f"{API_BASE_URL}{NEWS_ENDPOINT}"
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
        next_url = data.get("next") if isinstance(data, dict) else None

    return collected[:limit]


def main():
    parser = argparse.ArgumentParser(description="Khobornama Top 20 Reels Video Generator")
    parser.add_argument("--count", type=int, default=20, help="Number of top news items to include")
    parser.add_argument("--output", default=None, help="Output MP4 path")
    parser.add_argument("--slide-duration", type=float, default=2.3, help="Seconds per news slide")
    args = parser.parse_args()

    articles = fetch_articles_from_api(limit=args.count)
    if not articles:
        log.error("No articles fetched from API.")
        sys.exit(1)

    generator = ReelsGenerator()
    out = generator.generate_reels(articles, output_path=args.output, slide_duration=args.slide_duration)
    print(f"Reels generated: {out}")


if __name__ == "__main__":
    main()
