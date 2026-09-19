"""Reading and rewriting UltraStar score files.

The format stores note positions in *beats*, not seconds: a note's time depends
on the file's own ``#BPM`` and ``#GAP``. That indirection is what makes repair
cheap — a whole score can be shifted or stretched by editing two header lines,
without touching a single note.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

NOTE = re.compile(r"^([:*FRG]) (-?\d+) (\d+) (-?\d+)(?: (.*))?$")
BREAK = re.compile(r"^- (-?\d+)")
HEADER = re.compile(r"^#([A-Z0-9_]+):(.*)$", re.M)


def _number(text: str) -> float:
    """Headers are written with either a dot or a comma for the decimal mark."""
    return float(text.strip().replace(",", "."))


@dataclass
class Score:
    text: str
    bpm: float
    gap: float                       # seconds
    notes: list[tuple[float, float, int]]   # (start, end, pitch), in seconds

    @property
    def beat(self) -> float:
        # UltraStar counts in quarter-beats, hence the factor four
        return 60.0 / (self.bpm * 4)


def parse(text: str) -> Score:
    bpm_m = re.search(r"^#BPM:(.*)$", text, re.M)
    gap_m = re.search(r"^#GAP:(.*)$", text, re.M)
    if not bpm_m:
        msg = "no #BPM header: not an UltraStar score"
        raise ValueError(msg)
    bpm = _number(bpm_m.group(1))
    gap = _number(gap_m.group(1)) / 1000 if gap_m else 0.0
    beat = 60.0 / (bpm * 4)
    notes = []
    for line in text.splitlines():
        if m := NOTE.match(line.rstrip("\r")):
            start, length, pitch = int(m[2]), int(m[3]), int(m[4])
            notes.append((gap + start * beat, gap + (start + length) * beat, pitch))
    return Score(text, bpm, gap, notes)


def read(path: Path) -> Score:
    # UltraStar files are routinely saved with a BOM
    return parse(path.read_text(encoding="utf-8-sig"))


def rewrite(score: Score, offset: float, rate: float) -> str:
    """Apply a constant offset and a rate change by editing the headers only.

    Time is stretched from ``#GAP``, not from zero, because that is where the
    beat grid starts. Raising the tempo makes every note happen sooner, so the
    BPM is divided by the rate rather than multiplied.
    """
    text = re.sub(r"^#BPM:.*$", f"#BPM:{score.bpm / (1 + rate):.3f}",
                  score.text, count=1, flags=re.M)
    gap_ms = score.gap * 1000 + offset * 1000
    if re.search(r"^#GAP:", text, re.M):
        return re.sub(r"^#GAP:.*$", f"#GAP:{gap_ms:.0f}", text, count=1, flags=re.M)
    return re.sub(r"^(#BPM:.*)$", rf"\1\n#GAP:{gap_ms:.0f}", text, count=1, flags=re.M)


def vocals_for(folder: Path, score_path: Path | None = None) -> Path | None:
    """The isolated vocal stem this score should be measured against.

    Format version 1.1.0 names it in a ``#VOCALS`` header; before that, the
    common convention is a ``[VOC]`` suffix next to the score.
    """
    if score_path and score_path.exists():
        head = score_path.read_text(encoding="utf-8-sig")[:4000]
        if m := re.search(r"^#VOCALS:(.*)$", head, re.M):
            candidate = folder / m.group(1).strip()
            if candidate.exists():
                return candidate
    return next((p for p in sorted(folder.glob("*[[]VOC[]].*"))
                 if p.suffix.lower() in {".flac", ".wav", ".ogg", ".opus", ".mp3", ".m4a"}), None)


def score_for(folder: Path) -> Path | None:
    """The song's own score, never a backup or an auxiliary file.

    ``Path.glob`` matches dotfiles, so a cached ``.reference.txt`` left in the
    folder would be picked up as if it were the score.
    """
    named = folder / f"{folder.name}.txt"
    if named.exists():
        return named
    return next((t for t in sorted(folder.glob("*.txt"))
                 if not t.name.startswith(".") and not t.name.endswith(".bak")), None)
