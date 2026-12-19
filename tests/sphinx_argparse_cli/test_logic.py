from __future__ import annotations

import importlib
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

from sphinx_argparse_cli._logic import (  # ruff:ignore[import-private-name]  # paired module test
    load_help_text,
    make_id,
    make_id_lower,
)

if TYPE_CHECKING:
    from io import StringIO

    from sphinx.testing.util import SphinxTestApp


@pytest.fixture(scope="session")
def opt_grp_name() -> tuple[str, str]:
    return "options", "options"


@pytest.fixture
def build_outcome(app: SphinxTestApp, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    if prepare_marker := request.node.get_closest_marker("prepare"):
        directive_args: list[str] | None = prepare_marker.kwargs.get("directive_args")
        if directive_args:  # pragma: no branch  # every prepare marker passes directive_args
            index = Path(app.confdir) / "index.rst"
            if not any(i.startswith(":module:") for i in directive_args):
                directive_args.append(":module: parser")
            if not any(i.startswith(":func:") for i in directive_args):
                directive_args.append(":func: make")
            index.write_text(os.linesep.join([".. sphinx_argparse_cli::", *[f"  {i}" for i in directive_args]]))

    sphinx_marker = request.node.get_closest_marker("sphinx")
    assert sphinx_marker is not None
    ext = {"html": "html", "text": "txt"}[sphinx_marker.kwargs.get("buildername")]

    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    app.build()
    return (Path(app.outdir) / f"index.{ext}").read_text()


@pytest.mark.sphinx(buildername="html", testroot="basic")
def test_basic_as_html(build_outcome: str) -> None:
    assert build_outcome
    assert "custom.css" not in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="complex")
def test_complex_as_text(build_outcome: str) -> None:
    expected = (Path(__file__).parents[1] / "complex.txt").read_text()
    assert build_outcome == expected


@pytest.mark.sphinx(buildername="html", testroot="complex")
def test_complex_as_html(build_outcome: str) -> None:
    assert build_outcome


@pytest.mark.sphinx(buildername="html", testroot="hook")
def test_hook(build_outcome: str) -> None:
    assert build_outcome


