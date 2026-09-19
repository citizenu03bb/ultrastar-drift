"""The command line itself — importing it is already most of the test.

A syntax error inside the parser would otherwise go unnoticed: the other test
modules never import this one.
"""
from __future__ import annotations

import pytest

from ultrastar_drift.cli import _wilson, build_parser


def test_parser_builds_and_lists_every_command():
    p = build_parser()
    commands = {a for action in p._subparsers._group_actions for a in action.choices}
    assert commands == {"check", "fix", "scan", "validate"}


@pytest.mark.parametrize(("argv", "cmd"), [
    (["check", "song"], "check"),
    (["-v", "check", "song"], "check"),
    (["check", "-v", "song"], "check"),        # flags accepted on either side
    (["fix", "song", "--force", "--no-backup"], "fix"),
    (["scan", "library", "--refresh"], "scan"),
    (["validate", "library", "--limit", "5"], "validate"),
])
def test_accepted_invocations(argv, cmd):
    parsed = build_parser().parse_args(argv)
    assert parsed.cmd == cmd
    assert callable(parsed.func)


def test_verbose_reaches_the_subcommand_from_either_side():
    assert build_parser().parse_args(["-v", "check", "song"]).verbose
    assert build_parser().parse_args(["check", "-v", "song"]).verbose
    assert not build_parser().parse_args(["check", "song"]).verbose


def test_wilson_interval_brackets_the_point_estimate():
    lo, hi = _wilson(4, 43)
    assert lo < 4 / 43 * 100 < hi
    assert lo >= 0
    assert hi <= 100


def test_wilson_is_defined_at_zero_successes():
    """A clean library must report an interval, not crash or claim certainty."""
    lo, hi = _wilson(0, 12)
    assert lo == 0
    assert hi > 0
