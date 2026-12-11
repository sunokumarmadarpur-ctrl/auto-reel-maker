import os
import re
import glob
import asyncio
import random
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.LANCZOS

import edge_tts
from moviepy.editor import VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, CompositeAudioClip, concatenate_videoclips

PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
SCRIPT_TEXT = os.environ.get("REEL_SCRIPT", "जमीर सो रहा है तेरा किस गुमान में। जिंदगी फिसल रही है वक्त के निशान में।").strip()
KEYWORD = os.environ.get("REEL_KEYWORD", "dark night motivation").strip()

W, H = 1080, 1920

def get_font(text, size):
    is_ascii = all(ord(c) < 128 for c in text)
    if is_ascii:
        for path in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
    if os.path.exists("/tmp/fonts/NotoSansDevanagari-Bold.ttf"):
        return ImageFont.truetype("/tmp/fonts/NotoSansDevanagari-Bold.ttf", size)
    return ImageFont.load_default()

async def generate_voice_with_timings(text, out_mp3):
    # शायरी को गहरी और असरदार बनाने के लिए थोड़ी धीमी और भारी आवाज
    communicate = edge_tts.Communicate(text, "hi-IN-MadhurNeural", rate="-4%", pitch="-3Hz")
    word_timings = []
    with open(out_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10_000_000
                dur_sec = chunk["duration"] / 10_000_000
                word_timings.append({
                    "word": chunk["text"],
                    "start": start_sec,
                    "end": start_sec + max(dur_sec, 0.15)
                })
    return word_timings

def fetch_pixabay_videos(keyword, count=3):
    urls = []
    for q in [keyword, "dark cinematic night", "lone man fog"]:
        api_url = f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={requests.utils.quote(q)}&per_page=15"
        try:
            res = requests.get(api_url, timeout=15)
            if res.status_code != 200:
                continue
            hits = res.json().get("hits", [])
            random.shuffle(hits)
            for h in hits:
                v_files = h.get("videos", {})
                link = v_files.get("medium", {}).get("url") or v_files.get("large", {}).get("url")
                if link and link not in urls:
                    urls.append(link)
                if len(urls) >= count:
                    return urls
        except Exception as e:
            print("Pixabay error:", e)
    return urls

def fit_vertical(clip, target_duration):
    if clip.duration < target_duration:
        loops = int(target_duration / clip.duration) + 1
        clip = concatenate_videoclips([clip] * loops)
    clip = clip.subclip(0, target_duration)
    w, h = clip.size
    target_ratio = W / H
    current_ratio = w / h
    if current_ratio > target_ratio:
        new_w = int(h * target_ratio)
        x1 = (w - new_w) // 2
        clip = clip.crop(x1=x1, y1=0, x2=x1 + new_w, y2=h)
    else:
        new_h = int(w / target_ratio)
        y1 = (h - new_h) // 2
        clip = clip.crop(x1=0, y1=y1, x2=w, y2=y1 + new_h)
    return clip.resize((W, H))

def render_karaoke_frame(words_list, active_idx):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    space_w = 22
    word_widths = []
    word_fonts = []
    max_h = 0
    for w in words_list:
        fnt = get_font(w, 72)
        word_fonts.append(fnt)
        bbox = draw.textbbox((0, 0), w, font=fnt)
        word_widths.append(bbox[2] - bbox[0])
        max_h = max(max_h, bbox[3] - bbox[1])

    total_w = sum(word_widths) + space_w * (len(words_list) - 1)
    start_x = (W - total_w) // 2
    y = int(H * 0.53)

    draw.rounded_rectangle(
        [start_x - 32, y - 22, start_x + total_w + 32, y + max_h + 26],
        radius=24,
        fill=(0, 0, 0, 175)
    )

    cur_x = start_x
    for idx, w in enumerate(words_list):
        ww = word_widths[idx]
        fnt = word_fonts[idx]
        if idx == active_idx:
            draw.rounded_rectangle(
                [cur_x - 12, y - 10, cur_x + ww + 12, y + max_h + 14],
                radius=14,
                fill=(255, 115, 0, 255)
            )
            draw.text((cur_x, y), w, font=fnt, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        else:
            draw.text((cur_x, y), w, font=fnt, fill=(245, 245, 245, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
        cur_x += ww + space_w

    return np.array(img)

def build_video():
    timings = asyncio.run(generate_voice_with_timings(SCRIPT_TEXT, "voice.mp3"))
    voice_audio = AudioFileClip("voice.mp3")
    total_dur = voice_audio.duration + 0.25

    if not timings:
        words = SCRIPT_TEXT.split()
        step = voice_audio.duration / max(len(words), 1)
        timings = [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]

    video_urls = fetch_pixabay_videos(KEYWORD, count=3)
    if not video_urls:
        raise RuntimeError("Pixabay से कोई वीडियो नहीं मिला!")

    clip_files = []
    for idx, url in enumerate(video_urls):
        fname = f"raw_{idx}.mp4"
        r = requests.get(url, timeout=30)
        with open(fname, "wb") as f:
            f.write(r.content)
        clip_files.append(fname)

    part_dur = total_dur / len(clip_files)
    processed_clips = [fit_vertical(VideoFileClip(fn).without_audio(), part_dur) for fn in clip_files]
    bg_video = concatenate_videoclips(processed_clips, method="compose")
    dark_overlay = ImageClip(np.full((H, W, 4), (0, 0, 0, 80), dtype=np.uint8)).set_duration(total_dur)

    # वाक्य/पंक्ति के हिसाब से स्मार्ट ग्रुपिंग (ताकि पिछली लाइन का शब्द अगली लाइन में न जाए)
    groups = []
    current_group = []
    for item in timings:
        current_group.append(item)
        # अगर शब्द के अंत में पूर्णविराम (।) हो या 3 शब्द पूरे हो जाएं, तो नया ग्रुप शुरू करें
        if item["word"].endswith(("।", ".", "?", "!")) or len(current_group) >= 3:
            groups.append(current_group)
            current_group = []
    if current_group:
        groups.append(current_group)

    caption_clips = []
    for g_idx, group in enumerate(groups):
        words_list = [re.sub(r"[।\.?!]", "", item["word"]) for item in group]
        words_list = [w if w else item["word"] for w, item in zip(words_list, group)]
        for idx_in_group, item in enumerate(group):
            t_start = item["start"]
            if idx_in_group + 1 < len(group):
                t_end = group[idx_in_group + 1]["start"]
            elif g_idx + 1 < len(groups):
                t_end = groups[g_idx + 1][0]["start"]
            else:
                t_end = total_dur
            dur = max(t_end - t_start, 0.08)
            frame = render_karaoke_frame(words_list, idx_in_group)
            caption_clips.append(ImageClip(frame).set_start(t_start).set_duration(dur))

    # हल्का डार्क मोटिवेशनल बैकग्राउंड म्यूजिक (12% वॉल्यूम)
    final_audio = voice_audio
    try:
        bgm_url = "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3"
        bgm_res = requests.get(bgm_url, timeout=15)
        if bgm_res.status_code == 200 and len(bgm_res.content) > 10000:
            with open("bgm.mp3", "wb") as f:
                f.write(bgm_res.content)
            bgm_clip = AudioFileClip("bgm.mp3").subclip(0, total_dur).volumex(0.12)
            final_audio = CompositeAudioClip([voice_audio, bgm_clip])
    except Exception as e:
        print("BGM skipped:", e)

    final = CompositeVideoClip([bg_video, dark_overlay] + caption_clips).set_audio(final_audio)
    final.write_videofile("final_reel.mp4", fps=30, codec="libx264", audio_codec="aac", preset="fast", threads=4)

if __name__ == "__main__":
    build_video()
