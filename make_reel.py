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
from moviepy.editor import VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, CompositeAudioClip, concatenate_videoclips, concatenate_audioclips

PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
SCRIPT_TEXT = os.environ.get("REEL_SCRIPT", "खामोशी से अपनी पहचान बनाते रहो। वक्त खुद बताएगा कि तुम्हारा नाम क्या है।").strip()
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

async def generate_single_line_voice(text, voice_name, rate, pitch, out_mp3):
    communicate = edge_tts.Communicate(text, voice_name, rate=rate, pitch=pitch)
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

async def generate_dual_voice_reel(full_text):
    # पूर्णविराम (।) से शायरी की अलग-अलग लाइनें निकालना
    raw_lines = [ln.strip() for ln in re.split(r"[।\.?!]+", full_text) if ln.strip()]
    if not raw_lines:
        raw_lines = [full_text]

    audio_clips = []
    all_timings = []
    current_offset = 0.0

    for idx, line in enumerate(raw_lines):
        part_mp3 = f"line_{idx}.mp3"
        # सम लाइन (0, 2) कोमल महिला आवाज बोलेगी, विषम पंचलाइन (1, 3) भारी पुरुष आवाज बोलेगी
        if idx % 2 == 0 and len(raw_lines) > 1:
            voice = "hi-IN-SwaraNeural"
            rate = "-4%"
            pitch = "-1Hz"
        else:
            voice = "hi-IN-MadhurNeural"
            rate = "-5%"
            pitch = "-3Hz"

        line_timings = await generate_single_line_voice(line + "।", voice, rate, pitch, part_mp3)
        clip = AudioFileClip(part_mp3)
        audio_clips.append(clip)

        if not line_timings:
            words = line.split()
            step = clip.duration / max(len(words), 1)
            line_timings = [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]

        for item in line_timings:
            clean_w = re.sub(r"[।\.?!]", "", item["word"]).strip()
            if clean_w:
                all_timings.append({
                    "word": clean_w,
                    "start": current_offset + item["start"],
                    "end": current_offset + item["end"],
                    "line_idx": idx
                })

        current_offset += clip.duration

    merged_voice = concatenate_audioclips(audio_clips)
    merged_voice.write_audiofile("voice.mp3", fps=44100, logger=None)
    return all_timings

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

def render_clean_glow_frame(words_list, active_idx):
    # बिना किसी काले डिब्बे के साफ-सुथरे वायरल स्टाइल कैप्शन्स
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    space_w = 24
    word_widths = []
    word_fonts = []
    for idx, w in enumerate(words_list):
        sz = 82 if idx == active_idx else 74
        fnt = get_font(w, sz)
        word_fonts.append(fnt)
        bbox = draw.textbbox((0, 0), w, font=fnt)
        word_widths.append(bbox[2] - bbox[0])

    total_w = sum(word_widths) + space_w * (len(words_list) - 1)
    start_x = (W - total_w) // 2
    y = int(H * 0.52)

    cur_x = start_x
    for idx, w in enumerate(words_list):
        ww = word_widths[idx]
        fnt = word_fonts[idx]
        if idx == active_idx:
            # बोले जा रहे शब्द पर सुनहरा-नारंगी रंग और हल्की चमक (Glow)
            draw.text((cur_x + 4, y + 4), w, font=fnt, fill=(255, 90, 0, 140))
            draw.text((cur_x, y - 4), w, font=fnt, fill=(255, 195, 0, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        else:
            # बाकी शब्द साफ सफेद रंग और गहरी काली आउटलाइन में
            draw.text((cur_x, y), w, font=fnt, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        cur_x += ww + space_w

    return np.array(img)

def build_video():
    timings = asyncio.run(generate_dual_voice_reel(SCRIPT_TEXT))
    voice_audio = AudioFileClip("voice.mp3")
    total_dur = voice_audio.duration + 0.3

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
    dark_overlay = ImageClip(np.full((H, W, 4), (0, 0, 0, 95), dtype=np.uint8)).set_duration(total_dur)

    # हर लाइन के भीतर 3-3 शब्दों के साफ ग्रुप बनाना (ताकि एक लाइन का शब्द दूसरी में न मिले)
    groups = []
    current_group = []
    for item in timings:
        if current_group and (current_group[-1]["line_idx"] != item["line_idx"] or len(current_group) >= 3):
            groups.append(current_group)
            current_group = []
        current_group.append(item)
    if current_group:
        groups.append(current_group)

    caption_clips = []
    for g_idx, group in enumerate(groups):
        words_list = [item["word"] for item in group]
        for idx_in_group, item in enumerate(group):
            t_start = item["start"]
            if idx_in_group + 1 < len(group):
                t_end = group[idx_in_group + 1]["start"]
            elif g_idx + 1 < len(groups):
                t_end = groups[g_idx + 1][0]["start"]
            else:
                t_end = total_dur
            dur = max(t_end - t_start, 0.08)
            frame = render_clean_glow_frame(words_list, idx_in_group)
            caption_clips.append(ImageClip(frame).set_start(t_start).set_duration(dur))

    # इमोशनल मोटिवेशनल बैकग्राउंड म्यूजिक (22% वॉल्यूम)
    final_audio = voice_audio
    try:
        bgm_url = "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3"
        bgm_res = requests.get(bgm_url, timeout=15)
        if bgm_res.status_code == 200 and len(bgm_res.content) > 10000:
            with open("bgm.mp3", "wb") as f:
                f.write(bgm_res.content)
            bgm_clip = AudioFileClip("bgm.mp3").subclip(0, total_dur).volumex(0.22)
            final_audio = CompositeAudioClip([voice_audio, bgm_clip])
    except Exception as e:
        print("BGM skipped:", e)

    final = CompositeVideoClip([bg_video, dark_overlay] + caption_clips).set_audio(final_audio)
    final.write_videofile("final_reel.mp4", fps=30, codec="libx264", audio_codec="aac", preset="fast", threads=4)

if __name__ == "__main__":
    build_video()
