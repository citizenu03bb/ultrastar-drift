"""Where a voice sounds, independently of any note recognition.

Deciding "somebody is singing here" is far easier than "this is a D right now".
A misalignment detector built on recognised notes blames the score every time
its own detection falters — on a solo, on backing vocals, on a processed voice.
Built on voicing, it no longer depends on its most fragile part.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

HOP = 512
SR = 22050
FMIN, FMAX = 65, 1000            # a sung voice, from a low bass to a high soprano


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")
    return Path(base) / "ultrastar-drift"


def voiced_mask(vocals: Path, refresh: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """``(times, boolean mask)`` from pyin on the vocal stem, cached on disk.

    Pitch tracking a four-minute file takes tens of seconds, and a whole library
    is measured more than once, so the result is kept.
    """
    cached = cache_dir() / f"{vocals.parent.name}-{vocals.stem}.npz"
    if cached.exists() and not refresh:
        d = np.load(cached)
        return d["times"], d["mask"]

    import librosa
    import soundfile as sf

    with tempfile.TemporaryDirectory(prefix="ultrastar-drift-") as tmp:
        wav = Path(tmp) / "v.wav"
        # soundfile cannot open m4a and friends; hand the decoding to ffmpeg
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(vocals),
                        "-ac", "1", "-ar", str(SR), str(wav)], check=True)
        audio, sr = sf.read(wav, dtype="float32")
    f0, voiced, _prob = librosa.pyin(audio, fmin=FMIN, fmax=FMAX, sr=sr, hop_length=HOP)
    mask = np.isfinite(f0) & voiced
    times = np.arange(len(f0)) * HOP / sr
    cached.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cached, times=times, mask=mask)
    return times, mask


def on_voice(notes, times, mask, shift: float = 0.0) -> float:
    """Share of written-note time that lands on actual singing, in percent.

    Deliberately not recall: an isolated vocal stem also carries backing vocals
    and ad libs that no transcriber wrote down, so demanding coverage of it
    would punish a perfectly good score.
    """
    if not notes or not len(times):
        return 0.0
    step = times[1] - times[0] if len(times) > 1 else 0.01
    active = np.zeros(len(times), dtype=bool)
    for start, end, _pitch in notes:
        lo = int(max((start + shift) / step, 0))
        hi = int(min((end + shift) / step, len(times)))
        if hi > lo:
            active[lo:hi] = True
    total = active.sum()
    return float((active & mask).sum() / total * 100) if total else 0.0
