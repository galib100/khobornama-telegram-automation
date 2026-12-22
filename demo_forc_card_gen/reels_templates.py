"""HTML Templates for 9:16 (1080x1920) Khobornama Top 20 Reels Motion Graphics"""
from html import escape

REELS_HEAD = """
<meta charset="utf-8">
<style>
@import url('https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@400;500;600;700&display=swap');
* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}
html, body {
    width: 1080px;
    height: 1920px;
    margin: 0;
    padding: 0;
    overflow: hidden;
    background: transparent;
    font-family: 'Hind Siliguri', 'Noto Sans Bengali', 'Nirmala UI', 'Kalpurush', sans-serif;
    -webkit-font-smoothing: antialiased;
}
</style>
"""


def template_reels_intro(logo_b64, total_count=20, date_label="", time_label=""):
    date_html = f'<div class="meta-pill">{escape(date_label)} {("• " + escape(time_label)) if time_label else ""}</div>' if date_label else ""
    return f"""<!DOCTYPE html>
<html>
<head>
{REELS_HEAD}
<style>
.intro-wrap {{
    width: 1080px;
    height: 1920px;
    background: radial-gradient(circle at 50% 38%, #7f1d1d 0%, #1e1b4b 48%, #090d16 100%);
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 80px 64px;
    overflow: hidden;
}}
.grid-bg {{
    position: absolute;
    inset: 0;
    background-image:
        linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px),
        linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px);
    background-size: 64px 64px;
}}
.glow-ring {{
    position: absolute;
    width: 780px;
    height: 780px;
    border-radius: 50%;
    border: 2px solid rgba(251, 191, 36, 0.18);
    box-shadow: 0 0 120px rgba(225, 27, 45, 0.32);
}}
.glow-ring.inner {{
    width: 580px;
    height: 580px;
    border-color: rgba(255, 255, 255, 0.12);
}}
.logo-box {{
    position: relative;
    z-index: 2;
    width: 210px;
    height: 210px;
    border-radius: 46px;
    background: rgba(255, 255, 255, 0.96);
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55), 0 0 0 8px rgba(225, 27, 45, 0.35);
    margin-bottom: 48px;
}}
.logo-box img {{
    width: 158px;
    height: 158px;
    object-fit: contain;
    border-radius: 28px;
}}
.brand-name {{
    position: relative;
    z-index: 2;
    color: #ffffff;
    font-size: 72px;
    font-weight: 700;
    letter-spacing: 1px;
    margin-bottom: 24px;
}}
.bulletin-badge {{
    position: relative;
    z-index: 2;
    background: linear-gradient(135deg, #e11b2d, #b91c1c);
    color: #ffffff;
    font-size: 46px;
    font-weight: 700;
    padding: 18px 54px;
    border-radius: 999px;
    border: 2px solid rgba(251, 191, 36, 0.7);
    box-shadow: 0 14px 36px rgba(225, 27, 45, 0.45);
    margin-bottom: 30px;
}}
.sub-title {{
    position: relative;
    z-index: 2;
    color: #fde68a;
    font-size: 34px;
    font-weight: 600;
    letter-spacing: 3px;
    text-transform: uppercase;
    margin-bottom: 36px;
}}
.meta-pill {{
    position: relative;
    z-index: 2;
    background: rgba(15, 23, 42, 0.78);
    border: 1.5px solid rgba(148, 163, 184, 0.35);
    color: #e2e8f0;
    font-size: 30px;
    font-weight: 600;
    padding: 14px 36px;
    border-radius: 18px;
}}
.bottom-domain {{
    position: absolute;
    bottom: 90px;
    z-index: 2;
    color: #94a3b8;
    font-size: 28px;
    font-weight: 600;
    letter-spacing: 1px;
}}
</style>
</head>
<body>
<div class="intro-wrap">
    <div class="grid-bg"></div>
    <div class="glow-ring"></div>
    <div class="glow-ring inner"></div>
    <div class="logo-box">
        <img src="{logo_b64}" alt="Khobornama" />
    </div>
    <div class="brand-name">খবরনামা</div>
    <div class="bulletin-badge">শীর্ষ {total_count} সংবাদ</div>
    <div class="sub-title">TOP {total_count} NEWS BULLETIN</div>
    {date_html}
    <div class="bottom-domain">khobornama.info.bd</div>
</div>
</body>
</html>"""


