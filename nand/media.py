"""Sound, music and pictures: NAND composes, renders and plays them on this PC.

play_music: the model writes the notes; NAND synthesizes them (pure Python, no
downloads) into a WAV file and plays it through the speakers.
generate_image: a picture from a description (OpenAI image model), saved and opened.
natural_voice: spoken replies with OpenAI's text-to-speech instead of the Windows voice.
"""

from __future__ import annotations

import datetime as dt
import math
import os
import re
import struct
import wave

from .uia_tools import ToolError

MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Music", "NAND Music")
PICTURES_DIR = os.path.join(os.path.expanduser("~"), "Pictures", "NAND Pictures")
RATE = 22050
TABLE = 2048
IMAGE_MODEL = os.environ.get("NAND_IMAGE_MODEL", "gpt-image-2")
TTS_MODEL = os.environ.get("NAND_TTS_MODEL", "gpt-4o-mini-tts")
TTS_VOICE = os.environ.get("NAND_TTS_VOICE", "nova")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "nand").lower()).strip("-")[:40] or "nand"


def _stamp() -> str:
    return f"{dt.datetime.now():%Y%m%d-%H%M%S}"


# ------------------------------------------------------------------ music

# Each instrument: harmonic amplitudes (one wavetable), attack (s), decay per second
# (0 = sustained), release (s).
INSTRUMENTS = {
    "piano": ([1, 0.5, 0.3, 0.15, 0.08, 0.04], 0.005, 2.2, 0.08),
    "guitar": ([1, 0.7, 0.45, 0.3, 0.2, 0.12, 0.08], 0.003, 3.0, 0.05),
    "organ": ([1, 0.8, 0.6, 0.0, 0.4, 0.0, 0.25, 0.2], 0.02, 0.0, 0.06),
    "synth": ([1 / n for n in range(1, 13)], 0.01, 0.4, 0.08),
    "flute": ([1, 0.25, 0.08, 0.03], 0.06, 0.1, 0.08),
    "bell": ([1, 0.0, 0.5, 0.0, 0.35, 0.0, 0.0, 0.2], 0.002, 1.2, 0.3),
    "bass": ([1, 0.6, 0.3, 0.15], 0.005, 1.5, 0.05),
    "strings": ([1, 0.55, 0.4, 0.3, 0.22, 0.16, 0.12, 0.09], 0.12, 0.05, 0.2),
}
NOTE_INDEX = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
TOKEN = re.compile(r"^(r|rest|(?:[a-g](?:#|b)?-?\d?)(?:\+[a-g](?:#|b)?-?\d?)*)(?:/(\d*\.?\d+))?$", re.I)


def _freq(note: str) -> float:
    m = re.fullmatch(r"([a-g])(#|b)?(-?\d)?", note, re.I)
    if not m:
        raise ToolError(f"Can't read the note '{note}'. Use names like C4, F#3, Bb4.")
    semitone = NOTE_INDEX[m.group(1).lower()] + {"#": 1, "b": -1}.get(m.group(2) or "", 0)
    octave = int(m.group(3)) if m.group(3) else 4
    return 440.0 * 2 ** ((12 * (octave + 1) + semitone - 69) / 12)


def _parse(notes: str) -> list[tuple[list[float], float]]:
    """'C4/1 E4/0.5 R/0.5 C4+E4+G4/2' -> [([freqs], beats), ...]"""
    events = []
    for token in notes.replace(",", " ").replace("|", " ").split():
        m = TOKEN.match(token)
        if not m:
            raise ToolError(f"Can't read '{token}'. Write NOTE/beats like E4/0.5, chords as C4+E4+G4/2, rests as R/1.")
        beats = float(m.group(2)) if m.group(2) else 1.0
        head = m.group(1).lower()
        events.append(([] if head in ("r", "rest") else [_freq(n) for n in head.split("+")], beats))
    return events


def _render(events, instrument: str, seconds_per_beat: float, total: int, volume: float) -> list[float]:
    harmonics, attack, decay, release = INSTRUMENTS.get(instrument, INSTRUMENTS["piano"])
    table = [sum(a * math.sin(2 * math.pi * (h + 1) * i / TABLE) for h, a in enumerate(harmonics)) for i in range(TABLE)]
    peak = max(abs(v) for v in table) or 1.0
    table = [v / peak for v in table]
    out = [0.0] * total
    pos = 0
    for freqs, beats in events:
        length = int(beats * seconds_per_beat * RATE)
        ring = length + int(release * RATE)  # let the note fade past its slot
        a_n = max(1, int(attack * RATE))
        r_n = max(1, int(release * RATE))
        fall = math.exp(-decay / RATE) if decay else 1.0
        for f in freqs:
            step = f * TABLE / RATE
            phase, env, gain = 0.0, 1.0, volume / max(1, len(freqs)) ** 0.5
            for i in range(min(ring, total - pos)):
                if i < a_n:
                    shape = i / a_n
                elif i >= length:
                    shape = max(0.0, 1 - (i - length) / r_n)
                else:
                    shape = 1.0
                out[pos + i] += table[int(phase) & (TABLE - 1)] * env * shape * gain
                phase += step
                env *= fall
        pos += length
    return out


