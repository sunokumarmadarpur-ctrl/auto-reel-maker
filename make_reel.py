import asyncio
import os
import sys
import random
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import edge_tts
from moviepy.editor import (
    VideoFileClip,
    AudioFileClip,
    ImageClip,
    CompositeVideoClip,
    ColorClip,
    concatenate_videoclips,
)

# ================= सेटिंग्स =================
VOICE = "hi-IN-MadhurNeural"
OUTRO_TEXT = "Jindagi Se Sikho!\n...Subscribe Now..."
CHANNEL_HANDLE = "@satyamBaih"
OUTPUT_VIDEO_PATH = "final_reel.mp4"
W, H = 1080, 1920
# ==========================================


def get_payload_data():
    """Activepieces se aaye script aur keyword ko padhta hai"""
    script_text = (
        os.environ.get("SCRIPT")
        or os.environ.get("SHAYARI_TEXT")
        or os.environ.get("SHAYARI")
        or os.environ.get("TEXT")
        or ""
    ).strip()

    keyword = (
        os.environ.get("KEYWORD")
        or os.environ.get("SEARCH_KEYWORD")
        or "dark night aesthetic motivation"
    ).strip()

    if not script_text and len(sys.argv) > 1:
        script_text = sys.argv[1].strip()
    if len(sys.argv) > 2 and sys.argv[2].strip():
        keyword = sys.argv[2].strip()

    if not script_text:
        script_text = "Mehnat Itni Khamoshi Se Karo, Ki Tumhari Kamyabi Shor Macha De!"

    return script_text, keyword


def download_pexels_bg(keyword, save_path="bg.mp4"):
    """Pexels API se keyword ke hisab se 9:16 vertical background video download karta hai"""
    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not pexels_key:
        print("PEXELS_API_KEY nahi mila, dark background use hoga.")
        return False

    headers = {"Authorization": pexels_key}
    url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(keyword)}&orientation=portrait&per_page=10"
    try:
        res = requests.get(url, headers=headers, timeout=20)
        data = res.json()
        videos = data.get("videos", [])
        if not videos:
            res = requests.get(
                "https://api.pexels.com/videos/search?query=dark+sky+night&orientation=portrait&per_page=5",
                headers=headers,
                timeout=20,
            )
            videos = res.json().get("videos", [])

        if videos:
            chosen = random.choice(videos)
            video_files = chosen.get("video_files", [])
            hd_files = [v for v in video_files if v.get("width", 0) >= 720]
            target_file = hd_files[0] if hd_files else video_files[0]
            vid_url = target_file["link"]

            v_res = requests.get(vid_url, stream=True, timeout=40)
            with open(save_path, "wb") as f:
                for chunk in v_res.iter_content(chunk_size=8192):
                    f.write(chunk)
            print("Background video downloaded for keyword:", keyword)
            return True
    except Exception as e:
        print("Pexels download error:", e)
    return False


def get_bold_font(size):
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
    ]
    for path in font_candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


async def generate_voice_and_timings(text, audio_path):
    communicate = edge_tts.Communicate(text, VOICE, rate="-5%", pitch="-2Hz")
    word_timings = []

    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10_000_000
                dur_sec = chunk["duration"] / 10_000_000
                word_timings.append(
                    {
                        "word": chunk["text"],
                        "start": start_sec,
                        "end": start_sec + max(dur_sec, 0.25),
                    }
                )
    return word_timings


