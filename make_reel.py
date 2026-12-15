import os
import re
import math
import asyncio
import random
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.LANCZOS

import edge_tts
from moviepy.editor import (
    VideoFileClip,
    AudioFileClip,
    ImageClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
    concatenate_audioclips,
)
from moviepy.audio.AudioClip import AudioArrayClip

PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
SCRIPT_TEXT = os.environ.get(
    "REEL_SCRIPT",
    "खामोशी से अपनी पहचान बनाते रहो। वक्त खुद बताएगा कि तुम्हारा नाम क्या है। जो आज हंस रहे हैं तुम्हारी हार पर। कल वही पूछेंगे तुम्हारी कामयाबी का राज क्या है।",
).strip()
KEYWORD = os.environ.get("REEL_KEYWORD", "dark night motivation").strip()
BRAND_HANDLE = "@sonu_motivation_official"

# ElevenLabs API Key और पुरुष + महिला की जुगलबंदी आवाज़ें
ELEVENLABS_API_KEY = "sk_6a93301f102996426c8e7d5d3ef5716dc74eaab871b0d06a"
ELEVENLABS_MALE_VOICE = "pNInz6obpgDQGcFmaJgB"    # Adam (गहरी और कड़क पुरुष आवाज़)
ELEVENLABS_FEMALE_VOICE = "EXAVITQu4vr4xnSDxMaL"  # Bella (दिल को छूने वाली मखमली महिला आवाज़)

W, H = 1080, 1920


def get_font(text, size):
    is_ascii = all(ord(c) < 128 for c in text)
    if is_ascii:
        for path in [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]:
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
    if os.path.exists("/tmp/fonts/NotoSansDevanagari-Bold.ttf"):
        return ImageFont.truetype("/tmp/fonts/NotoSansDevanagari-Bold.ttf", size)
    for path in [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def generate_elevenlabs_tts(text, voice_id, out_mp3):
    """पहला नंबर: ElevenLabs Multilingual v2 से असली इंसान जैसी गहरी और भावुक आवाज़"""
    if not ELEVENLABS_API_KEY:
        return False

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.50,
            "similarity_boost": 0.82,
            "style": 0.42,
            "use_speaker_boost": True,
        },
    }

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=30)
        if res.status_code == 200 and len(res.content) > 1000:
            with open(out_mp3, "wb") as f:
                f.write(res.content)
            print(f"ElevenLabs voice ({voice_id}) generated successfully!")
            return True
        else:
            print(f"ElevenLabs fallback ({res.status_code}): {res.text[:140]}")
    except Exception as e:
        print(f"ElevenLabs error: {e}")

    return False


