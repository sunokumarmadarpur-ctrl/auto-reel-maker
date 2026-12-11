import asyncio
import os
import random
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

# ================= सेटिंग्स (यहाँ से बदल सकते हैं) =================
SHAYARI_LIST = [
    "Kitabo Sey Sikhoge Toh Nind Ayegi, Aur Jindagi Sey Sikhoge Toh Nind Udjayegi!",
    "Faulad Si Zidd Seene Mein Paalte Raho, Jo Aaj Puchte Hain Aukat Kal Salam Karenge!",
    "Mehnat Itni Khamoshi Se Karo, Ki Tumhari Kamyabi Shor Macha De!",
    "Waqt Sabka Aata Hai Bas Sabr Rakho, Khud Par Bharosa Aur Mehnat Jari Rakho!",
]

VOICE = "hi-IN-MadhurNeural"  # दमदार पुरुष आवाज़ (महिला आवाज़ के लिए: hi-IN-SwaraNeural)
OUTRO_TEXT = "Jindagi Se Sikho!\n...Subscribe Now..."
CHANNEL_HANDLE = "@satyamBaih"
BG_VIDEO_PATH = "bg.mp4"       # आपकी रिपॉजिटरी में मौजूद बैकग्राउंड वीडियो
OUTPUT_VIDEO_PATH = "output.mp4"
W, H = 1080, 1920              # Full HD Shorts साइज़
# ===============================================================


def get_bold_font(size):
    """GitHub Ubuntu या Windows पर उपलब्ध सबसे मोटा (Bold) फ़ॉन्ट चुनता है"""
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
    """आवाज़ (MP3) और हर एक शब्द की सटीक टाइमिंग निकालता है"""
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

    # मुख्य CTA टेक्स्ट (बीच में)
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

    # नीचे चैनल हैंडल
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
    script_text = random.choice(SHAYARI_LIST)
    audio_file = "voice.mp3"
    print("Selected Shayari:", script_text)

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
        # हल्का सिनेमैटिक ज़ूम-इन इफ़ेक्ट
        bg = bg.resize(lambda t: 1.0 + 0.04 * (t / main_duration))
    else:
        # अगर bg.mp4 न मिले तो डार्क बैकग्राउंड लेगा
        bg = ColorClip(size=(W, H), color=(15, 18, 28), duration=main_duration)

    # 3. 3-लाइन स्टैक्ड वायरल कैप्शन (हरा -> सफेद -> पीला) + पॉप-इन एनिमेशन
    colors = ["#39FF14", "#FFFFFF", "#FFD700"]  # लाइन 1: हरा, लाइन 2: सफेद, लाइन 3: पीला
    y_positions = [260, 410, 560]               # ऊपर से नीचे तीनों लाइनों की जगह
    text_clips = []

    # शब्दों को 3-3 के समूह (Group) में बाँटें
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
                # पॉप-इन बाउंस इफ़ेक्ट (शुरुआती 0.12 सेकंड में तेज़ ज़ूम सेटल)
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