def render_word_badge(word, color_hex, font_size=110):
    font = get_bold_font(font_size)
    pad = 40
    dummy = Image.new("RGBA", (10, 10))
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), word, font=font, stroke_width=10)
    tw = bbox[2] - bbox[0] + pad * 2
    th = bbox[3] - bbox[1] + pad * 2

    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow)
    s_draw.text(
        (pad + 6, pad + 10),
        word,
        font=font,
        fill=(0, 0, 0, 210),
        stroke_width=10,
        stroke_fill=(0, 0, 0, 210),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(img, shadow)

    main_draw = ImageDraw.Draw(img)
    main_draw.text(
        (pad, pad),
        word,
        font=font,
        fill=color_hex,
        stroke_width=10,
        stroke_fill="#000000",
    )
    return np.array(img)


def create_outro_frame():
    img = Image.new("RGBA", (W, H), (8, 8, 12, 255))
    draw = ImageDraw.Draw(img)

    title_font = get_bold_font(76)
    handle_font = get_bold_font(48)

    bbox = draw.multiline_textbbox((0, 0), OUTRO_TEXT, font=title_font, align="center", spacing=25)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.multiline_text(
        ((W - tw) // 2, (H - th) // 2 - 60),
        OUTRO_TEXT,
        font=title_font,
        fill="#FFFFFF",
        align="center",
        spacing=25,
        stroke_width=4,
        stroke_fill="#FFD700",
    )

    h_bbox = draw.textbbox((0, 0), CHANNEL_HANDLE, font=handle_font)
    hw = h_bbox[2] - h_bbox[0]
    draw.text(
        ((W - hw) // 2, (H // 2) + 160),
        CHANNEL_HANDLE,
        font=handle_font,
        fill="#39FF14",
    )
    return np.array(img.convert("RGB"))


def build_reel():
    script_text, keyword = get_payload_data()
    audio_file = "voice.mp3"
    bg_file = "bg.mp4"
    print("Received Script:", script_text)
    print("Received Keyword:", keyword)

    # 1. Awaaz aur word timing banayein
    timings = asyncio.run(generate_voice_and_timings(script_text, audio_file))
    voice_clip = AudioFileClip(audio_file)
    main_duration = voice_clip.duration + 0.5

    # 2. Keyword se Pexels background video download karein
    has_bg = download_pexels_bg(keyword, bg_file)
    if has_bg and os.path.exists(bg_file):
        bg = VideoFileClip(bg_file).without_audio()
        if bg.duration < main_duration:
            bg = bg.loop(duration=main_duration)
        else:
            bg = bg.subclip(0, main_duration)
        bg = bg.resize(height=H)
        if bg.w > W:
            bg = bg.crop(x_center=bg.w / 2, width=W)
        else:
            bg = bg.resize(width=W)
        bg = bg.resize(lambda t: 1.0 + 0.04 * (t / main_duration))
    else:
        bg = ColorClip(size=(W, H), color=(15, 18, 28), duration=main_duration)

    # 3. 3-Line Viral Pop-in Captions (Hara -> Safed -> Peela)
    colors = ["#39FF14", "#FFFFFF", "#FFD700"]
    y_positions = [260, 410, 560]
    text_clips = []

    for group_idx in range(0, len(timings), 3):
        group = timings[group_idx : group_idx + 3]
        group_end = (
            timings[group_idx + 3]["start"]
            if (group_idx + 3) < len(timings)
            else main_duration
        )

        for line_idx, item in enumerate(group):
            w_start = item["start"]
            w_dur = max(group_end - w_start, 0.2)
            word_img = render_word_badge(item["word"], colors[line_idx])

            clip = (
                ImageClip(word_img)
                .set_start(w_start)
                .set_duration(w_dur)
                .resize(lambda t: 1.22 - 0.22 * min(t / 0.12, 1.0))
                .set_position((90, y_positions[line_idx]))
            )
            text_clips.append(clip)

    main_video = CompositeVideoClip([bg] + text_clips, size=(W, H)).set_audio(voice_clip)

    # 4. Outro jodein
    outro_frame = create_outro_frame()
    outro_clip = ImageClip(outro_frame).set_duration(2.2).fadein(0.3)

    final_video = concatenate_videoclips([main_video, outro_clip], method="compose")
    final_video.write_videofile(
        OUTPUT_VIDEO_PATH,
        fps=30,
        codec="libx264",
        audio_codec="aac",
        threads=4,
        preset="fast",
    )
    print("Reel successfully created:", OUTPUT_VIDEO_PATH)


if __name__ == "__main__":
    build_reel()