def fallback_google_tts(text, out_mp3):
    """आखिरी बैकअप: Google हिंदी TTS"""
    url = "https://translate.googleapis.com/translate_tts"
    params = {
        "ie": "UTF-8",
        "client": "gtx",
        "tl": "hi",
        "q": text,
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    res = requests.get(url, params=params, headers=headers, timeout=15)
    if res.status_code == 200 and len(res.content) > 500:
        with open(out_mp3, "wb") as f:
            f.write(res.content)
        return True
    raise RuntimeError(f"Fallback TTS भी फेल हुआ: HTTP {res.status_code}")


async def generate_single_line_voice(text, is_female, out_mp3):
    """1. पहले ElevenLabs (पुरुष/महिला जुगलबंदी) -> 2. उसके बाद Edge TTS -> 3. Google TTS"""
    el_voice_id = ELEVENLABS_FEMALE_VOICE if is_female else ELEVENLABS_MALE_VOICE
    if generate_elevenlabs_tts(text, el_voice_id, out_mp3):
        return []

    edge_primary = "hi-IN-SwaraNeural" if is_female else "hi-IN-MadhurNeural"
    rate = "-2%" if is_female else "-5%"
    pitch = "+2Hz" if is_female else "-5Hz"
    voices_to_try = [edge_primary, "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]

    for attempt in range(3):
        current_voice = voices_to_try[attempt % len(voices_to_try)]
        try:
            communicate = edge_tts.Communicate(text, current_voice, rate=rate, pitch=pitch)
            word_timings = []
            has_audio = False

            with open(out_mp3, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                        has_audio = True
                    elif chunk["type"] == "WordBoundary":
                        start_sec = chunk["offset"] / 10_000_000
                        dur_sec = chunk["duration"] / 10_000_000
                        word_timings.append(
                            {
                                "word": chunk["text"],
                                "start": start_sec,
                                "end": start_sec + max(dur_sec, 0.15),
                            }
                        )

            if has_audio and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 500:
                return word_timings
        except Exception as e:
            print(f"Edge TTS attempt {attempt + 1} failed ({current_voice}): {e}")
            await asyncio.sleep(1.5)

    print("Switching to fallback Google Hindi TTS...")
    fallback_google_tts(text, out_mp3)
    return []


async def generate_motivational_voice_reel(full_text):
    """पुरुष और महिला की दमदार जुगलबंदी में पूरी शायरी जनरेट करता है (1st Male, 2nd Female, 3rd Male, 4th Female)"""
    raw_lines = [ln.strip() for ln in re.split(r"[।\.?!]+", full_text) if ln.strip()]
    if not raw_lines:
        raw_lines = [full_text]

    audio_clips = []
    all_timings = []
    current_offset = 0.0

    for idx, line in enumerate(raw_lines):
        part_mp3 = f"line_{idx}.mp3"
        # हर दूसरी लाइन पर महिला की भावुक आवाज़ और पहली/तीसरी पर पुरुष की कड़क आवाज़
        is_female = (idx % 2 == 1)

        line_timings = await generate_single_line_voice(line + "।", is_female, part_mp3)
        clip = AudioFileClip(part_mp3)
        audio_clips.append(clip)

        # ElevenLabs या Google TTS में शब्दों की लंबाई के हिसाब से एकदम सटीक टाइमिंग निकालना
        if not line_timings:
            words = [re.sub(r"[।\.?!]", "", w).strip() for w in line.split() if w.strip()]
            total_chars = max(sum(len(w) for w in words), 1)
            cursor = 0.0
            line_timings = []
            for w in words:
                w_dur = clip.duration * (len(w) / total_chars)
                line_timings.append({"word": w, "start": cursor, "end": cursor + w_dur})
                cursor += w_dur

        for item in line_timings:
            clean_w = re.sub(r"[।\.?!]", "", item["word"]).strip()
            if clean_w:
                all_timings.append(
                    {
                        "word": clean_w,
                        "start": current_offset + item["start"],
                        "end": current_offset + item["end"],
                        "line_idx": idx,
                    }
                )

        current_offset += clip.duration

    merged_voice = concatenate_audioclips(audio_clips)
    merged_voice.write_audiofile("voice.mp3", fps=44100, logger=None)
    return all_timings


def fetch_pixabay_videos(keyword, count=5):
    """Pixabay से 5 अलग-अलग डार्क मोटिवेशनल क्लिप्स लाता है ताकि हर 2.5 सेकंड पर कट लगे"""
    urls = []
    for q in [keyword, "dark cinematic night", "lone man fog", "rain street night", "lion dark"]:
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


def create_builtin_dark_bgm(duration, fps=44100):
    """गहरा सिनेमैटिक डार्क ड्रोन + हार्टबीट BGM"""
    num_samples = int(fps * duration)
    t = np.linspace(0, duration, num_samples, endpoint=False)

    drone = (
        0.45 * np.sin(2.0 * np.pi * 73.42 * t)
        + 0.30 * np.sin(2.0 * np.pi * 110.00 * t + 0.4)
        + 0.20 * np.sin(2.0 * np.pi * 146.83 * t + 0.8)
    )
    swell = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.22 * t)
    drone = drone * swell

    beat_period = 0.85
    beat_phase = np.mod(t, beat_period)
    pulse1 = np.exp(-18.0 * beat_phase) * np.sin(2.0 * np.pi * 52.0 * beat_phase)
    pulse2_t = np.maximum(beat_phase - 0.16, 0.0)
    pulse2 = np.where(
        beat_phase >= 0.16,
        0.65 * np.exp(-20.0 * pulse2_t) * np.sin(2.0 * np.pi * 48.0 * pulse2_t),
        0.0,
    )
    heartbeat = (pulse1 + pulse2) * 0.55

    fade_in = np.clip(t / 0.5, 0.0, 1.0)
    fade_out = np.clip((duration - t) / 1.0, 0.0, 1.0)
    env = fade_in * fade_out

    mix = np.clip((drone * 0.13 + heartbeat * 0.17) * env, -1.0, 1.0)
    stereo = np.column_stack((mix, mix)).astype(np.float32)
    return AudioArrayClip(stereo, fps=fps).set_duration(duration)


def create_whoosh_bass_sfx(start_time, fps=44100):
    """क्लिप कट पर बजने वाला सिनेमैटिक Whoosh + Deep Bass Hit साउंड इफ़ेक्ट"""
    dur = 0.42
    t = np.linspace(0, dur, int(fps * dur), endpoint=False)
    rng = np.random.default_rng(42)

    noise = rng.normal(0, 1, len(t))
    kernel = np.ones(18) / 18.0
    smooth_noise = np.convolve(noise, kernel, mode="same")
    whoosh_env = np.sin(np.pi * (t / dur)) ** 1.6
    whoosh = smooth_noise * whoosh_env * 0.45

    freq = 115.0 * np.exp(-4.5 * t) + 38.0
    phase = 2.0 * np.pi * np.cumsum(freq) / fps
    bass_env = np.exp(-7.5 * t)
    bass = np.sin(phase) * bass_env * 0.65

    wave = np.clip((whoosh + bass) * 0.52, -1.0, 1.0)
    stereo = np.column_stack((wave, wave)).astype(np.float32)
    return AudioArrayClip(stereo, fps=fps).set_duration(dur).set_start(max(start_time - 0.08, 0.0))


def create_vignette_overlay(duration):
    """किनारों पर गहरा डार्क विनेट और सिनेमैटिक डेप्थ"""
    y, x = np.ogrid[:H, :W]
    cx, cy = W / 2.0, H / 2.0
    dist = np.sqrt(((x - cx) / (W * 0.60)) ** 2 + ((y - cy) / (H * 0.60)) ** 2)
    alpha = np.clip((dist - 0.25) * 170 + 75, 75, 220).astype(np.uint8)
    overlay = np.zeros((H, W, 4), dtype=np.uint8)
    overlay[:, :, 3] = alpha
    return ImageClip(overlay).set_duration(duration)


def create_top_hook_pill(duration):
    """ऊपर की तरफ स्टॉप-स्क्रॉल हुक बैज जो शुरू के 3 सेकंड में दर्शक का ध्यान बांध ले"""
    hook_dur = min(3.2, duration)
    text = "अंत तक जरूर सुनना 🔥"
    font = get_font(text, 40)
    pad_x, pad_y = 36, 18
    dummy = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    bw, bh = tw + pad_x * 2, th + pad_y * 2 + 6

    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, bw, bh], radius=bh // 2, fill=(15, 15, 20, 210), outline=(255, 215, 0, 220), width=3)
    draw.text((pad_x, pad_y), text, font=font, fill=(255, 220, 40, 255))

    return (
        ImageClip(np.array(img))
        .set_duration(hook_dur)
        .set_position(("center", 230))
        .fadeout(0.4)
    )


def create_watermark_clip(handle_text, duration):
    """वीडियो के निचले हिस्से में @sonu_motivation_official का वाटरमार्क"""
    font = get_font(handle_text, 36)
    pad = 24
    dummy = Image.new("RGBA", (10, 10))
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), handle_text, font=font, stroke_width=3)
    tw = max(bbox[2] - bbox[0] + pad * 2, 20)
    th = max(bbox[3] - bbox[1] + pad * 2, 20)

    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    w_draw = ImageDraw.Draw(img)
    w_draw.text(
        (pad, pad),
        handle_text,
        font=font,
        fill=(255, 255, 255, 175),
        stroke_width=3,
        stroke_fill=(0, 0, 0, 190),
    )
    return (
        ImageClip(np.array(img))
        .set_duration(duration)
        .set_position(("center", 1620))
    )


