import asyncio
import os
import sys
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
VOICE = "hi-IN-MadhurNeural"         # दमदार पुरुष आवाज़ (महिला आवाज़ के लिए: hi-IN-SwaraNeural)
OUTRO_TEXT = "Jindagi Se Sikho!\n...Subscribe Now..."
CHANNEL_HANDLE = "@satyamBaih"
BG_VIDEO_PATH = "bg.mp4"             # रिपॉजिटरी का बैकग्राउंड वीडियो (यदि हो)
OUTPUT_VIDEO_PATH = "final_reel.mp4"
W, H = 1080, 1920                    # Full HD Shorts साइज़
# ==========================================


def get_dynamic_shayari():
    """Activepieces / GitHub Workflow से आई Gemini की शायरी पढ़ता है"""
    # 1. Environment Variables से चेक करें (Activepieces workflow_dispatch inputs)
    for env_key in ["SHAYARI_TEXT", "SHAYARI", "TEXT", "PROMPT_TEXT", "INPUT_TEXT", "CAPTION"]:
        val = os.environ.get(env_key, "").strip()
        if val:
            return val

    # 2. अगर Command Line Argument से भेजा गया हो
    if len(sys.argv) > 1 and sys.argv[1].strip():
        return " ".join(sys.argv[1:]).strip()

    # 3. अगर रिपॉजिटरी में किसी टेक्स्ट फाइल में सेव किया गया हो
    for txt_file in ["shayari.txt", "text.txt", "script.txt", "input.txt"]:
        if os.path.exists(txt_file):
            with open(txt_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return content

    raise ValueError("Activepieces se koi Shayari text nahi mila! Workflow inputs check karein.")


def get_bold_font(size):
    """GitHub Ubuntu पर उपलब्ध सबसे मोटा (Bold) फ़ॉन्ट चुनता है"""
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
    """Gemini की शायरी से आवाज़ (MP3) और हर शब्द की सटीक टाइमिंग निकालता है"""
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


def render_word_badge(word, color_hex, font_size=115):
    """एक शब्द को मोटी काली आउटलाइन और शैडो के साथ पारदर्शी इमेज बनाता है"""
    font = get_bold_font(font_size)
    pad = 40
    dummy = Image.new("RGBA", (10, 10))
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), word, font=font, stroke_width=10)
    tw = bbox[2] - bbox[0] + pad * 2
    th = bbox[3] - bbox[1] + pad * 2

    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    # सॉफ्ट ड्रॉप शैडो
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

    # मुख्य चमकदार अक्षर + मोटा काला बॉर्डर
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
    """अंत में दिखने वाला डार्क प्रोफेशनल Outro फ्रेम बनाता है"""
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
    script_text = get_dynamic_shayari()
    audio_file = "voice.mp3"
    print("Activepieces/Gemini Shayari:", script_text)

    # 1. आवाज़ और शब्द टाइमिंग जनरेट करें
    timings = asyncio.run(generate_voice_and_timings(script_text, audio_file))
    voice_clip = AudioFileClip(audio_file)
    main_duration = voice_clip.duration + 0.5

    # 2. बैकग्राउंड वीडियो लोड करें और 9:16 (1080x1920) में सेट करें
    if os.path.exists(BG_VIDEO_PATH):
        bg = VideoFileClip(BG_VIDEO_PATH).without_audio()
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

    # 3. 3-लाइन स्टैक्ड वायरल कैप्शन (हरा -> सफेद -> पीला) + पॉप-इन एनिमेशन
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

    # 4. अंत में 2.2 सेकंड का Outro जोड़ें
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