@pytest.mark.sphinx(buildername="text", testroot="hook-intermixed")
def test_hook_intermixed(build_outcome: str) -> None:
    assert (
        build_outcome
        == """foo - CLI interface
*******************

   foo [--flag FLAG]


foo options
===========

* **"--flag"** "FLAG" - a flag
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="hook-fail")
def test_hook_fail(app: SphinxTestApp, warning: StringIO) -> None:
    app.build()
    text = (Path(app.outdir) / "index.txt").read_text()
    assert "Failed to hook argparse to get ArgumentParser" in warning.getvalue()
    assert not text


@pytest.mark.sphinx(buildername="text", testroot="prog")
def test_prog_as_text(build_outcome: str) -> None:
    assert build_outcome == "magic - CLI interface\n*********************\n\n   magic\n"


@pytest.mark.sphinx(buildername="text", testroot="title-set")
def test_set_title_as_text(build_outcome: str) -> None:
    assert build_outcome == "My own title\n************\n\n   foo\n"


@pytest.mark.sphinx(buildername="text", testroot="title-empty")
def test_empty_title_as_text(build_outcome: str) -> None:
    assert build_outcome == "   foo\n"


@pytest.mark.sphinx(buildername="text", testroot="description-set")
def test_set_description_as_text(build_outcome: str) -> None:
    assert build_outcome == "foo - CLI interface\n*******************\n\nMy own description\n\n   foo\n"


@pytest.mark.sphinx(buildername="text", testroot="description-empty")
def test_empty_description_as_text(build_outcome: str) -> None:
    assert build_outcome == "foo - CLI interface\n*******************\n\n   foo\n"


@pytest.mark.sphinx(buildername="html", testroot="description-multiline")
def test_multiline_description_as_html(build_outcome: str) -> None:
    ref = (
        "<pre><span></span>This description\nspans multiple lines.\n\n  this line is indented.\n    and also this.\n\n"
        "Now this should be a separate paragraph.\n</pre>"
    )
    assert ref in build_outcome

    ref = "<pre><span></span>This group description\n\nspans multiple lines.\n</pre>"
    assert ref in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="epilog-set")
def test_set_epilog_as_text(build_outcome: str) -> None:
    assert build_outcome == "foo - CLI interface\n*******************\n\n   foo\n\nMy own epilog\n"


@pytest.mark.sphinx(buildername="text", testroot="epilog-empty")
def test_empty_epilog_as_text(build_outcome: str) -> None:
    assert build_outcome == "foo - CLI interface\n*******************\n\n   foo\n"


@pytest.mark.sphinx(buildername="html", testroot="epilog-multiline")
def test_multiline_epilog_as_html(build_outcome: str) -> None:
    ref = (
        "<pre><span></span>This epilog\nspans multiple lines.\n\n  this line is indented.\n    and also this.\n\n"
        "Now this should be a separate paragraph.\n</pre>"
    )
    assert ref in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="epilog-multiline-subclass")
def test_multiline_epilog_subclass_formatter_as_html(build_outcome: str) -> None:
    ref = (
        "<pre><span></span>This epilog\nspans multiple lines.\n\n  this line is indented.\n    and also this.\n\n"
        "Now this should be a separate paragraph.\n</pre>"
    )
    assert ref in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="subcommand-epilog-raw")
def test_sub_command_description_epilog_as_text(build_outcome: str) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog {raw,plain} ...

   root description
     kept as is


prog raw
========

   prog raw [--flag FLAG]

   raw description
     kept as is


prog raw options
----------------

* **"--flag"** "FLAG" - raw flag

   raw epilog
     kept as is


prog plain
==========

   prog plain

plain description   reflowed

plain epilog   reflowed

   root epilog
     kept as is
"""
    )


@pytest.mark.sphinx(buildername="html", testroot="smartquotes")
def test_option_dashes_survive_smartquotes(build_outcome: str) -> None:
    # option names mentioned in parser-supplied text keep their double hyphen
    assert "Pass input via <span>--text</span> or stdin." in build_outcome
    assert "see also <span>--2fa</span> and <span>--dry_run</span>." in build_outcome
    assert "combine with <span>--output</span> for files" in build_outcome
    assert "build things with <span>--flair</span>" in build_outcome
    for mangled in ("\u2013text", "\u2013output", "\u20132fa", "\u2013dry_run", "\u2013flair"):
        assert mangled not in build_outcome
    # the surrounding text keeps normal typography
    assert "north\u2013south and 10\u201320" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="complex")
@pytest.mark.prepare(directive_args=[":usage_width: 100"])
def test_usage_width_default(build_outcome: str) -> None:
    assert "complex second [-h] [--flag] [--root] one pos_two\n" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="complex")
@pytest.mark.prepare(directive_args=[":module: parser", ":func: make", ":usage_width: 50"])
def test_usage_width_custom(build_outcome: str) -> None:
    assert "complex second [-h] [--flag] [--root]\n" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="complex")
@pytest.mark.prepare(directive_args=[":usage_first:"])
def test_set_usage_first(build_outcome: str) -> None:
    assert "complex [-h]" in build_outcome.split("argparse tester", maxsplit=1)[0]
    assert "complex first [-h]" in build_outcome.split("a-first-desc", maxsplit=1)[0]


@pytest.mark.sphinx(buildername="text", testroot="help-apostrophe")
def test_help_apostrophe(build_outcome: str, warning: StringIO) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog [--a A] [--b B]


prog options
============

* **"--a"** "A" - don't use it's value

* **"--b"** "B" - it's a "'thing'" to see
"""
    )
    assert not warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="suppressed-action")
def test_suppressed_action(build_outcome: str) -> None:
    assert (
        build_outcome
        == """foo - CLI interface
