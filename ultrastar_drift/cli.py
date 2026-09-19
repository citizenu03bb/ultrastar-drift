"""Command line: check one song, scan a library, repair, or validate the detector."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from ultrastar_drift import drift as D
from ultrastar_drift import score as S
from ultrastar_drift.voicing import voiced_mask

MIN_NOTES = 20


def _load(folder: Path, vocals: Path | None):
    txt = S.score_for(folder)
    if not txt:
        return None, None, "no score file found"
    voc = vocals or S.vocals_for(folder, txt)
    if not voc:
        return None, None, "no vocal stem (#VOCALS header, or a *[VOC].* file)"
    sc = S.read(txt)
    if len(sc.notes) < MIN_NOTES:
        return None, None, f"only {len(sc.notes)} notes"
    return (txt, sc, voc), None, None


def _measure(sc: S.Score, voc: Path, refresh: bool = False) -> D.Drift:
    times, mask = voiced_mask(voc, refresh=refresh)
    return D.measure(sc.notes, times, mask, sc.gap)


def _report(d: D.Drift, verbose: bool) -> None:
    print(f"  notes falling on singing: {d.before:.1f} %")
    if abs(d.offset) > 0.005 or abs(d.rate) > 1e-5:
        print(f"  offset {d.offset * 1000:+.0f} ms, drift {d.rate * 100:+.3f} % "
              f"({d.total:.2f} s accumulated)  ->  {d.after:.1f} %")
    if verbose:
        for t, s in d.windows:
            print(f"    {int(t) // 60}:{int(t) % 60:02d}  {s * 1000:+7.0f} ms")


def cmd_check(args) -> int:
    loaded, _, why = _load(Path(args.folder).expanduser(), args.vocals)
    if why:
        print(f"{args.folder}: {why}", file=sys.stderr)
        return 2
    _txt, sc, voc = loaded
    d = _measure(sc, voc, args.refresh)
    _report(d, args.verbose)
    if d.worth_fixing:
        print(f"  {d.gain:+.1f} points to gain — run 'fix' to apply")
        return 1
    print(f"  gain would be {d.gain:+.1f} point(s) — nothing to repair")
    return 0


def cmd_fix(args) -> int:
    folder = Path(args.folder).expanduser()
    loaded, _, why = _load(folder, args.vocals)
    if why:
        print(f"{args.folder}: {why}", file=sys.stderr)
        return 2
    txt, sc, voc = loaded
    d = _measure(sc, voc, args.refresh)
    _report(d, args.verbose)
    if not d.worth_fixing and not args.force:
        print(f"  gain would be {d.gain:+.1f} point(s) — not repairing, use --force to insist")
        return 0
    if not args.no_backup:
        shutil.copy2(txt, txt.with_suffix(".txt.bak"))
    txt.write_text(S.rewrite(sc, d.offset, d.rate), encoding="utf-8")
    kept = "" if args.no_backup else f", backup in {txt.name}.bak"
    print(f"  repaired: {d.before:.1f} % -> {d.after:.1f} %{kept}")
    return 0


def cmd_scan(args) -> int:
    root = Path(args.library).expanduser()
    if not root.is_dir():
        print(f"{root}: not a directory", file=sys.stderr)
        return 2
    flagged = seen = 0
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        loaded, _, why = _load(folder, None)
        if why:
            if args.verbose:
                print(f"  {folder.name[:44]:<44} skipped: {why}")
            continue
        _txt, sc, voc = loaded
        d = _measure(sc, voc, args.refresh)
        seen += 1
        mark = f"  {d.gain:+5.1f} pts" if d.worth_fixing else ""
        flagged += d.worth_fixing
        if d.worth_fixing or args.verbose:
            print(f"  {folder.name[:44]:<44} {d.before:5.1f} % "
                  f"{d.offset * 1000:+6.0f} ms {d.rate * 100:+.3f} %{mark}", flush=True)
    print(f"\n  {flagged}/{seen} scores worth repairing")
    if seen:
        lo, hi = _wilson(flagged, seen)
        print(f"  binomial 95 % interval: [{lo:.0f} ; {hi:.0f}] %")
        print("  The detector has high precision and moderate recall (see 'validate'),")
        print("  so this rate is a FLOOR, never an estimate.")
    return 0


def _wilson(successes: int, total: int, z: float = 1.96):
    if not total:
        return 0.0, 0.0
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * ((p * (1 - p) + z * z / (4 * total)) / total) ** 0.5 / denom
    return max(0.0, centre - half) * 100, min(1.0, centre + half) * 100


OFFSETS = (0.0, 0.1, 0.25, 0.5, 1.0, 2.0)
RATES = (0.0, 0.001, 0.003, 0.006, 0.01)


def cmd_validate(args) -> int:
    """Inject known offsets and drifts into healthy scores, see what comes back.

    "N scores out of M" is descriptively exact and statistically empty: a
    detector that finds nothing reports the same zero as a healthy library.
    This measures sensitivity and false-alarm rate without needing any ear.
    """
    import numpy as np

    root = Path(args.library).expanduser()
    healthy = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        if len(healthy) >= args.limit:
            break
        loaded, _, why = _load(folder, None)
        if why:
            continue
        _txt, sc, voc = loaded
        times, mask = voiced_mask(voc)
        if D.measure(sc.notes, times, mask, sc.gap).worth_fixing:
            continue                                  # already faulty, not a baseline
        healthy.append((folder.name, sc, times, mask))
    if not healthy:
        print("no healthy scores found", file=sys.stderr)
        return 2
    print(f"  baseline: {len(healthy)} healthy scores\n")

    def corrupt(sc, offset, rate):
        def t(x):
            return (x - sc.gap) * (1 + rate) + sc.gap + offset
        return [(t(s), t(e), p) for s, e, p in sc.notes]

    grid = [(o, r) for o in OFFSETS for r in RATES]
    rows: dict[tuple[float, float], list] = {g: [] for g in grid}
    for _name, sc, times, mask in healthy:
        for off, rate in grid:
            d = D.measure(corrupt(sc, off, rate), times, mask, sc.gap)
            rows[(off, rate)].append((d.worth_fixing, d.offset, d.rate))

    print(f"  {'injected':<26} {'found':>9} {'offset error':>14} {'drift error':>13}")
    for (off, rate), got in rows.items():
        found = sum(1 for ok, *_ in got if ok)
        eo = np.median([abs(-o - off) for _ok, o, _r in got]) * 1000
        er = np.median([abs(-r - rate) for _ok, _o, r in got]) * 100
        label = f"offset {off * 1000:>5.0f} ms, drift {rate * 100:.1f} %"
        print(f"  {label:<26} {found:>4}/{len(got):<4} {eo:>11.0f} ms {er:>12.3f} %")

    nulls = rows[(0.0, 0.0)]
    fp = sum(1 for ok, *_ in nulls if ok)
    lo, hi = _wilson(fp, len(nulls))
    big = [got for (o, _r), got in rows.items() if o >= 1.0]
    sens = sum(sum(1 for ok, *_ in g if ok) for g in big) / sum(len(g) for g in big)
    print(f"\n  FALSE ALARMS on null injection: {fp}/{len(nulls)}"
          f"   95 % CI [{lo:.0f} ; {hi:.0f}] %")
    print(f"  SENSITIVITY on faults of 1 s or more: {sens * 100:.0f} %")
    return 0


def build_parser() -> argparse.ArgumentParser:
    def common(inherited: bool):
        """Flags accepted on either side of the subcommand.

        The subcommand's copy must not carry a default, or an absent flag there
        would silently overwrite the one given before the subcommand.
        """
        c = argparse.ArgumentParser(add_help=False)
        extra = {"default": argparse.SUPPRESS} if inherited else {}
        c.add_argument("-v", "--verbose", action="store_true", **extra)
        c.add_argument("--refresh", action="store_true",
                       help="ignore the cached voicing analysis", **extra)
        return c

    p = argparse.ArgumentParser(
        prog="ultrastar-drift", parents=[common(inherited=False)],
        description="Detect and repair score/audio misalignment in UltraStar songs.")
    sub = p.add_subparsers(dest="cmd", required=True)

    for name, fn, helptext in (("check", cmd_check, "measure one song, change nothing"),
                               ("fix", cmd_fix, "measure one song and repair it")):
        s = sub.add_parser(name, help=helptext,
                           parents=[common(inherited=True)])
        s.add_argument("folder")
        s.add_argument("--vocals", type=Path, help="isolated vocal stem, if not discoverable")
        if name == "fix":
            s.add_argument("--force", action="store_true",
                           help="repair even below the gain threshold")
            s.add_argument("--no-backup", action="store_true")
        s.set_defaults(func=fn)

    s = sub.add_parser("scan", help="measure every song of a library",
                       parents=[common(inherited=True)])
    s.add_argument("library")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("validate", help="measure the detector itself, by blind injection",
                       parents=[common(inherited=True)])
    s.add_argument("library")
    s.add_argument("--limit", type=int, default=12, help="how many healthy scores to use")
    s.set_defaults(func=cmd_validate)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