# सुनहरे तैरते हुए कण (Floating Golden Embers VFX)
EMBERS = [
    {
        "x": random.uniform(0, W),
        "y": random.uniform(200, 1700),
        "r": random.randint(2, 5),
        "vx": random.uniform(-22, 22),
        "vy": random.uniform(-65, -25),
        "phase": random.uniform(0, 6.28),
    }
    for _ in range(26)
]


def apply_cinematic_zoom_and_shake(clip, target_duration, clip_idx, is_transition_in=False, is_first_clip=False):
    """स्मूथ ज़ूम-आउट + Shake Transition + सिनेमैटिक डार्क-गोल्ड कलर ग्रेडिंग + तैरते हुए सुनहरे कण"""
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

    base_clip = clip.resize((W, H))

    def process_frame(get_frame, t):
        progress = min(max(t / max(target_duration, 0.01), 0.0), 1.0)
        ease_out = 1.0 - (1.0 - progress) ** 2
        scale = 1.18 - (0.15 * ease_out)

        dx, dy = 0, 0
        flash_alpha = 0.0
        fade_in_mult = 1.0

        if is_first_clip and t < 0.25:
            fade_in_mult = 0.35 + 0.65 * (t / 0.25)

        if is_transition_in and t < 0.32:
            decay = 1.0 - (t / 0.32)
            scale += 0.15 * (decay ** 2)
            dx = int(math.sin(t * 80.0) * 36 * decay)
            dy = int(math.cos(t * 65.0) * 26 * decay)
            if t < 0.14:
                flash_alpha = 0.58 * (1.0 - (t / 0.14))

        time_left = target_duration - t
        if time_left < 0.14:
            out_progress = 1.0 - (time_left / 0.14)
            scale += 0.08 * (out_progress ** 2)

        frame = get_frame(t)
        pil_img = Image.fromarray(frame)

        # मूवी जैसा गहरा कंट्रास्ट और शार्पनेस फ़िल्टर
        pil_img = ImageEnhance.Brightness(pil_img).enhance(0.84 * fade_in_mult)
        pil_img = ImageEnhance.Contrast(pil_img).enhance(1.30)
        pil_img = ImageEnhance.Sharpness(pil_img).enhance(1.24)

        zw, zh = int(W * scale), int(H * scale)
        resized = pil_img.resize((zw, zh), Image.LANCZOS)

        max_x = max(zw - W, 0)
        max_y = max(zh - H, 0)
        left = min(max((zw - W) // 2 + dx, 0), max_x)
        top = min(max((zh - H) // 2 + dy, 0), max_y)

        cropped = resized.crop((left, top, left + W, top + H))
        arr = np.array(cropped, dtype=np.float32)

        # सिनेमैटिक Teal & Warm Gold कलर ग्रेडिंग (Shadow में गहरा नीला, Highlight में सुनहरा टच)
        arr[:, :, 0] = arr[:, :, 0] * 1.04  # Red/Gold boost
        arr[:, :, 2] = arr[:, :, 2] * 1.06  # Deep moody blue tint

        if flash_alpha > 0.0:
            arr = arr * (1.0 - flash_alpha) + 255.0 * flash_alpha

        graded_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")

        # तैरते हुए सुनहरे कण (Floating Golden Embers VFX)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        global_t = t + clip_idx * 2.5
        for e in EMBERS:
            ex = (e["x"] + e["vx"] * global_t) % W
            ey = 200 + ((e["y"] - 200 + e["vy"] * global_t) % 1500)
            alpha = int(95 + 85 * math.sin(global_t * 3.0 + e["phase"]))
            r = e["r"]
            odraw.ellipse([ex - r, ey - r, ex + r, ey + r], fill=(255, 200, 75, max(alpha, 30)))

        final_frame = Image.alpha_composite(graded_img, overlay).convert("RGB")
        return np.array(final_frame)

    return base_clip.fl(process_frame)


def render_word_badge(word, color_rgb, font_size=98):
    """हर शब्द को मोटी काली आउटलाइन और ड्रॉप शैडो के साथ पारदर्शी इमेज बनाता है"""
    font = get_font(word, font_size)
    pad = 45
    dummy = Image.new("RGBA", (10, 10))
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), word, font=font, stroke_width=8)
    tw = max(bbox[2] - bbox[0] + pad * 2, 20)
    th = max(bbox[3] - bbox[1] + pad * 2, 20)

    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))

    shadow = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow)
    s_draw.text(
        (pad + 6, pad + 10),
        word,
        font=font,
        fill=(0, 0, 0, 230),
        stroke_width=8,
        stroke_fill=(0, 0, 0, 230),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(img, shadow)

    main_draw = ImageDraw.Draw(img)
    main_draw.text(
        (pad, pad),
        word,
        font=font,
        fill=color_rgb,
        stroke_width=8,
        stroke_fill=(0, 0, 0, 255),
    )
    return np.array(img)


def build_video():
    timings = asyncio.run(generate_motivational_voice_reel(SCRIPT_TEXT))
    voice_audio = AudioFileClip("voice.mp3")
    total_dur = voice_audio.duration + 0.4

    # 5 अलग-अलग Pixabay क्लिप्स ताकि हर ~2.5 सेकंड पर तेज़ कट + शेक + फ़्लैश लगे
    video_urls = fetch_pixabay_videos(KEYWORD, count=5)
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
    processed_clips = [
        apply_cinematic_zoom_and_shake(
            VideoFileClip(fn).without_audio(),
            part_dur,
            clip_idx=idx,
            is_transition_in=(idx > 0),
            is_first_clip=(idx == 0),
        )
        for idx, fn in enumerate(clip_files)
    ]
    bg_video = concatenate_videoclips(processed_clips, method="compose")
    vignette_overlay = create_vignette_overlay(total_dur)
    top_hook = create_top_hook_pill(total_dur)
    watermark_clip = create_watermark_clip(BRAND_HANDLE, total_dur)

    # हर लाइन के भीतर 3-3 शब्दों के ग्रुप बनाना
    groups = []
    current_group = []
    for item in timings:
        if current_group and (current_group[-1]["line_idx"] != item["line_idx"] or len(current_group) >= 3):
            groups.append(current_group)
            current_group = []
        current_group.append(item)
    if current_group:
        groups.append(current_group)

    line_colors = [
        (57, 255, 20, 255),    # नियॉन ग्रीन
        (255, 255, 255, 255),  # चमकदार सफेद
        (255, 215, 0, 255),    # गोल्डन पीला
    ]
    y_positions = [560, 700, 840]

    caption_clips = []
    for g_idx, group in enumerate(groups):
        if (g_idx + 1) < len(groups):
            group_end = groups[g_idx + 1][0]["start"]
        else:
            group_end = min(group[-1]["end"] + 0.35, voice_audio.duration)

        for idx_in_group, item in enumerate(group):
            t_start = item["start"]
            dur = max(group_end - t_start, 0.12)
            word_badge = render_word_badge(item["word"], line_colors[idx_in_group], font_size=98)

            clip = (
                ImageClip(word_badge)
                .set_start(t_start)
                .set_duration(dur)
                .resize(lambda t: 1.24 - 0.24 * min(t / 0.11, 1.0))
                .set_position(("center", y_positions[idx_in_group]))
            )
            caption_clips.append(clip)

    audio_tracks = [voice_audio, create_builtin_dark_bgm(total_dur)]
    for idx in range(1, len(clip_files)):
        cut_time = idx * part_dur
        audio_tracks.append(create_whoosh_bass_sfx(cut_time))

    final_audio = CompositeAudioClip(audio_tracks).set_duration(total_dur).set_fps(44100)

    final = CompositeVideoClip([bg_video, vignette_overlay, top_hook, watermark_clip] + caption_clips).set_audio(final_audio)
    final.write_videofile(
        "final_reel.mp4",
        fps=30,
        codec="libx264",
        audio_codec="aac",
        preset="fast",
        bitrate="8000k",
        ffmpeg_params=["-crf", "16", "-pix_fmt", "yuv420p"],
        threads=4,
    )


if __name__ == "__main__":
    build_video()