def template_reels_overlay(title, date_str, logo_b64, source_name, source_logo_b64, index, total):
    """
    Transparent 1080x1920 broadcast overlay.
    The middle area stays transparent so the FFmpeg Ken Burns photo motion shows through.
    """
    safe_title = escape(str(title or "খবরনামা"))
    safe_source = escape(str(source_name or "খবরনামা"))
    safe_date = escape(str(date_str or ""))
    progress_pct = min(100, max(5, round((index / max(total, 1)) * 100, 1)))

    if source_logo_b64:
        source_badge = f'<div class="source-pill"><img src="{source_logo_b64}" alt="{safe_source}" /></div>'
    else:
        source_badge = f'<div class="source-pill"><span>{safe_source}</span></div>'

    return f"""<!DOCTYPE html>
<html>
<head>
{REELS_HEAD}
<style>
.overlay-wrap {{
    width: 1080px;
    height: 1920px;
    position: relative;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: transparent;
}}
.top-zone {{
    padding: 78px 48px 110px;
    background: linear-gradient(
        to bottom,
        rgba(7, 11, 20, 0.96) 0%,
        rgba(7, 11, 20, 0.82) 58%,
        rgba(7, 11, 20, 0.0) 100%
    );
    display: flex;
    align-items: center;
    justify-content: space-between;
}}
.brand-cluster {{
    display: flex;
    align-items: center;
    gap: 18px;
    background: rgba(15, 23, 42, 0.85);
    border: 1.5px solid rgba(255, 255, 255, 0.16);
    padding: 12px 24px 12px 14px;
    border-radius: 22px;
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
}}
.brand-cluster img {{
    width: 54px;
    height: 54px;
    border-radius: 12px;
    background: #ffffff;
    padding: 3px;
    object-fit: contain;
}}
.brand-texts {{
    display: flex;
    flex-direction: column;
    line-height: 1.1;
}}
.brand-texts .bn {{
    color: #ffffff;
    font-size: 32px;
    font-weight: 700;
}}
.brand-texts .tag {{
    color: #fbbf24;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: 1px;
}}
.counter-pill {{
    display: flex;
    align-items: center;
    gap: 14px;
    background: linear-gradient(135deg, #e11b2d, #991b1b);
    border: 2px solid rgba(251, 191, 36, 0.75);
    padding: 14px 28px;
    border-radius: 999px;
    box-shadow: 0 12px 28px rgba(225, 27, 45, 0.45);
}}
.live-dot {{
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: #fbbf24;
    box-shadow: 0 0 12px #fbbf24;
}}
.counter-text {{
    color: #ffffff;
    font-size: 34px;
    font-weight: 700;
    letter-spacing: 1px;
}}
.bottom-zone {{
    padding: 180px 44px 110px;
    background: linear-gradient(
        to top,
        rgba(7, 11, 20, 0.98) 0%,
        rgba(7, 11, 20, 0.94) 55%,
        rgba(7, 11, 20, 0.68) 78%,
        rgba(7, 11, 20, 0.0) 100%
    );
    display: flex;
    flex-direction: column;
    gap: 26px;
}}
.news-card {{
    background: rgba(15, 23, 42, 0.88);
    border: 1.5px solid rgba(255, 255, 255, 0.14);
    border-top: 6px solid #e11b2d;
    border-radius: 30px;
    padding: 36px 38px 34px;
    box-shadow: 0 24px 50px rgba(0, 0, 0, 0.6);
}}
.meta-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 22px;
    gap: 16px;
}}
.source-pill {{
    background: #ffffff;
    border-radius: 14px;
    padding: 8px 22px;
    height: 54px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 6px 14px rgba(0, 0, 0, 0.25);
}}
.source-pill img {{
    max-height: 36px;
    max-width: 190px;
    object-fit: contain;
}}
.source-pill span {{
    color: #0f172a;
    font-size: 24px;
    font-weight: 700;
}}
.date-chip {{
    color: #fbbf24;
    font-size: 25px;
    font-weight: 600;
    background: rgba(251, 191, 36, 0.12);
    border: 1px solid rgba(251, 191, 36, 0.35);
    padding: 8px 20px;
    border-radius: 12px;
}}
.headline {{
    color: #ffffff;
    font-size: 48px;
    font-weight: 700;
    line-height: 1.38;
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
    text-shadow: 0 2px 10px rgba(0, 0, 0, 0.45);
}}
.progress-row {{
    display: flex;
    flex-direction: column;
    gap: 12px;
}}
.progress-track {{
    width: 100%;
    height: 10px;
    background: rgba(255, 255, 255, 0.16);
    border-radius: 999px;
    overflow: hidden;
}}
.progress-fill {{
    width: {progress_pct}%;
    height: 100%;
    background: linear-gradient(90deg, #e11b2d, #f59e0b);
    border-radius: 999px;
}}
.footer-line {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    color: #cbd5e1;
    font-size: 24px;
    font-weight: 600;
    padding: 0 6px;
}}
.footer-line .domain {{
    color: #fbbf24;
}}
</style>
</head>
<body>
<div class="overlay-wrap">
    <div class="top-zone">
        <div class="brand-cluster">
            <img src="{logo_b64}" alt="Khobornama" />
            <div class="brand-texts">
                <span class="bn">খবরনামা</span>
                <span class="tag">TOP NEWS REELS</span>
            </div>
        </div>
        <div class="counter-pill">
            <span class="live-dot"></span>
            <span class="counter-text">{index:02d} / {total:02d}</span>
        </div>
    </div>

    <div class="bottom-zone">
        <div class="news-card">
            <div class="meta-row">
                {source_badge}
                <div class="date-chip">{safe_date}</div>
            </div>
            <div class="headline">{safe_title}</div>
        </div>
        <div class="progress-row">
            <div class="progress-track">
                <div class="progress-fill"></div>
            </div>
            <div class="footer-line">
                <span>সর্বশেষ আপডেট পেতে ফলো করুন</span>
                <span class="domain">khobornama.info.bd</span>
            </div>
        </div>
    </div>
</div>
</body>
</html>"""