*******************

desc

   foo
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="subparsers-positional")
def test_subparsers_after_positional(build_outcome: str) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog root {run} ...


prog positional arguments
=========================

* **"root"** - root positional


prog root run
=============

   prog root run target {go} ...


prog root run positional arguments
----------------------------------

* **"target"** - run positional


prog root run target go
=======================

   prog root run target go [--flag FLAG]


prog root run target go options
-------------------------------

* **"--flag"** "FLAG" - go flag
"""
    )


@pytest.mark.parametrize(
    ("example", "output"),
    [
        pytest.param("", "", id="empty"),
        pytest.param("{", "{", id="lone-brace"),
        pytest.param('"', '"', id="lone-double-quote"),
        pytest.param("'", "'", id="lone-single-quote"),
        pytest.param("{a}", "``{a}``", id="braces"),
        pytest.param('"a"', '``"a"``', id="double-quoted"),
        pytest.param("'a'", "``'a'``", id="single-quoted"),
        pytest.param("don't use it's value", "don't use it's value", id="apostrophes"),
        pytest.param("it's a 'thing' to see", "it's a ``'thing'`` to see", id="apostrophe-and-quoted"),
        pytest.param("'a' and 'b'", "``'a'`` and ``'b'``", id="two-quoted"),
        pytest.param('say "hi" or "bye"', 'say ``"hi"`` or ``"bye"``', id="two-double-quoted"),
        pytest.param("e.g. '{name}-{version}'", "e.g. ``'{name}-{version}'``", id="braces-in-single-quotes"),
        pytest.param('e.g. "{name}"', 'e.g. ``"{name}"``', id="braces-in-double-quotes"),
        pytest.param("one of {'fast', 'best'}", "one of ``{'fast', 'best'}``", id="quotes-in-braces"),
        pytest.param('"it\'s" and {a}', '``"it\'s"`` and ``{a}``', id="apostrophe-in-double-quotes"),
    ],
)
def test_help_loader(example: str, output: str) -> None:
    assert load_help_text(example) == output


@pytest.mark.sphinx(buildername="html", testroot="ref")
def test_ref_as_html(build_outcome: str) -> None:
    ref = (
        '<p>Flag <a class="reference internal" href="#prog---root"><span class="std std-ref">prog --root</span></a> and'
        ' positional <a class="reference internal" href="#prog-root"><span class="std std-ref">prog root</span></a>.'
        "</p>"
    )
    assert ref in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="ref-prefix-doc")
def test_ref_prefix_doc(build_outcome: str) -> None:
    ref = (
        '<p>Flag <a class="reference internal" href="#prog---root"><span class="std std-ref">prog --root</span></a> and'
        ' positional <a class="reference internal" href="#prog-root"><span class="std std-ref">prog root</span></a>.'
        "</p>"
    )
    assert ref in build_outcome


_HREFS_PATTERN: Final[re.Pattern[str]] = re.compile(
    r'<a class="reference internal" href="(#[^"]+)"><code class="xref std std-option'
)


@pytest.mark.sphinx(buildername="html", testroot="option")
def test_option_role_as_html(build_outcome: str, warning: StringIO) -> None:
    hrefs = _HREFS_PATTERN.findall(build_outcome)
    assert hrefs == [
        "#prog---root",
        "#prog--r",
        "#prog-run---magic",
        "#prog-run-target",
        "#prog-run---magic",
        "#prog-run---magic",
    ]
    assert not warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="subparsers-suppressed")
def test_suppressed_sub_command(build_outcome: str) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog {run,secret} ...


prog run
========

run it

   prog run
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="python-colors")
def test_usage_ignores_python_colors(build_outcome: str) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog [--flag FLAG] {run} ...


prog options
============

* **"--flag"** "FLAG" - a flag


prog run
========

   prog run [--magic MAGIC]


prog run options
----------------

* **"--magic"** "MAGIC" - magic
"""
    )


