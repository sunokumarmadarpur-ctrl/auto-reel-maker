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
    "खामोशी से अपनी पहचान बनाते रहो। वक्त खुद बताएगा कि तुम्हारा नाम क्या है।",
).strip()
KEYWORD = os.environ.get("REEL_KEYWORD", "dark night motivation").strip()
BRAND_HANDLE = "@sonu_motivation_official"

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


def fallback_google_tts(text, out_mp3):
    """Edge TTS ब्लॉक होने पर बिना किसी एक्स्ट्रा पैकेज के Google हिंदी TTS से ऑडियो बनाता है"""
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


async def generate_single_line_voice(text, voice_name, rate, pitch, out_mp3):
    voices_to_try = [voice_name, "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]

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
            await asyncio.sleep(2.0)

    print("Switching to fallback Google Hindi TTS...")
    fallback_google_tts(text, out_mp3)
    return []


async def generate_motivational_voice_reel(full_text):
    """पूरी शायरी को कड़क और भारी पुरुष आवाज़ (MadhurNeural) में जनरेट करता है"""
    raw_lines = [ln.strip() for ln in re.split(r"[।\.?!]+", full_text) if ln.strip()]
    if not raw_lines:
        raw_lines = [full_text]

    audio_clips = []
    all_timings = []
    current_offset = 0.0

    for idx, line in enumerate(raw_lines):
        part_mp3 = f"line_{idx}.mp3"
        # पूरी रील में एकसमान भारी और दमदार मोटिवेशनल पुरुष आवाज़
        voice = "hi-IN-MadhurNeural"
        rate = "-5%"
        pitch = "-4Hz"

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


def create_builtin_dark_bgm(duration, fps=44100):
    """बिना किसी बाहरी फ़ाइल के गहरा सिनेमैटिक डार्क ड्रोन + हार्टबीट BGM बनाता है"""
    num_samples = int(fps * duration)
    t = np.linspace(0, duration, num_samples, endpoint=False)

    # गहरा सिनेमैटिक सब-बेस और डार्क कॉर्ड (D Minor मूड: 73.4Hz, 110Hz, 146.8Hz)
    drone = (
        0.45 * np.sin(2.0 * np.pi * 73.42 * t)
        + 0.30 * np.sin(2.0 * np.pi * 110.00 * t + 0.4)
        + 0.20 * np.sin(2.0 * np.pi * 146.83 * t + 0.8)
    )
    # धीमी लहरदार गूँज (Slow Atmospheric Swell)
    swell = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.22 * t)
    drone = drone * swell

    # हर 0.85 सेकंड पर धीमी मोटिवेशनल हार्टबीट बेस पल्स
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

    # स्मूथ स्टार्ट और अंत में 1.0 सेकंड का फ़ेड-आउट
    fade_in = np.clip(t / 0.5, 0.0, 1.0)
    fade_out = np.clip((duration - t) / 1.0, 0.0, 1.0)
    env = fade_in * fade_out

    mix = np.clip((drone * 0.14 + heartbeat * 0.18) * env, -1.0, 1.0)
    stereo = np.column_stack((mix, mix)).astype(np.float32)
    return AudioArrayClip(stereo, fps=fps)


def create_whoosh_bass_sfx(start_time, fps=44100):
    """क्लिप कट पर बजने वाला सिनेमैटिक Whoosh + Deep Bass Hit साउंड इफ़ेक्ट बनाता है"""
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

    wave = np.clip((whoosh + bass) * 0.55, -1.0, 1.0)
    stereo = np.column_stack((wave, wave)).astype(np.float32)
    return AudioArrayClip(stereo, fps=fps).set_start(max(start_time - 0.08, 0.0))


def create_vignette_overlay(duration):
    """किनारों पर गहरा डार्क विनेट और सिनेमैटिक डेप्थ बनाता है"""
    y, x = np.ogrid[:H, :W]
    cx, cy = W / 2.0, H / 2.0
    dist = np.sqrt(((x - cx) / (W * 0.62)) ** 2 + ((y - cy) / (H * 0.62)) ** 2)
    alpha = np.clip((dist - 0.28) * 160 + 70, 70, 210).astype(np.uint8)
    overlay = np.zeros((H, W, 4), dtype=np.uint8)
    overlay[:, :, 3] = alpha
    return ImageClip(overlay).set_duration(duration)