def template_reels_outro(logo_b64):
    return f"""<!DOCTYPE html>
<html>
<head>
{REELS_HEAD}
<style>
.outro-wrap {{
    width: 1080px;
    height: 1920px;
    background: radial-gradient(circle at 50% 45%, #991b1b 0%, #0f172a 58%, #050811 100%);
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 80px 64px;
}}
.logo-box {{
    width: 190px;
    height: 190px;
    border-radius: 42px;
    background: #ffffff;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
    margin-bottom: 44px;
}}
.logo-box img {{
    width: 142px;
    height: 142px;
    object-fit: contain;
    border-radius: 24px;
}}
.cta-title {{
    color: #ffffff;
    font-size: 56px;
    font-weight: 700;
    line-height: 1.35;
    margin-bottom: 24px;
}}
.domain-pill {{
    background: linear-gradient(135deg, #e11b2d, #b91c1c);
    color: #fde68a;
    font-size: 42px;
    font-weight: 700;
    padding: 18px 50px;
    border-radius: 999px;
    border: 2px solid rgba(251, 191, 36, 0.7);
    margin-bottom: 36px;
}}
.follow-note {{
    color: #cbd5e1;
    font-size: 32px;
    font-weight: 600;
}}
</style>
</head>
<body>
<div class="outro-wrap">
    <div class="logo-box">
        <img src="{logo_b64}" alt="Khobornama" />
    </div>
    <div class="cta-title">সব খবরের বিস্তারিত পড়তে<br/>ভিজিট করুন</div>
    <div class="domain-pill">khobornama.info.bd</div>
    <div class="follow-note">প্রতি ৬ ঘণ্টায় শীর্ষ ২০ সংবাদের জন্য ফলো করুন</div>
</div>
</body>
</html>"""
