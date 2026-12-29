# ultrastar-drift

Finds UltraStar songs whose score no longer matches its audio, and repairs them
by editing two header lines.

Community scores are timed against whatever audio their author had. When yours
comes from a different release, the lyrics run ahead of the singing, or behind
it, and the song becomes unplayable. Two failures of opposite nature hide behind
that same symptom:

- a **rate drift** — a few milliseconds off at the start, over a second by the
  end, typical of a remaster running at a slightly different speed;
- a **constant offset** of several seconds, when the file is simply a different
  cut of the track.

Telling them apart matters, because shifting a drifting score just moves the
error from one end of the song to the other.

## Install

Install from GitHub. This project is not published on PyPI:

```sh
uv tool install git+https://github.com/citizenu03bb/ultrastar-drift
# or: pipx install git+https://github.com/citizenu03bb/ultrastar-drift
```

`ffmpeg` must be on the PATH; everything else comes with the package.

## Use

```sh
ultrastar-drift check "~/Music/Karaoke/songs/Artist - Title"
ultrastar-drift fix   "~/Music/Karaoke/songs/Artist - Title"
ultrastar-drift scan  "~/Music/Karaoke/songs"
```

`check` measures and changes nothing. `fix` writes the repair and keeps a
`.txt.bak` beside it. `scan` walks a whole library and reports only what is
worth repairing.

```
$ ultrastar-drift check -v "songs/Artist - Title"
  notes falling on singing: 71.4 %
  offset +120 ms, drift -0.412 % (1.05 s accumulated)  ->  92.8 %
    0:14     +130 ms
    0:42     -180 ms
    1:11     -520 ms
    ...
  +21.4 points to gain — run 'fix' to apply
```

Repairing only ever rewrites `#BPM` and `#GAP`. Not a single note is touched, so
nothing about the transcription — pitches, syllables, line breaks, golden notes,
duet parts — can be lost.

## What it needs

An **isolated vocal stem** next to the score. The tool looks for a `#VOCALS`
header (format version 1.1.0) and otherwise for a `*[VOC].*` file in the song
folder; `--vocals` points at one explicitly.

[USDB Syncer](https://github.com/bohning/usdb_syncer) can produce stems on
download, which is the easiest way to get them for a whole library. Any source
separation tool will do.

Measuring against the vocal stem rather than the full mix is what makes the
result trustworthy: a detector that has to recognise notes blames the score
every time its own detection falters on a solo, on backing vocals or on a
processed voice. Deciding *somebody is singing here* is a far easier question
than *this is a D right now*, and it is the only question this tool asks.

## How well it works

"N scores out of M were misaligned" is descriptively exact and statistically
empty: a detector that finds nothing reports the same zero as a healthy library.
So the detector is measured against faults it cannot see — known offsets and
drifts injected into scores it has already declared healthy:

```sh
ultrastar-drift validate "~/Music/Karaoke/songs"
```

On a 12-song baseline, against a grid of injected offsets and drifts:

| | |
|---|---|
| false alarms on an untouched score | **0 / 12**, 95 % CI [0 ; 24] % |
| faults of 1 s or more, detected | **64 %** |
| offset, once detected | recovered to within 0.1–0.4 s (median) |
| drift, once detected | recovered to about 80 % of its size |

Two things that table says plainly, and that no single number would:

- **It does not cry wolf.** Nothing was flagged on an untouched score. What it
  reports as broken really is broken.
- **It misses things, including obvious ones.** A third of the faults of a full
  second went undetected, and small drifts — under about 0.3 % — are below its
  resolution: the per-window shifts of a perfectly healthy song already scatter
  by several hundred milliseconds, which is more than such a drift accumulates
  over a whole track.

So a repair is worth trusting, and a clean report is not worth much.

**Read any rate it reports as a floor, never as an estimate.** High precision and
moderate recall means the songs it flags really are broken, and that it misses
some that are.

## How it works

The score is slid against the vocal stem and scored by the share of written-note
time that lands on actual singing. A single global shift cannot separate the two
failures — they look identical in the middle of a track and differ only at its
ends — so the song is cut into eight windows, each one shifted independently,
and a line is fitted through the results. The intercept is the constant offset,
the slope is the drift.

That fit is robust: an instrumental bridge or a long unwritten ad lib can send
one window far off, and without rejecting it a single bad window tilts the line
and invents a drift that is not there.

Nothing is written unless the repair gains at least four points of notes-on-voice.
A score can be measurably imperfect and still be the best available description
of its audio.

## Caveat: USDB Syncer restores the online version

If you downloaded the song through USDB Syncer, it will silently replace your
repaired `.txt` with the USDB version on the next sync, and the repair vanishes.
**Pin the song** in the syncer (pinned songs are skipped by the downloader)
before repairing it, or keep the `.txt.bak` to tell what happened.

## Limits

- Needs an isolated vocal stem; there is no full-mix mode.
- Models the fault as one offset plus one constant rate. A score whose author
  edited its timing by hand section by section, or an audio file with a cut in
  the middle, is not described by that and will not be repaired well — the
  per-window figures printed by `-v` show it, as a fit the windows disagree with.
- Recovers offsets far better than drifts. Drift is estimated from the slope of
  a line through eight noisy points, and that estimate is pulled towards zero:
  expect roughly four fifths of the real drift to be taken out, and a drift
  below 0.3 % not to be seen at all.
- Instrumental-heavy or heavily processed vocals give a weaker voicing signal,
  and the detector becomes correspondingly cautious rather than wrong.

## Development

```sh
uv run --extra dev pytest -q
uv run --extra dev ruff check .
```

The test suite synthesises its own audio-free fixtures, so it runs anywhere in
seconds and covers the same injection experiment the `validate` command performs
on real songs.

## Licence

MIT.