_HEADINGS_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"""
        <h[23]>
        (?P<text>[^<]*)  # heading text
        <a[ ]class="headerlink"[ ]href="(?P<anchor>\#[^"]*)"  # in-page anchor
        """,
    re.VERBOSE,
)


@pytest.mark.sphinx(buildername="html", testroot="subcommand-placeholder")
def test_sub_command_placeholder_nested(build_outcome: str) -> None:
    headings = _HEADINGS_PATTERN.findall(build_outcome)
    assert headings == [
        ("prog positional arguments", "#prog-positional-arguments"),
        ("prog first (f)", "#prog-root-first-(f)"),
        ("prog first options", "#prog-root-first-options"),
        ("prog first nested", "#prog-root-first-nested"),
        ("prog first nested options", "#prog-root-first-nested-options"),
    ]


@pytest.mark.sphinx(buildername="text", testroot="help-nodes")
def test_help_nodes_as_text(build_outcome: str) -> None:
    assert (
        build_outcome
        == """prog - CLI interface
********************

   prog [--blank BLANK] [--list LIST] [--two TWO]


prog options
============

* **"--blank"** "BLANK"

* **"--list"** "LIST"

  * item one

  * item two

* **"--two"** "TWO" - first paragraph

  second paragraph
"""
    )


@pytest.mark.sphinx(buildername="html", testroot="help-nodes")
def test_help_nodes_as_html(build_outcome: str, warning: StringIO) -> None:
    assert "<p></p>" not in build_outcome
    assert not warning.getvalue()


_UNTITLED_GROUP_PATTERN: Final[re.Pattern[str]] = re.compile(
    r'<h2>(?P<text>.*?)<a class="headerlink" href="(?P<anchor>#[^"]+)"'
)


@pytest.mark.sphinx(buildername="html", testroot="group-untitled")
def test_group_untitled(build_outcome: str, warning: StringIO) -> None:
    headings = _UNTITLED_GROUP_PATTERN.findall(build_outcome)
    assert headings == [
        ("tool options", "#tool-options"),
        ("tool only a description", "#tool-only-a-description"),
        ("tool another", "#tool-another"),
        ("tool arguments", "#tool-arguments"),
    ]
    assert "<p>only a description</p>" not in build_outcome
    assert not warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="ref-duplicate-label")
def test_ref_duplicate_label(build_outcome: tuple[str, str], warning: StringIO) -> None:
    assert build_outcome
    assert "duplicate label prog---help" in warning.getvalue()


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-default")
def test_group_title_prefix_default(build_outcome: str) -> None:
    assert '<h2>prog positional arguments<a class="headerlink" href="#prog-positional-arguments"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-empty")
def test_group_title_prefix_empty(build_outcome: str) -> None:
    assert '<h2>positional arguments<a class="headerlink" href="#prog-positional-arguments"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-custom")
def test_group_title_prefix_custom(build_outcome: str) -> None:
    assert '<h2>custom positional arguments<a class="headerlink" href="#prog-positional-arguments"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-prog-replacement")
def test_group_title_prefix_prog_replacement(build_outcome: str) -> None:
    assert '<h2>barfoo positional arguments<a class="headerlink" href="#bar-positional-arguments"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-custom-subcommands")
def test_group_title_prefix_custom_sub_commands(build_outcome: str, opt_grp_name: tuple[str, str]) -> None:
    grp, anchor = opt_grp_name
    assert '<h2>complex Exclusive<a class="headerlink" href="#complex-Exclusive"' in build_outcome
    assert '<h2>complex custom (f)<a class="headerlink" href="#complex-first-(f)"' in build_outcome
    msg = '<h3>complex custom positional arguments<a class="headerlink" href="#complex-first-positional-arguments"'
    assert msg in build_outcome
    msg = f'<h3>complex custom {grp}<a class="headerlink" href="#complex-first-{anchor}"'
    assert msg in build_outcome
    assert '<h2>complex custom<a class="headerlink" href="#complex-second"' in build_outcome
    msg = f'<h3>custom-2 {grp}<a class="headerlink" href="#complex-first-{anchor}"'
    assert msg in build_outcome
    msg = f'<h3>myprog custom-3 {grp}<a class="headerlink" href="#complex-second-{anchor}"'
    assert msg in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-empty-subcommands")
