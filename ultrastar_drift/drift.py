"""Detect, and repair, a misalignment between a score and its audio.

A community score is timed against whatever audio its author had. When yours
comes from a different release, the two no longer agree. Two failures of
opposite nature hide behind the same symptom:

- a **rate drift** — a few milliseconds at the start, over a second by the end,
  typical of a remaster running at a slightly different speed;
- a **constant offset** of several seconds, when it is simply a different cut.

Both are repaired by editing two headers, so nothing about the transcription is
lost. The reference is voicing, never recognised notes: see :mod:`voicing`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ultrastar_drift.voicing import on_voice

WINDOWS = 8
SEARCH = 2.0            # fine search; wider, and the objective grows local maxima
STEP = 0.02
COARSE = 10.0           # a different cut moves everything by whole seconds
COARSE_STEP = 0.05
MIN_NOTES = 8           # a window with fewer notes measures noise
MIN_GAIN = 4.0          # points of "notes on voice" below which repairing is not warranted


@dataclass
class Drift:
    rate: float                              # relative, 0.0064 means 0.64 %
    offset: float                            # seconds
    windows: list[tuple[float, float]] = field(default_factory=list)
    residual: float = 0.0                    # spread of the kept windows about the fit
    before: float = 0.0                      # notes on voice, before repair
    after: float = 0.0                       # and after

    @property
    def gain(self) -> float:
        return self.after - self.before

    @property
    def total(self) -> float:
        """Seconds accumulated by the drift over the song."""
        if not self.windows:
            return 0.0
        return abs(self.rate * (self.windows[-1][0] - self.windows[0][0]))

    @property
    def worth_fixing(self) -> bool:
        """The only criterion that matters: does repairing gain anything real?"""
        return self.gain >= MIN_GAIN


def _best_shift(notes, times, mask, centre: float, span: float, step: float) -> float:
    shifts = np.arange(centre - span, centre + span + step, step)
    scores = [on_voice(notes, times, mask, float(s)) for s in shifts]
    return float(shifts[int(np.argmax(scores))])


def measure(notes, times, mask, gap: float = 0.0) -> Drift:
    """Fit offset and rate by finding the best shift in each part of the song.

    A single global shift cannot separate the two failures: they look identical
    in the middle of the track and differ only at its ends. Measuring several
    windows and fitting a line through them tells them apart — the intercept is
    the offset, the slope is the drift.
    """
    coarse = _best_shift(notes, times, mask, 0.0, COARSE, COARSE_STEP)
    end = max(e for _s, e, _p in notes)
    pts: list[tuple[float, float]] = []
    for k in range(WINDOWS):
        lo, hi = k * end / WINDOWS, (k + 1) * end / WINDOWS
        chunk = [n for n in notes if lo <= n[0] < hi]
        if len(chunk) < MIN_NOTES:
            continue
        pts.append(((lo + hi) / 2, _best_shift(chunk, times, mask, coarse, SEARCH, STEP)))

    if len(pts) < 3:
        return Drift(0.0, coarse, pts, 0.0, on_voice(notes, times, mask),
                     on_voice(notes, times, mask, coarse))

    t = np.array([p[0] for p in pts])
    s = np.array([p[1] for p in pts])
    slope, intercept = np.polyfit(t, s, 1)

    # An instrumental bridge or a long ad lib can send one window far off. Reject
    # those on median absolute deviation before refitting, or a single bad window
    # tilts the line and invents a drift that is not there.
    resid = s - (slope * t + intercept)
    mad = float(np.median(np.abs(resid - np.median(resid))))
    keep = np.abs(resid - np.median(resid)) <= max(3 * mad, 0.05)
    if keep.sum() >= 3:
        slope, intercept = np.polyfit(t[keep], s[keep], 1)
        resid = s - (slope * t + intercept)
    else:
        keep = np.ones(len(pts), dtype=bool)

    # The windows search for the shift to APPLY to the score, so both the
    # intercept and the slope are already the correction. Negating the slope sent
    # the drift repair the wrong way, which made drift undetectable rather than
    # merely wrong — a failure only blind injection of known drifts revealed.
    d = Drift(float(slope), float(intercept), pts,
              float(np.std(resid[keep])) if keep.sum() > 1 else 0.0)
    d.before = on_voice(notes, times, mask)
    d.after = on_voice(apply(notes, d, gap), times, mask)
    return d


def apply(notes, d: Drift, gap: float):
    """Apply the repair to notes, to weigh the gain before writing anything.

    Must reproduce exactly what rewriting the headers does — time dilates from
    ``#GAP``, not from zero — or the gain reported is not the gain obtained.
    """
    def shift(t: float) -> float:
        return (t - gap) * (1 + d.rate) + gap + d.offset

    return [(shift(s), shift(e), p) for s, e, p in notes]
