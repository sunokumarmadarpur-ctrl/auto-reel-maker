import os
import re
import math
import time
import base64
import random
import asyncio
import urllib.parse
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.LANCZOS

import edge_tts
from moviepy.editor import (
    AudioFileClip,
    ImageClip,
    VideoClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
    concatenate_audioclips,
)
from moviepy.audio.AudioClip import AudioArrayClip

CF_ACCOUNT_ID = "673e04d697487a044459a4d3a30333d6"
CF_API_TOKEN = "cfut_nCW8uixYk8yLOw9G8qMozhaGW2vIQ7tWqDJE3ZoN30ebac87"

# ElevenLabs API Key (असली इंसान जैसी गहरी मोटिवेशनल आवाज़ के लिए)
ELEVENLABS_API_KEY = "sk_6a93301f102996426c8e7d5d3ef5716dc74eaab871b0d06a"
# गहरी और दमदार पुरुष मोटिवेशनल आवाज़ (Adam)
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"

SCRIPT_TEXT = os.environ.get(
    "REEL_SCRIPT",
    "खामोशी से अपनी मेहनत करते रहो। तानों को हंसकर बस सहते रहो। जिस दिन तेरी कामयाबी शोर मचाएगी। उस दिन पूरी दुनिया तेरे पीछे आएगी।",
).strip()

HOOK_TEXT = os.environ.get(
    "REEL_HOOK",
    "अकेले चलने वालों की यह बात जान लो",
).strip()

SCENES_TEXT = os.environ.get("REEL_SCENES", "").strip()

W, H = 1080, 1920


def get_font(text, size):
    has_devanagari = any("\u0900" <= c <= "\u097F" for c in text)
    if not has_devanagari:
        for path in [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]:
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
    for path in [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/tmp/fonts/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def generate_elevenlabs_tts(text, out_mp3):
    """ElevenLabs Multilingual v2 से गहरी, असली इंसान जैसी मोटिवेशनल आवाज़ बनाता है"""
    if not ELEVENLABS_API_KEY:
        return False

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.55,
            "similarity_boost": 0.80,
            "style": 0.35,
            "use_speaker_boost": True,
        },
    }

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=30)
        if res.status_code == 200 and len(res.content) > 1000:
            with open(out_mp3, "wb") as f:
                f.write(res.content)
            print("ElevenLabs voice generated successfully!")
            return True
        else:
            print(f"ElevenLabs fallback triggered ({res.status_code}): {res.text[:150]}")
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
    raise RuntimeError(f"Fallback TTS failed: {res.status_code}")


async def generate_single_line_voice(text, out_mp3):
    """पहले ElevenLabs से आवाज़ बनाएगा; अगर कोटा खत्म हो तो Edge TTS बैकअप चलेगा"""
    if generate_elevenlabs_tts(text, out_mp3):
        return []

    for attempt in range(3):
        try:
            communicate = edge_tts.Communicate(
                text, "hi-IN-MadhurNeural", rate="-4%", pitch="-8Hz"
            )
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
                                "end": start_sec + max(dur_sec, 0.14),
                            }
                        )
            if has_audio and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 500:
                return word_timings
        except Exception as e:
            print(f"Edge TTS attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(1.0)

    fallback_google_tts(text, out_mp3)
    return []


async def generate_shayari_voice(full_text):
    raw_lines = [ln.strip() for ln in re.split(r"[।\.?!\n]+", full_text) if ln.strip()]
    if not raw_lines:
        raw_lines = [full_text]

    audio_clips = []
    all_timings = []
    line_meta = []
    current_offset = 0.0

    for idx, line in enumerate(raw_lines):
        part_mp3 = f"line_{idx}.mp3"
        line_timings = await generate_single_line_voice(line + "।", part_mp3)
        clip = AudioFileClip(part_mp3)
        audio_clips.append(clip)

        # ElevenLabs या fallback में शब्दों की टाइमिंग क्लिप की लंबाई के हिसाब से सटीक बाँटना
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

        line_meta.append(
            {
                "start": current_offset,
                "end": current_offset + clip.duration,
                "idx": idx,
            }
        )
        current_offset += clip.duration

    merged_voice = concatenate_audioclips(audio_clips)
    merged_voice.write_audiofile("voice.mp3", fps=44100, logger=None)
    return all_timings, line_meta


def create_vignette_mask(w, h):
    y, x = np.ogrid[:h, :w]
    cx, cy = w / 2.0, h / 2.0
    dist = np.sqrt(((x - cx) / (w * 0.56)) ** 2 + ((y - cy) / (h * 0.56)) ** 2)
    vig = np.clip(1.0 - 0.38 * (dist ** 2.1), 0.55, 1.0)
    return vig[:, :, np.newaxis]


VIGNETTE = create_vignette_mask(W, H)


def save_and_polish_image(raw_bytes, out_path):
    with open(out_path, "wb") as f:
        f.write(raw_bytes)
    img = Image.open(out_path).convert("RGB")
    img = img.resize((W, H), Image.LANCZOS)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=130, threshold=2))
    img = ImageEnhance.Color(img).enhance(1.15)
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Brightness(img).enhance(0.86)
    img.save(out_path, quality=97)
    return out_path