def create_watermark_clip(handle_text, duration):
    """वीडियो के निचले हिस्से में @sonu_motivation_official का प्रोफेशनल वाटरमार्क बनाता है"""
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
        fill=(255, 255, 255, 165),
        stroke_width=3,
        stroke_fill=(0, 0, 0, 180),
    )
    return (
        ImageClip(np.array(img))
        .set_duration(duration)
        .set_position(("center", 1620))
    )


def apply_cinematic_zoom_and_shake(clip, target_duration, is_transition_in=False, is_first_clip=False):
    """स्मूथ ज़ूम-आउट + क्लिप बदलने पर Shake Transition + डार्क कंट्रास्ट लगाता है"""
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
        scale = 1.16 - (0.14 * ease_out)

        dx, dy = 0, 0
        flash_alpha = 0.0
        fade_in_mult = 1.0

        # पहली क्लिप के शुरुआती 0.25 सेकंड में स्मूथ डार्क-टू-क्लियर एंट्री
        if is_first_clip and t < 0.25:
            fade_in_mult = 0.35 + 0.65 * (t / 0.25)

        # क्लिप बदलने पर (शुरुआती 0.35 सेकंड) कैमरा शेक + व्हिप ज़ूम + व्हाइट फ्लैश
        if is_transition_in and t < 0.35:
            decay = 1.0 - (t / 0.35)
            scale += 0.14 * (decay ** 2)
            dx = int(math.sin(t * 75.0) * 34 * decay)
            dy = int(math.cos(t * 60.0) * 24 * decay)
            if t < 0.16:
                flash_alpha = 0.55 * (1.0 - (t / 0.16))

        time_left = target_duration - t
        if time_left < 0.15:
            out_progress = 1.0 - (time_left / 0.15)
            scale += 0.08 * (out_progress ** 2)

        frame = get_frame(t)
        pil_img = Image.fromarray(frame)

        # डार्क मोटिवेशनल ग्रेडिंग: गहरा कंट्रास्ट + शार्पनेस + हल्का मूडी टोन
        pil_img = ImageEnhance.Brightness(pil_img).enhance(0.88 * fade_in_mult)
        pil_img = ImageEnhance.Contrast(pil_img).enhance(1.25)
        pil_img = ImageEnhance.Sharpness(pil_img).enhance(1.20)

        zw, zh = int(W * scale), int(H * scale)
        resized = pil_img.resize((zw, zh), Image.LANCZOS)

        max_x = max(zw - W, 0)
        max_y = max(zh - H, 0)
        left = min(max((zw - W) // 2 + dx, 0), max_x)
        top = min(max((zh - H) // 2 + dy, 0), max_y)

        cropped = resized.crop((left, top, left + W, top + H))
        arr = np.array(cropped, dtype=np.float32)

        if flash_alpha > 0.0:
            arr = arr * (1.0 - flash_alpha) + 255.0 * flash_alpha

        return np.clip(arr, 0, 255).astype(np.uint8)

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
    processed_clips = [
        apply_cinematic_zoom_and_shake(
            VideoFileClip(fn).without_audio(),
            part_dur,
            is_transition_in=(idx > 0),
            is_first_clip=(idx == 0),
        )
        for idx, fn in enumerate(clip_files)
    ]
    bg_video = concatenate_videoclips(processed_clips, method="compose")
    vignette_overlay = create_vignette_overlay(total_dur)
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

    # ऑडियो ट्रैक: कड़क वॉइस + इन-बिल्ट डार्क BGM (स्मूथ फ़ेड-आउट के साथ) + हर कट पर Whoosh/Bass SFX
    audio_tracks = [voice_audio, create_builtin_dark_bgm(total_dur)]
    for idx in range(1, len(clip_files)):
        cut_time = idx * part_dur
        audio_tracks.append(create_whoosh_bass_sfx(cut_time))

    final_audio = CompositeAudioClip(audio_tracks)

    final = CompositeVideoClip([bg_video, vignette_overlay, watermark_clip] + caption_clips).set_audio(final_audio)
    final.write_videofile("final_reel.mp4", fps=30, codec="libx264", audio_codec="aac", preset="fast", threads=4)


if __name__ == "__main__":
    build_video()