def play_music(tracks: list[dict], tempo_bpm: float = 110, title: str = "") -> str:
    """Synthesize the tracks (played together) and play them through the speakers."""
    import winsound

    if not tracks:
        raise ToolError("Give at least one track with notes.")
    tempo = max(30.0, min(float(tempo_bpm or 110), 300.0))
    spb = 60.0 / tempo
    parsed = [(_parse(t.get("notes", "")), t.get("instrument", "piano"), float(t.get("volume", 0.8))) for t in tracks[:6]]
    beats = max(sum(b for _f, b in events) for events, _i, _v in parsed)
    if beats * spb > 180:
        raise ToolError(f"That is {beats * spb:.0f} s long; keep a tune under 3 minutes.")
    total = int((beats * spb + 0.6) * RATE)
    mix = [0.0] * total
    for events, instrument, volume in parsed:
        for i, v in enumerate(_render(events, instrument, spb, total, volume)):
            mix[i] += v
    peak = max(1e-9, max(abs(v) for v in mix))
    gain = 0.85 / peak
    os.makedirs(MUSIC_DIR, exist_ok=True)
    path = os.path.join(MUSIC_DIR, f"{_slug(title or 'tune')}-{_stamp()}.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{total}h", *(int(v * gain * 32767) for v in mix)))
    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    instruments = ", ".join(sorted({i for _e, i, _v in parsed}))
    return f"Playing “{title or 'your tune'}” ({beats * spb:.0f} s, {instruments}) on the speakers. Saved to {path}"


def stop_sound() -> str:
    import winsound

    winsound.PlaySound(None, 0)
    return "Stopped the sound."


def play_file(path: str) -> str:
    """Play an audio or video file in its default app (MP3, WAV, MP4...)."""
    path = os.path.abspath(os.path.expandvars(os.path.expanduser(path)))
    if not os.path.isfile(path):
        raise ToolError(f"No file at {path}.")
    if path.lower().endswith(".wav"):
        import winsound

        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    else:
        os.startfile(path)
    return f"Playing {os.path.basename(path)}."


# ------------------------------------------------------------------ pictures and voice (OpenAI)

def _openai():
    from . import prompt_cache

    if "api.openai.com" not in prompt_cache.BASE_URL:
        raise ToolError("Making pictures and the natural voice need OpenAI (start NAND with --openai).")
    return prompt_cache.make_client()


def generate_image(prompt: str, size: str = "auto", set_as_wallpaper: bool = False, open_it: bool = True) -> str:
    import base64

    size = size if size in ("auto", "1024x1024", "1536x1024", "1024x1536") else "auto"
    result = _openai().images.generate(model=IMAGE_MODEL, prompt=prompt, size=size, n=1)
    data = result.data[0]
    if not getattr(data, "b64_json", None):
        raise ToolError("The image model returned no picture.")
    os.makedirs(PICTURES_DIR, exist_ok=True)
    path = os.path.join(PICTURES_DIR, f"{_slug(prompt)}-{_stamp()}.png")
    with open(path, "wb") as f:
        f.write(base64.b64decode(data.b64_json))
    done = f"Made the picture: {path}"
    if set_as_wallpaper:
        from . import system_tools

        system_tools.set_wallpaper(path)
        done += " It is now your wallpaper."
    elif open_it:
        os.startfile(path)
        done += " Opened it."
    return done


def natural_voice_available() -> bool:
    from . import prompt_cache

    return "api.openai.com" in prompt_cache.BASE_URL and os.environ.get("NAND_TTS", "1") != "0"


def speak_natural(text: str) -> None:
    """Say text with OpenAI's voice through the speakers (blocks until done)."""
    import winsound

    audio = _openai().audio.speech.create(model=TTS_MODEL, voice=TTS_VOICE, input=text[:4000], response_format="wav")
    os.makedirs(MUSIC_DIR, exist_ok=True)
    path = os.path.join(MUSIC_DIR, "last-spoken.wav")
    with open(path, "wb") as f:
        f.write(audio.content)
    winsound.PlaySound(path, winsound.SND_FILENAME)