def generate_motivational_scenes(scene_prompts, count):
    cf_headers = {
        "Authorization": f"Bearer {CF_API_TOKEN}",
        "Content-Type": "application/json",
    }
    flux_url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/@cf/black-forest-labs/flux-1-schnell"

    valid_images = []
    target_count = min(max(count, 4), 5)

    for idx in range(target_count):
        base_prompt = scene_prompts[idx % len(scene_prompts)]
        full_prompt = (
            f"ultra crisp 4K dark moody cinematic wallpaper, {base_prompt}, "
            "dramatic golden rim lighting, deep shadows, epic atmospheric mist, "
            "hyper detailed digital art masterpiece, no text, no watermark"
        )
        out_path = f"mot_scene_{idx}.jpg"
        success = False

        for attempt in range(2):
            try:
                res = requests.post(
                    flux_url,
                    headers=cf_headers,
                    json={"prompt": full_prompt},
                    timeout=45,
                )
                if res.status_code == 200:
                    ctype = res.headers.get("Content-Type", "")
                    if "application/json" in ctype:
                        b64_img = res.json().get("result", {}).get("image")
                        if b64_img:
                            raw = base64.b64decode(b64_img)
                            if len(raw) > 8000:
                                save_and_polish_image(raw, out_path)
                                valid_images.append(out_path)
                                success = True
                                break
                    elif len(res.content) > 8000:
                        save_and_polish_image(res.content, out_path)
                        valid_images.append(out_path)
                        success = True
                        break
            except Exception as e:
                print(f"Cloudflare scene {idx} retry {attempt + 1}: {e}")
            time.sleep(1.1)

        if not success:
            try:
                encoded = urllib.parse.quote(full_prompt)
                seed = random.randint(100, 99999)
                poll_url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&seed={seed}&nologo=true"
                res = requests.get(poll_url, timeout=40)
                if res.status_code == 200 and len(res.content) > 12000:
                    save_and_polish_image(res.content, out_path)
                    valid_images.append(out_path)
                    success = True
            except Exception as e:
                print(f"Pollinations scene {idx} error: {e}")

        time.sleep(1.0)

    if not valid_images:
        fallback = Image.new("RGB", (W, H), (15, 18, 28))
        d = ImageDraw.Draw(fallback)
        for y_i in range(H):
            val = int(15 + 35 * (1.0 - abs((y_i - H / 2) / (H / 2))))
            d.line([(0, y_i), (W, y_i)], fill=(val, val + 4, val + 12))
        fallback.save("mot_fallback.jpg")
        valid_images.append("mot_fallback.jpg")

    return valid_images


PARTICLES = [
    {
        "x": random.uniform(0, W),
        "y": random.uniform(220, 1650),
        "r": random.randint(2, 5),
        "vx": random.uniform(-14, 14),
        "vy": random.uniform(-38, -12),
        "phase": random.uniform(0, 6.28),
    }
    for _ in range(28)
]