def test_group_title_prefix_empty_sub_commands(build_outcome: str, opt_grp_name: tuple[str, str]) -> None:
    grp, anchor = opt_grp_name
    assert '<h2>complex Exclusive<a class="headerlink" href="#complex-Exclusive"' in build_outcome
    assert '<h2>complex (f)<a class="headerlink" href="#complex-first-(f)"' in build_outcome
    msg = '<h3>complex positional arguments<a class="headerlink" href="#complex-first-positional-arguments"'
    assert msg in build_outcome
    msg = f'<h3>complex {grp}<a class="headerlink" href="#complex-first-{anchor}"'
    assert msg in build_outcome
    assert '<h2>complex<a class="headerlink" href="#complex-second"' in build_outcome
    msg = f'<h3>myprog {grp}<a class="headerlink" href="#complex-second-{anchor}"'
    assert msg in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-empty-prefixes")
def test_group_title_empty_prefixes(build_outcome: str, opt_grp_name: tuple[str, str]) -> None:
    grp, anchor = opt_grp_name
    assert '<h2>Exclusive<a class="headerlink" href="#complex-Exclusive"' in build_outcome
    assert '<h2>(f)<a class="headerlink" href="#complex-first-(f)"' in build_outcome
    assert '<h3>positional arguments<a class="headerlink" href="#complex-first-positional-arguments"' in build_outcome
    assert f'<h3>{grp}<a class="headerlink" href="#complex-first-{anchor}"' in build_outcome
    assert '<h2><a class="headerlink" href="#complex-second"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="group-title-prefix-subcommand-replacement")
def test_group_title_prefix_sub_command_replacement(build_outcome: str, opt_grp_name: tuple[str, str]) -> None:
    grp, anchor = opt_grp_name
    assert f'<h2>bar {grp}<a class="headerlink" href="#bar-{anchor}"' in build_outcome
    assert '<h2>bar Exclusive<a class="headerlink" href="#bar-Exclusive"' in build_outcome
    assert '<h2>bar baronlyfirst (f)<a class="headerlink" href="#bar-root-first-(f)"' in build_outcome
    assert '<h3>bar baronlyfirst positional arguments<a class="headerlink"' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="store-true-false")
def test_store_true_false(build_outcome: str) -> None:
    assert "False" not in build_outcome
    assert "True" not in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="lower-upper-refs")
def test_lower_upper_refs(build_outcome: str, warning: StringIO) -> None:
    assert '<p id="basic--d"><a class="reference internal" href="#basic--d" title="basic -d">' in build_outcome
    assert '<p id="basic--D"><a class="reference internal" href="#basic--D" title="basic -D">' in build_outcome
    assert not warning.getvalue()


@pytest.mark.parametrize(
    ("key", "mixed", "lower"),
    [
        pytest.param("ProgramName", "ProgramName", "_program_name", id="plain"),
        pytest.param("ProgramName -A", "ProgramName--A", "_program_name--_a", id="upper-short-option"),
        pytest.param("ProgramName -a", "ProgramName--a", "_program_name--a", id="lower-short-option"),
    ],
)
def test_make_id(key: str, mixed: str, lower: str) -> None:
    assert make_id(key) == mixed
    assert make_id_lower(key) == lower


@pytest.mark.sphinx(buildername="html", testroot="force-refs-lower")
def test_ref_cases(build_outcome: str, warning: StringIO) -> None:
    assert '<a class="reference internal" href="#_prog--_b" title="Prog -B">' in build_outcome
    assert '<a class="reference internal" href="#_prog--b" title="Prog -b">' in build_outcome
    assert not warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="help-format-specifiers")
