"""The detector measured against ground truth it cannot see.

No audio: a voiced mask is synthesised, a score is written to match it, and
known faults are injected. That is the same experiment as the ``validate``
command, reduced to something a continuous-integration run can do in seconds.
"""
from __future__ import annotations

import numpy as np
import pytest

from ultrastar_drift import drift as D

STEP = 512 / 22050
DURATION = 210.0


def phrases(seed: int = 0):
    """Sung phrases of a plausible song: 2 s of voice, then a breath."""
    rng = np.random.default_rng(seed)
    out, t = [], 12.0
    while t < DURATION - 6:
        length = float(rng.uniform(1.2, 3.0))
        out.append((t, t + length))
        t += length + float(rng.uniform(0.35, 1.4))
    return out


def fixture(seed: int = 0):
    """(notes, times, mask) — a score that fits its audio exactly."""
    times = np.arange(0, DURATION, STEP)
    mask = np.zeros(len(times), dtype=bool)
    notes = []
    for start, end in phrases(seed):
        mask[(times >= start) & (times < end)] = True
        # a phrase is written as a handful of notes, as a transcriber would
        edges = np.linspace(start, end, 5)
        notes += [(float(a), float(b), 60) for a, b in zip(edges, edges[1:], strict=False)]
    return notes, times, mask


def corrupt(notes, offset: float, rate: float, gap: float = 0.0):
    def t(x):
        return (x - gap) * (1 + rate) + gap + offset
    return [(t(s), t(e), p) for s, e, p in notes]


def test_healthy_score_is_left_alone():
    notes, times, mask = fixture()
    d = D.measure(notes, times, mask)
    assert not d.worth_fixing
    assert abs(d.offset) < 0.1


@pytest.mark.parametrize("offset", [0.5, 1.0, 2.0, -1.5])
def test_constant_offset_is_recovered(offset):
    notes, times, mask = fixture()
    d = D.measure(corrupt(notes, offset, 0.0), times, mask)
    assert d.worth_fixing
    assert d.offset == pytest.approx(-offset, abs=0.1)


@pytest.mark.parametrize("rate", [0.003, 0.006, 0.01])
def test_rate_drift_is_recovered_with_the_right_sign(rate):
    """Negating the slope once made drift *undetectable*, not merely mis-sized."""
    notes, times, mask = fixture()
    d = D.measure(corrupt(notes, 0.0, rate), times, mask)
    assert d.worth_fixing
    assert d.rate == pytest.approx(-rate, abs=0.002)
    assert d.rate < 0


def test_repair_actually_improves_the_fit():
    notes, times, mask = fixture()
    broken = corrupt(notes, 1.0, 0.004)
    d = D.measure(broken, times, mask)
    assert d.after > d.before
    assert d.gain >= D.MIN_GAIN


def test_one_wild_window_does_not_invent_a_drift():
    """A long ad lib in one window must not tilt the fit."""
    notes, times, mask = fixture()
    mask = mask.copy()
    mask[(times >= 100) & (times < 118)] = True      # unwritten backing vocals
    d = D.measure(notes, times, mask)
    assert abs(d.rate) < 0.001