def animate_motivational_scene(img_path, duration, scene_idx):
    base_img = Image.open(img_path).convert("RGB")
    mode = scene_idx % 3

    def make_frame(t):
        prog = min(max(t / max(duration, 0.01), 0.0), 1.0)
        smooth_p = prog * prog * (3.0 - 2.0 * prog)

        if mode == 0:
            scale = 1.02 + 0.06 * smooth_p
            pan_x = 0
        elif mode == 1:
            scale = 1.08 - 0.06 * smooth_p
            pan_x = 0
        else:
            scale = 1.05
            pan_x = int((smooth_p - 0.5) * 34)

        zw, zh = int(W * scale), int(H * scale)
        resized = base_img.resize((zw, zh), Image.LANCZOS)
        left = min(max((zw - W) // 2 + pan_x, 0), max(zw - W, 0))
        top = max((zh - H) // 2, 0)

        cropped = resized.crop((left, top, left + W, top + H))
        arr = np.array(cropped, dtype=np.float32) * VIGNETTE
        frame_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        global_t = t + scene_idx * 4.0
        for p in PARTICLES:
            px = (p["x"] + p["vx"] * global_t) % W
            py = 220 + ((p["y"] - 220 + p["vy"] * global_t) % 1430)
            alpha = int(85 + 75 * math.sin(global_t * 2.4 + p["phase"]))
            r = p["r"]
            odraw.ellipse([px - r, py - r, px + r, py + r], fill=(255, 215, 110, max(alpha, 25)))

        combined = Image.alpha_composite(frame_img, overlay).convert("RGB")
        return np.array(combined)

    clip = VideoClip(make_frame, duration=duration).set_fps(24)
    if scene_idx > 0 and duration > 0.45:
        clip = clip.crossfadein(0.25)
    return clip


def create_deep_motivational_bgm(duration, fps=44100):
    num_samples = int(fps * duration)
    t = np.linspace(0, duration, num_samples, endpoint=False)

    notes = [220.00, 261.63, 329.63, 293.66, 196.00, 246.94, 293.66, 220.00]
    step_dur = 0.65
    step_idx = (t / step_dur).astype(int)
    local_t = np.mod(t, step_dur)
    freqs = np.array([notes[i % len(notes)] for i in step_idx])

    piano = np.sin(2.0 * np.pi * freqs * local_t) * np.exp(-4.2 * local_t)
    deep_pad = (
        np.sin(2.0 * np.pi * 110.00 * t) * 0.55
        + np.sin(2.0 * np.pi * 164.81 * t) * 0.30
    )

    fade_in = np.clip(t / 0.5, 0.0, 1.0)
    fade_out = np.clip((duration - t) / 0.9, 0.0, 1.0)
    bgm = (piano * 0.09 + deep_pad * 0.06) * fade_in * fade_out

    stereo = np.column_stack((bgm, bgm)).astype(np.float32)
    return AudioArrayClip(stereo, fps=fps).set_duration(duration)


def create_hook_banner(hook_text, duration):
    banner_h = 195
    img = Image.new("RGBA", (W, banner_h), (10, 10, 14, 225))
    draw = ImageDraw.Draw(img)
    draw.rectangle([120, banner_h - 6, W - 120, banner_h], fill=(255, 200, 40, 255))

    font = get_font(hook_text, 48)
    words = hook_text.split()
    lines = []
    curr = ""
    for w in words:
        test = (curr + " " + w).strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) > (W - 100) and curr:
            lines.append(curr)
            curr = w
        else:
            curr = test
    if curr:
        lines.append(curr)
    lines = lines[:2]

    y = 34 if len(lines) == 2 else 68
    for idx, ln in enumerate(lines):
        bbox = draw.textbbox((0, 0), ln, font=font)
        tw = bbox[2] - bbox[0]
        color = (255, 215, 50, 255) if idx == 0 else (255, 255, 255, 255)
        draw.text(((W - tw) // 2, y), ln, font=font, fill=color, stroke_width=3, stroke_fill=(0, 0, 0, 255))
        y += 64

    return ImageClip(np.array(img)).set_duration(duration).set_position((0, 40))


def render_center_shayari_subtitle(words_list, active_idx):
    sample_text = " ".join(words_list)
    font = get_font(sample_text, 64)
    pad_x, pad_y = 40, 26
    space_w = 22

    dummy = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(dummy)

    word_widths = []
    max_h = 0
    for w in words_list:
        bbox = d.textbbox((0, 0), w, font=font)
        word_widths.append(bbox[2] - bbox[0])
        max_h = max(max_h, bbox[3] - bbox[1])

    total_w = min(sum(word_widths) + space_w * max(len(words_list) - 1, 0) + pad_x * 2, W - 70)
    total_h = max_h + pad_y * 2 + 14

    img = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [0, 0, total_w, total_h],
        radius=26,
        fill=(10, 10, 14, 195),
        outline=(255, 205, 45, 180),
        width=3,
    )

    curr_x = pad_x
    for idx, w in enumerate(words_list):
        color = (255, 215, 40, 255) if idx == active_idx else (255, 255, 255, 255)
        draw.text((curr_x, pad_y), w, font=font, fill=color, stroke_width=2, stroke_fill=(0, 0, 0, 255))
        curr_x += word_widths[idx] + space_w

    return np.array(img)


def build_video():
    timings, line_meta = asyncio.run(generate_shayari_voice(SCRIPT_TEXT))
    voice_audio = AudioFileClip("voice.mp3")
    total_dur = voice_audio.duration + 0.6

    raw_scenes = [s.strip() for s in SCENES_TEXT.split("\n") if s.strip()]
    if not raw_scenes:
        raw_scenes = [
            "cinematic dark moody illustration of a lone man walking on a misty mountain path toward golden sunrise",
            "cinematic dark moody illustration of a glowing lamp in dark rain symbolizing inner strength",
            "cinematic dark moody illustration of a silhouette standing on a cliff overlooking clouds at dawn",
            "cinematic dark moody illustration of golden sun rays breaking through dark storm clouds",
        ]

    scene_images = generate_motivational_scenes(raw_scenes, len(line_meta))

    num_lines = max(len(line_meta), 1)
    scene_clips = []
    for idx in range(num_lines):
        m = line_meta[idx]
        dur = (total_dur - m["start"]) if idx == (num_lines - 1) else max(m["end"] - m["start"], 0.5)
        img_file = scene_images[idx % len(scene_images)]
        scene_clips.append(animate_motivational_scene(img_file, dur, idx))

    bg_video = concatenate_videoclips(scene_clips, method="compose", padding=-0.22 if len(scene_clips) > 1 else 0)
    bg_video = bg_video.set_duration(total_dur)

    hook_banner = create_hook_banner(HOOK_TEXT, total_dur)

    groups = []
    curr = []
    for item in timings:
        if curr and (curr[-1]["line_idx"] != item["line_idx"] or len(curr) >= 3):
            groups.append(curr)
            curr = []
        curr.append(item)
    if curr:
        groups.append(curr)

    sub_clips = []
    for g_idx, group in enumerate(groups):
        words_list = [x["word"] for x in group]
        for w_idx, item in enumerate(group):
            t_start = item["start"]
            if (w_idx + 1) < len(group):
                t_end = group[w_idx + 1]["start"]
            elif (g_idx + 1) < len(groups):
                t_end = groups[g_idx + 1][0]["start"]
            else:
                t_end = min(item["end"] + 0.45, voice_audio.duration)

            dur = max(t_end - t_start, 0.12)
            box_arr = render_center_shayari_subtitle(words_list, w_idx)
            clip = (
                ImageClip(box_arr)
                .set_start(t_start)
                .set_duration(dur)
                .set_position(("center", 980))
            )
            sub_clips.append(clip)

    bgm = create_deep_motivational_bgm(total_dur)
    final_audio = CompositeAudioClip([voice_audio, bgm]).set_duration(total_dur).set_fps(44100)

    final = CompositeVideoClip([bg_video, hook_banner] + sub_clips).set_audio(final_audio)
    final.write_videofile(
        "final_reel.mp4",
        fps=24,
        codec="libx264",
        audio_codec="aac",
        preset="veryfast",
        bitrate="8000k",
        ffmpeg_params=["-crf", "16", "-pix_fmt", "yuv420p"],
        threads=4,
    )


if __name__ == "__main__":
    build_video()
