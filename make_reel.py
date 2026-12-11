import os
import asyncio
import random
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import edge_tts
from moviepy.editor import VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, concatenate_videoclips

PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
SCRIPT_TEXT = os.environ.get("REEL_SCRIPT", "अगर आज तुमने मेहनत नहीं की तो कल पछताना पड़ेगा। क्या तुम तैयार हो?").strip()
KEYWORD = os.environ.get("REEL_KEYWORD", "dark night motivation").strip()

W, H = 1080, 1920
FONT_PATH = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"

async def generate_voice_with_timings(text, out_mp3):
    communicate = edge_tts.Communicate(text, "hi-IN-MadhurNeural", rate="+5%", pitch="-2Hz")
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
    for q in [keyword, "dark cinematic night", "abstract dark"]:
        api_url = f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={requests.utils.quote(q)}&per_page=15"
        try:
            res = requests.get(api_url, timeout=15).json()
            hits = res.get("hits", [])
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
    try:
        font = ImageFont.truetype(FONT_PATH, 74)
    except:
        font = ImageFont.load_default()

    space_w = 22
    word_widths = []
    max_h = 0
    for w in words_list:
        bbox = draw.textbbox((0, 0), w, font=font)
        word_widths.append(bbox[2] - bbox[0])
        max_h = max(max_h, bbox[3] - bbox[1])

    total_w = sum(word_widths) + space_w * (len(words_list) - 1)
    start_x = (W - total_w) // 2
    y = int(H * 0.54)

    # पीछे हल्का डार्क बैकग्राउंड पट्टी
    draw.rounded_rectangle(
        [start_x - 32, y - 22, start_x + total_w + 32, y + max_h + 26],
        radius=24,
        fill=(0, 0, 0, 165)
    )

    cur_x = start_x
    for idx, w in enumerate(words_list):
        ww = word_widths[idx]
        if idx == active_idx:
            # बोले जा रहे शब्द के पीछे चमकता नारंगी-पीला बॉक्स और सफेद टेक्स्ट
            draw.rounded_rectangle(
                [cur_x - 12, y - 10, cur_x + ww + 12, y + max_h + 14],
                radius=14,
                fill=(255, 115, 0, 255)
            )
            draw.text((cur_x, y), w, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        else:
            # बाकी शब्द चमकते सफेद/हल्के पीले रंग में
            draw.text((cur_x, y), w, font=font, fill=(245, 245, 245, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
        cur_x += ww + space_w

    return np.array(img)

def build_video():
    timings = asyncio.run(generate_voice_with_timings(SCRIPT_TEXT, "voice.mp3"))
    audio = AudioFileClip("voice.mp3")
    total_dur = audio.duration + 0.4

    if not timings:
        words = SCRIPT_TEXT.split()
        step = audio.duration / max(len(words), 1)
        timings = [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]

    video_urls = fetch_pixabay_videos(KEYWORD, count=3)
    if not video_urls:
        raise RuntimeError("No videos fetched from Pixabay!")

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
    dark_overlay = ImageClip(np.full((H, W, 4), (0, 0, 0, 75), dtype=np.uint8)).set_duration(total_dur)

    # 3-3 शब्दों के ग्रुप में शब्द-दर-शब्द कलर हाईलाइट कैप्शन
    caption_clips = []
    group_size = 3
    for g_start in range(0, len(timings), group_size):
        group = timings[g_start:g_start + group_size]
        words_list = [item["word"] for item in group]
        for idx_in_group, item in enumerate(group):
            t_start = item["start"]
            t_end = group[idx_in_group + 1]["start"] if idx_in_group + 1 < len(group) else (
                timings[g_start + group_size]["start"] if g_start + group_size < len(timings) else total_dur
            )
            dur = max(t_end - t_start, 0.08)
            frame = render_karaoke_frame(words_list, idx_in_group)
            caption_clips.append(ImageClip(frame).set_start(t_start).set_duration(dur))

    final = CompositeVideoClip([bg_video, dark_overlay] + caption_clips).set_audio(audio)
    final.write_videofile("final_reel.mp4", fps=30, codec="libx264", audio_codec="aac", preset="fast", threads=4)

if __name__ == "__main__":
    build_video()
