import os
import sys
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

async def generate_voice(text, out_mp3):
    # दमदार पुरुष आवाज (hi-IN-MadhurNeural)
    communicate = edge_tts.Communicate(text, "hi-IN-MadhurNeural", rate="+5%", pitch="-2Hz")
    await communicate.save(out_mp3)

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
                # मीडियम या लार्ज HD क्वालिटी चुनें
                link = v_files.get("medium", {}).get("url") or v_files.get("large", {}).get("url")
                if link and link not in urls:
                    urls.append(link)
                if len(urls) >= count:
                    return urls
        except Exception as e:
            print("Pixabay error:", e)
    return urls

def fit_vertical(clip, target_duration):
    # वीडियो को 1080x1920 (9:16) में फुल स्क्रीन फिट करना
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

def create_caption_image(text_chunk):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(FONT_PATH, 78)
    except:
        font = ImageFont.load_default()

    # टेक्स्ट की चौड़ाई मापें और बीच में रखें
    bbox = draw.textbbox((0, 0), text_chunk, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (W - tw) // 2
    y = int(H * 0.52)

    # पीछे हल्का डार्क बॉक्स (ताकि टेक्स्ट साफ चमके)
    pad_x, pad_y = 36, 24
    draw.rounded_rectangle(
        [x - pad_x, y - pad_y, x + tw + pad_x, y + th + pad_y],
        radius=24,
        fill=(0, 0, 0, 175)
    )
    # आउटलाइन और चमकता पीला/सफेद टेक्स्ट
    draw.text((x, y), text_chunk, font=font, fill=(255, 225, 0, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    return np.array(img)

def build_video():
    print("1. Generating Voiceover...")
    asyncio.run(generate_voice(SCRIPT_TEXT, "voice.mp3"))
    audio = AudioFileClip("voice.mp3")
    total_dur = audio.duration + 0.4

    print("2. Fetching Videos from Pixabay...")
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

    print("3. Assembling Dynamic Scenes...")
    part_dur = total_dur / len(clip_files)
    processed_clips = []
    for fname in clip_files:
        c = VideoFileClip(fname).without_audio()
        processed_clips.append(fit_vertical(c, part_dur))

    bg_video = concatenate_videoclips(processed_clips, method="compose")

    # हल्का डार्क ओवरले ताकि कैप्शन्स उभर कर दिखें
    dark_overlay = ImageClip(np.full((H, W, 4), (0, 0, 0, 75), dtype=np.uint8)).set_duration(total_dur)

    print("4. Creating Word-by-Word Captions...")
    words = SCRIPT_TEXT.split()
    chunks = [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]
    chunk_dur = audio.duration / max(len(chunks), 1)

    caption_clips = []
    for i, ch in enumerate(chunks):
        img_arr = create_caption_image(ch)
        ic = ImageClip(img_arr).set_start(i * chunk_dur).set_duration(chunk_dur)
        caption_clips.append(ic)

    final = CompositeVideoClip([bg_video, dark_overlay] + caption_clips).set_audio(audio)
    final.write_videofile("final_reel.mp4", fps=30, codec="libx264", audio_codec="aac", preset="fast", threads=4)
    print("Done! final_reel.mp4 created.")

if __name__ == "__main__":
    build_video()