def test_help_format_specifiers(build_outcome: str) -> None:
    assert (
        build_outcome
        == """tool - CLI interface
********************

tool does things

   tool [--n N] [--mode {a,b}] [--pct PCT] [--capital CAPITAL] [--fmt FMT] [--kind KIND]
        [--level LEVEL]
        {run} ...


tool options
============

* **"--n"** "N" - count (default: 3)

* **"--mode"** "{a,b}" - pick one of a, b (default: "a")

* **"--pct"** "PCT" - 100% of tool (default: "5")

* **"--capital"** "CAPITAL" - Default: 3

* **"--fmt"** "FMT" - format [text]

* **"--kind"** "KIND" - parsed with float


tool tuning
===========

tune tool

* **"--level"** "LEVEL" - level (default: "1")


tool run
========

tool run runs

   tool run [--target TARGET]


tool run options
----------------

* **"--target"** "TARGET" - target for tool run

run tool --help
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="subcommand-help-format")
def test_subcommand_help_format_specifiers(build_outcome: str) -> None:
    # a sub-command's help is expanded once, like argparse lists it: %(prog)s is the parent's prog, %% a percent sign
    assert (
        build_outcome
        == """tool - CLI interface
********************

   tool target {run,stop,show,lit} ...


tool positional arguments
=========================

* **"target"** - target


tool target run
===============

run tool

   tool target run


tool target stop
================

stop at 50%

   tool target stop


tool target show
================

tool target show shows

   tool target show


tool target lit
===============

see %(prog)s, 100%

   tool target lit
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="default-handling")
def test_with_default(build_outcome: str) -> None:
    assert (
        build_outcome
        == """foo - CLI interface
*******************

   foo x


foo positional arguments
========================

* **"x"** - arg (default: True)
"""
    )


@pytest.mark.sphinx(buildername="html", testroot="nested")
def test_nested_content(build_outcome: str) -> None:
    assert '<section id="basic-1---CLI-interface">' in build_outcome
    assert "<h1>basic-1 - CLI interface" in build_outcome
    assert "<h2>basic-1 opt" in build_outcome
    assert "<p>Some text inside first directive.</p>" in build_outcome
    assert '<section id="basic-2---CLI-interface">' in build_outcome
    assert "<h2>basic-2 - CLI interface" in build_outcome
    assert "<h3>basic-2 opt" in build_outcome
    assert "<p>Some text inside second directive.</p>" in build_outcome
    assert "<p>Some text after directives.</p>" in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="subparsers")
def test_subparsers(build_outcome: str) -> None:
    assert '<section id="test-options">' in build_outcome
    assert '<section id="test-subparser">' in build_outcome
    assert '<section id="test-subparser-options">' in build_outcome
    assert '<section id="test-subparser-child_two">' in build_outcome
    assert '<section id="test-subparser-child_two-options">' in build_outcome
    assert '<section id="test-subparser-child_two-child_three">' in build_outcome
    assert '<section id="test-subparser-child_two-child_three-positional-arguments">' in build_outcome
    assert '<section id="test-subparser-child_two-child_three-options">' in build_outcome
    assert '<section id="test-no_child">' in build_outcome
    assert '<section id="test-no_child-positional-arguments">' in build_outcome
    assert '<section id="test-no_child-options">' in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="subparsers-storeaction")
def test_subparsers_stoeaction(build_outcome: str) -> None:
    assert '<section id="test-options">' in build_outcome
    assert '<section id="test-subparser">' in build_outcome
    assert '<section id="test-subparser-positional-arguments">' in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="bad-module")
def test_bad_module(app: SphinxTestApp, warning: StringIO) -> None:
    app.build()
    assert "Failed to import module 'nonexistent_module'" in warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="bad-func")
