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
)
from moviepy.audio.AudioClip import AudioArrayClip

PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
SCRIPT_TEXT = os.environ.get(
    "REEL_SCRIPT",
    "खामोशी से अपनी पहचान बनाते रहो। वक्त खुद बताएगा कि तुम्हारा नाम क्या है। जो आज हंस रहे हैं तुम्हारी हार पर। कल वही पूछेंगे तुम्हारी कामयाबी का राज क्या है।",
).strip()
KEYWORD = os.environ.get("REEL_KEYWORD", "dark night motivation").strip()
BRAND_HANDLE = "@sonu_motivation_official"

# ElevenLabs API Key (संतुलित सेटिंग्स के साथ ताकि हिंदी एकदम साफ़ और बिना अटके बोले)
ELEVENLABS_API_KEY = "sk_6a93301f102996426c8e7d5d3ef5716dc74eaab871b0d06a"
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"  # Adam (गहरी और कड़क पुरुष आवाज़)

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


def generate_elevenlabs_full_audio(full_text, out_mp3):
    """पूरी शायरी को एक ही फ्लो में ElevenLabs से जनरेट करता है ताकि बीच में आवाज़ न टूटे"""
    if not ELEVENLABS_API_KEY:
        return False

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    # उच्च stability (0.75) और कम style (0.15) रखने से हिंदी उच्चारण कभी नहीं बिगड़ता
    payload = {
        "text": full_text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.75,
            "similarity_boost": 0.75,
            "style": 0.15,
            "use_speaker_boost": True,
        },
    }

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=35)
        if res.status_code == 200 and len(res.content) > 2000:
            with open(out_mp3, "wb") as f:
                f.write(res.content)
            print("Full smooth voice generated via ElevenLabs!")
            return True
        else:
            print(f"ElevenLabs fallback ({res.status_code}): {res.text[:140]}")
    except Exception as e:
        print(f"ElevenLabs error: {e}")

    return False


def fallback_google_tts(text, out_mp3):
    url = "https://translate.googleapis.com/translate_tts"
    params = {"ie": "UTF-8", "client": "gtx", "tl": "hi", "q": text}
    headers = {"User-Agent": "Mozilla/5.0"}
    res = requests.get(url, params=params, headers=headers, timeout=15)
    if res.status_code == 200 and len(res.content) > 500:
        with open(out_mp3, "wb") as f:
            f.write(res.content)
        return True
    raise RuntimeError(f"Fallback TTS भी फेल हुआ: HTTP {res.status_code}")


