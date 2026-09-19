from __future__ import annotations

import pytest

from ultrastar_drift import score as S

SAMPLE = """#TITLE:Test
#ARTIST:Nobody
#BPM:300
#GAP:2000
: 0 4 60 Hel
: 4 4 62 lo~
- 12
: 16 8 64 world
E
"""


def test_notes_are_in_seconds():
    sc = S.parse(SAMPLE)
    assert sc.bpm == 300
    assert sc.gap == pytest.approx(2.0)
    assert len(sc.notes) == 3
    assert sc.notes[0][0] == pytest.approx(2.0)
    assert sc.notes[0][1] == pytest.approx(2.0 + 4 * 60 / 1200)


def test_comma_decimal_mark_is_accepted():
    """Scores in the wild are written with either decimal mark."""
    sc = S.parse(SAMPLE.replace("#BPM:300", "#BPM:300,5"))
    assert sc.bpm == pytest.approx(300.5)


def test_rewrite_moves_every_note_by_the_offset():
    sc = S.parse(SAMPLE)
    moved = S.parse(S.rewrite(sc, 1.5, 0.0))
    assert moved.bpm == pytest.approx(sc.bpm)
    for (a, _b, _p), (c, _d, _q) in zip(sc.notes, moved.notes, strict=True):
        assert c == pytest.approx(a + 1.5)


def test_rewrite_stretches_from_the_gap_not_from_zero():
    sc = S.parse(SAMPLE)
    stretched = S.parse(S.rewrite(sc, 0.0, 0.01))
    assert stretched.notes[0][0] == pytest.approx(sc.notes[0][0])
    late_before = sc.notes[-1][0] - sc.gap
    late_after = stretched.notes[-1][0] - sc.gap
    assert late_after == pytest.approx(late_before * 1.01, rel=1e-3)


def test_missing_bpm_is_refused():
    with pytest.raises(ValueError, match="BPM"):
        S.parse("#TITLE:x\n: 0 4 60 a\nE\n")