def test_bad_func(app: SphinxTestApp, warning: StringIO) -> None:
    app.build()
    assert "Module 'parser' has no attribute 'nonexistent_func'" in warning.getvalue()


@pytest.mark.sphinx(buildername="text", testroot="basic")
def test_preimported_module(app: SphinxTestApp) -> None:
    parser = importlib.import_module("parser")
    try:
        app.build()
        assert "basic - CLI interface" in (Path(app.outdir) / "index.txt").read_text()
        assert importlib.import_module("parser") is parser
    finally:
        sys.modules.pop("parser", None)


@pytest.mark.sphinx(buildername="text", testroot="basic")
def test_creator_error_releases_module(app: SphinxTestApp) -> None:
    (Path(app.confdir) / "parser.py").write_text("def make():\n    raise RuntimeError('broken parser')\n")
    with pytest.raises(RuntimeError, match="broken parser"):
        app.build()
    assert "parser" not in sys.modules


@pytest.mark.sphinx(buildername="text", testroot="nargs")
def test_nargs(build_outcome: str) -> None:
    assert "pos_optional" in build_outcome
    assert "pos_zero_or_more" in build_outcome
    assert "pos_one_or_more" in build_outcome
    assert "KEY VALUE" in build_outcome
    assert "(default: " in build_outcome  # default_val is not None, should show
    assert 'default: "None"' not in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="nargs-metavar")
def test_nargs_metavar(build_outcome: str) -> None:
    assert (
        build_outcome
        == """tool - CLI interface
********************

   tool [--opt [OPT]] [--many [MANY ...]] [--two TWO TWO] [--rest ...] [--out <file>]
        [--dir path/to/dir] [--format {json,xml}]
        SRC DST


tool positional arguments
=========================

* **"SRC DST"** - copy pair


tool options
============

* **"--opt"** "[OPT]" - optional value

* **"--many"** "[MANY ...]" - zero or more

* **"--two"** "TWO TWO" - exactly two

* **"--rest"** "..." - the rest

* **"--out"** "<file>" - output

* **"--dir"** "path/to/dir" - dir

* **"--format"** "{json,xml}" - output format
"""
    )


@pytest.mark.sphinx(buildername="text", testroot="choices")
def test_choices(build_outcome: str) -> None:
    assert "output format" in build_outcome
    assert "verbosity level" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="actions")
def test_actions(build_outcome: str) -> None:
    assert "increase verbosity" in build_outcome
    assert "paths to include" in build_outcome
    assert "a required optional argument" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="tuple-metavar")
def test_tuple_metavar(build_outcome: str) -> None:
    assert '"A B"' in build_outcome or "A B" in build_outcome
    assert "select a pair" in build_outcome
    assert "default: None" not in build_outcome
    assert '"VAL"' in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="prog-subcommands")
def test_prog_subcommands(build_outcome: str) -> None:
    assert "my-tool" in build_outcome
    assert "original-name" not in build_outcome
    assert "my-tool foo" in build_outcome


@pytest.mark.sphinx(buildername="text", testroot="prog-subcommand-aliases")
def test_prog_subcommand_aliases(build_outcome: str) -> None:
    assert [line.strip() for line in build_outcome.splitlines() if line.startswith("   ") and "[-h]" in line] == [
        "python -m tool [-h] {run,r,go} ...",
        "python -m tool run [-h] {local,l} ...",
        "python -m tool run local [-h]",
    ]


@pytest.mark.sphinx(buildername="text", testroot="multiword-prog")
def test_multiword_prog(build_outcome: str) -> None:
    assert "python -m build positional arguments" in build_outcome
    assert "python -m build options" in build_outcome


@pytest.mark.sphinx(buildername="html", testroot="title-empty-groups")
def test_empty_title_groups_in_toctree(app: SphinxTestApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    app.build()
    cli_html = (Path(app.outdir) / "cli.html").read_text()
    assert '<section id="tool-options">' in cli_html
    assert "be verbose" in cli_html