async def generate_smooth_full_voice(full_text):
    """पूरी शायरी को एक साथ कड़क, साफ़ और बिना कटे हुए फ्लो में बनाता है"""
    clean_lines = [ln.strip() for ln in re.split(r"[।\.?!]+", full_text) if ln.strip()]
    if not clean_lines:
        clean_lines = [full_text]
    formatted_text = "। ".join(clean_lines) + "।"

    out_mp3 = "voice.mp3"

    # 1. पहले ElevenLabs से एक ही फ्लो में आवाज़ जनरेट करना
    if generate_elevenlabs_full_audio(formatted_text, out_mp3):
        clip = AudioFileClip(out_mp3)
        all_timings = []
        total_chars = max(sum(len(ln) for ln in clean_lines), 1)
        cursor = 0.0
        for idx, line in enumerate(clean_lines):
            line_dur = clip.duration * (len(line) / total_chars)
            words = [w.strip() for w in line.split() if w.strip()]
            w_total = max(sum(len(w) for w in words), 1)
            w_cursor = cursor
            for w in words:
                wd = line_dur * (len(w) / w_total)
                all_timings.append(
                    {
                        "word": w,
                        "start": w_cursor,
                        "end": w_cursor + wd,
                        "line_idx": idx,
                    }
                )
                w_cursor += wd
            cursor += line_dur
        return all_timings

    # 2. बैकअप: Edge TTS (hi-IN-MadhurNeural — बिल्कुल video_2.mp4 जैसी कड़क और साफ़ आवाज़)
    for attempt in range(3):
        try:
            communicate = edge_tts.Communicate(
                formatted_text, "hi-IN-MadhurNeural", rate="-3%", pitch="-3Hz"
            )
            raw_timings = []
            has_audio = False
            with open(out_mp3, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                        has_audio = True
                    elif chunk["type"] == "WordBoundary":
                        start_sec = chunk["offset"] / 10_000_000
                        dur_sec = chunk["duration"] / 10_000_000
                        raw_timings.append(
                            {
                                "word": chunk["text"],
                                "start": start_sec,
                                "end": start_sec + max(dur_sec, 0.15),
                            }
                        )
            if has_audio and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                print("Full smooth voice generated via Edge TTS!")
                # हर शब्द को सही line_idx देना
                all_timings = []
                line_word_counts = [len(ln.split()) for ln in clean_lines]
                w_idx = 0
                for l_idx, count in enumerate(line_word_counts):
                    for _ in range(count):
                        if w_idx < len(raw_timings):
                            clean_w = re.sub(r"[।\.?!]", "", raw_timings[w_idx]["word"]).strip()
                            if clean_w:
                                all_timings.append(
                                    {
                                        "word": clean_w,
                                        "start": raw_timings[w_idx]["start"],
                                        "end": raw_timings[w_idx]["end"],
                                        "line_idx": l_idx,
                                    }
                                )
                            w_idx += 1
                return all_timings
        except Exception as e:
            print(f"Edge TTS attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(1.5)

    fallback_google_tts(formatted_text, out_mp3)
    clip = AudioFileClip(out_mp3)
    words = [re.sub(r"[।\.?!]", "", w).strip() for w in formatted_text.split() if w.strip()]
    step = clip.duration / max(len(words), 1)
    return [{"word": w, "start": i * step, "end": (i + 1) * step, "line_idx": i // 6} for i, w in enumerate(words)]


def fetch_pixabay_videos(keyword, count=5):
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
    y, x = np.ogrid[:H, :W]
    cx, cy = W / 2.0, H / 2.0
    dist = np.sqrt(((x - cx) / (W * 0.60)) ** 2 + ((y - cy) / (H * 0.60)) ** 2)
    alpha = np.clip((dist - 0.25) * 170 + 75, 75, 220).astype(np.uint8)
    overlay = np.zeros((H, W, 4), dtype=np.uint8)
    overlay[:, :, 3] = alpha
    return ImageClip(overlay).set_duration(duration)


def create_top_hook_pill(duration):
    """बिना इमोजी का साफ़-सुथरा स्टॉप-स्क्रॉल बैज (ताकि कोई □ डिब्बा न बने)"""
    hook_dur = min(3.2, duration)
    text = "अंत तक जरूर सुनना"
    font = get_font(text, 40)
    pad_x, pad_y = 40, 18
    dummy = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    bw, bh = tw + pad_x * 2, th + pad_y * 2 + 8

    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, bw, bh], radius=bh // 2, fill=(15, 15, 20, 215), outline=(255, 215, 0, 220), width=3)
    draw.text((pad_x, pad_y), text, font=font, fill=(255, 220, 40, 255))

    return (
        ImageClip(np.array(img))
        .set_duration(hook_dur)
        .set_position(("center", 230))
        .fadeout(0.4)
    )


def create_watermark_clip(handle_text, duration):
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

        arr[:, :, 0] = arr[:, :, 0] * 1.04
        arr[:, :, 2] = arr[:, :, 2] * 1.06

        if flash_alpha > 0.0:
            arr = arr * (1.0 - flash_alpha) + 255.0 * flash_alpha

        graded_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")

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
    timings = asyncio.run(generate_smooth_full_voice(SCRIPT_TEXT))
    voice_audio = AudioFileClip("voice.mp3")
    total_dur = voice_audio.duration + 0.4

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
