from __future__ import annotations

__lazy_modules__ = [
    "argparse",
    "collections",
    "docutils.nodes",
    "docutils.statemachine",
    "pathlib",
    "sphinx.locale",
    "sphinx.util",
    "unittest.mock",
]

import os
import re
import sys
from argparse import (
    SUPPRESS,
    Action,
    ArgumentParser,
    HelpFormatter,
    RawDescriptionHelpFormatter,
    _ArgumentGroup,  # simplint: ignore[private-import-path]  # no public type
    _StoreFalseAction,  # ruff:ignore[import-private-name]  # simplint: ignore[private-import-path]  # no public type
    _StoreTrueAction,  # ruff:ignore[import-private-name]  # simplint: ignore[private-import-path]  # no public type
    _SubParsersAction,  # ruff:ignore[import-private-name]  # simplint: ignore[private-import-path]  # no public type
)
from collections import defaultdict
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Final, cast
from unittest.mock import patch

from docutils.nodes import (
    Element,
    FixedTextElement,
    Node,
    Text,
    bullet_list,
    container,
    fully_normalize_name,
    inline,
    list_item,
    literal,
    literal_block,
    paragraph,
    reference,
    section,
    strong,
    title,
    whitespace_normalize_name,
)
from docutils.parsers.rst.directives import flag, positive_int, unchanged, unchanged_required
from docutils.statemachine import StringList
from sphinx.locale import __
from sphinx.util import ws_re
from sphinx.util.docutils import SphinxDirective
from sphinx.util.logging import getLogger

if TYPE_CHECKING:
    from argparse import Namespace
    from collections.abc import Callable, Generator, Iterator, Sequence

    from sphinx.domains.std import StandardDomain
    from sphinx.util.logging import SphinxLoggerAdapter


_LOGGER: Final[SphinxLoggerAdapter] = getLogger(__name__)


class SphinxArgparseCli(SphinxDirective):
    name = "sphinx_argparse_cli"
    has_content = True
    option_spec: ClassVar[dict[str, Callable[[str], str | int | None]]] = {
        "module": unchanged_required,
        "func": unchanged_required,
        "hook": flag,
        "prog": unchanged,
        "title": unchanged,
        "description": unchanged,
        "epilog": unchanged,
        "usage_width": positive_int,
        "usage_first": flag,
        "group_title_prefix": unchanged,
        "group_sub_title_prefix": unchanged,
        "no_default_values": unchanged,
        # :ref: only supports lower-case, so this prefixes would-be-upper-case chars with _;
        # opt-in because it breaks existing URLs.
        "force_refs_lower": flag,
    }

    def run(self) -> list[Node]:
        self.env.note_reread()  # this document needs to always be rebuilt
        if not (title_text := self.options.get("title", f"{self.parser.prog} - CLI interface").strip()):
            home_section: Element = container("")
        else:
            home_section = section("", title("", Text(title_text)), ids=[self._make_id(title_text)], names=[title_text])

        if "usage_first" in self.options:
            home_section += self._mk_usage(self.parser)

        if description := self._pre_format(self.options.get("description", self.parser.description), self.parser):
            home_section += description

        if "usage_first" not in self.options:
            home_section += self._mk_usage(self.parser)

        for group in self.parser._action_groups:  # ruff:ignore[private-member-access]  # argparse has no public list of groups
            if actions := _visible_actions(group):
                home_section += self._mk_option_group(
                    group,
                    actions,
                    self.parser,
                    prefix=self.parser.prog.split("/")[-1],
                )
        for aliases, help_msg, parser, sub_cmd in self._iter_sub_commands():
            home_section += self._mk_sub_command(aliases, help_msg, parser, sub_cmd)

        if epilog := self._pre_format(self.options.get("epilog", self.parser.epilog), self.parser):
            home_section += epilog

        if self.content:
            self.state.nested_parse(self.content, self.content_offset, home_section)

        return [home_section]

    @cached_property
    def parser(self) -> ArgumentParser:
        module_name, attr_name = self.options["module"], self.options["func"]
        try:
            module = __import__(module_name, fromlist=[attr_name])
        except ImportError as exc:
            msg = f"Failed to import module {module_name!r}"
            raise self.error(msg) from exc
        try:
            parser_creator = getattr(module, attr_name)
        except AttributeError as exc:
            del sys.modules[module_name]
            msg = f"Module {module_name!r} has no attribute {attr_name!r}"
            raise self.error(msg) from exc
        parser: ArgumentParser | None = None
        if "hook" in self.options:
            # parse_intermixed_args bypasses parse_known_args since Python 3.12, so both entry points need the hook
            with (
                patch.object(ArgumentParser, "parse_known_args", _parse_known_args_hook),
                patch.object(ArgumentParser, "parse_known_intermixed_args", _parse_known_args_hook),
            ):
                try:
                    parser_creator()
                except _HookError as hooked:
                    parser = hooked.parser
        else:
            parser = parser_creator()

        del sys.modules[module_name]
        if parser is None:
            msg = "Failed to hook argparse to get ArgumentParser"
            raise self.error(msg)

        if "prog" in self.options:
            old_prog, new_prog = parser.prog, self.options["prog"]
            parser.prog = new_prog
            _update_sub_parser_prog(parser, old_prog, new_prog)
        return parser

    @cached_property
    def _make_id(self) -> Callable[[str], str]:
        return make_id_lower if "force_refs_lower" in self.options else make_id

    def _mk_usage(self, parser: ArgumentParser) -> literal_block:
        width = self.options.get("usage_width", 100)
        with patch.object(parser, "formatter_class", lambda prog: HelpFormatter(prog, width=width)), self._no_color():
            texts = parser.format_usage()[len("usage: ") :].splitlines()
        texts = [line if at == 0 else f"{' ' * (len(parser.prog) + 1)}{line.lstrip()}" for at, line in enumerate(texts)]
        return literal_block("", Text("\n".join(texts)), classes=["sphinx-argparse-cli-wrap"])

    @staticmethod
    @contextmanager
    def _no_color() -> Generator[None, None, None]:
        # PYTHON_COLORS=1 outranks NO_COLOR in argparse, so both must be set to get plain text
        with patch.dict(os.environ, {"NO_COLOR": "1", "PYTHON_COLORS": "0"}, clear=False):
            yield

    @staticmethod
    def _pre_format(
        block: str | None, parser: ArgumentParser, *, expand_prog: bool = True
    ) -> paragraph | literal_block | None:
        if block is None or not block.strip():
            return None
        # what argparse.HelpFormatter._format_text does for descriptions and epilogs
        if expand_prog and "%(prog)" in block:
            block %= {"prog": parser.prog}
        formatter = parser.formatter_class
        if "\n" in block and isinstance(formatter, type) and issubclass(formatter, RawDescriptionHelpFormatter):
            lit = literal_block("", Text(block), classes=["sphinx-argparse-cli-wrap"])
            lit["language"] = "none"
            return lit
        para = paragraph("", Text(block))
        _protect_option_dashes(para)
        return para

    def _mk_option_group(
        self,
        group: _ArgumentGroup,
        actions: list[Action],
        parser: ArgumentParser,
        prefix: str,
        sub_cmd: str | None = None,
    ) -> section:
        prog = self.parser.prog.split("/")[-1]
        sub_title_prefix: str = self.options.get("group_sub_title_prefix")
        title_prefix = self.options.get("group_title_prefix")
        # an untitled group borrows its description as heading so its anchor stays unique
        group_title = group.title or group.description or "arguments"
        title_text = self._resolve_prefix(prog, sub_cmd, prefix, title_prefix, sub_title_prefix) + group_title
        title_ref: str = f"{prefix}{' ' if prefix else ''}{group_title}"
        ref_id = self._make_id(title_ref)
        # the text sadly needs to be prefixed, because otherwise the autosectionlabel will conflict
        group_section = section("", title("", Text(title_text)), ids=[ref_id], names=[ref_id])
        if group.title and (description := self._pre_format(group.description, parser)):
            group_section += description
        self._register_ref(ref_id, title_text, group_section)
        opt_group = bullet_list()
        for action in actions:
            opt_group += self._mk_option_line(parser, action, prefix)
        group_section += opt_group
        return group_section

    def _resolve_prefix(
        self,
        prog_name: str,
        sub_cmd: str | None,
        full_text: str,
        title_prefix: str | None,
        sub_title_prefix: str | None,
    ) -> str:
        title_text = ""
        if title_prefix is not None:
            title_prefix = title_prefix.replace("{prog}", prog_name)
            if title_prefix:
                title_text += f"{title_prefix} "
            if sub_cmd is not None:
                if sub_title_prefix is not None:
                    title_text = self._apply_sub_title(title_text, sub_title_prefix, prog_name, sub_cmd)
                else:
                    title_text += f"{sub_cmd} "
        elif sub_cmd is not None:
            if sub_title_prefix is not None:
                title_text += f"{prog_name} "
                title_text = self._apply_sub_title(title_text, sub_title_prefix, prog_name, sub_cmd)
            else:
                title_text += f"{full_text} "
        else:
            title_text += f"{full_text} "
        return title_text

    @staticmethod
    def _apply_sub_title(title_text: str, sub_title_prefix: str, prog: str, sub_cmd: str) -> str:
        if sub_title_prefix:
            sub_title_prefix = sub_title_prefix.replace("{prog}", prog).replace("{subcommand}", sub_cmd)
            title_text += f"{sub_title_prefix} "
        return title_text

    def _register_ref(
        self,
        ref_name: str,
        ref_title: str,
        node: Element,
        *,
        is_cli_option: bool = False,
    ) -> None:
        doc_name = self.env.docname
        normalize_name = whitespace_normalize_name if is_cli_option else fully_normalize_name
        if self.env.config.sphinx_argparse_cli_prefix_document:
            name = normalize_name(f"{doc_name}:{ref_name}")
        else:
            name = normalize_name(ref_name)
        if name in self._std_domain.labels:
            _LOGGER.warning(
                __("duplicate label %s, other instance in %s"),
                name,
                self.env.doc2path(self._std_domain.labels[name][0]),
                location=node,
                type="sphinx-argparse-cli",
                subtype=self.env.docname,
            )
        self._std_domain.anonlabels[name] = doc_name, ref_name
        self._std_domain.labels[name] = doc_name, ref_name, ref_title

    @cached_property
    def _std_domain(self) -> StandardDomain:
        return cast("StandardDomain", self.env.get_domain("std"))

    def _mk_option_line(self, parser: ArgumentParser, action: Action, prefix: str) -> list_item:
        line = paragraph()
        self._mk_option_flags(line, action, parser, prefix)
        help_text = _expand_help(action, parser.prog)
        extra = self._mk_help_text(line, help_text)
        if (
            "no_default_values" not in self.options
            and action.default is not None
            and action.default != SUPPRESS
            # the help as written may hold a %(default)s placeholder that expansion turned into the value
            and not any(_DEFAULT_IN_HELP.search(text) for text in (action.help or "", help_text))
            and not isinstance(action, _StoreTrueAction | _StoreFalseAction)
        ):
            line += Text(" (default: ")
            line += literal(text=_default_text(action.default))
            line += Text(")")
        item = list_item("", line, *extra, ids=[])
        _protect_option_dashes(item)
        return item

    def _mk_option_flags(self, line: paragraph, action: Action, parser: ArgumentParser, prefix: str) -> None:
        if action.option_strings:
            args_text = None
            if action.nargs != 0:
                # the formatter keeps this text in step with the usage line: nargs, choices and metavars
                formatter = parser._get_formatter()  # ruff:ignore[private-member-access]  # argparse has no public formatter accessor
                metavar = formatter._get_default_metavar_for_optional(action)  # ruff:ignore[private-member-access]  # argparse's default metavar for the usage line
                args_text = formatter._format_args(action, metavar)  # ruff:ignore[private-member-access]  # same text as the usage line
            for at, opt in enumerate(action.option_strings):
                if at:
                    line += Text(", ")
                self._mk_option_name(line, prefix, opt)
                if args_text is not None:
                    line += Text(" ")
                    line += literal(text=args_text)
        else:
            metavar = action.metavar
            self._mk_option_name(
                line, prefix, " ".join(metavar) if isinstance(metavar, tuple) else metavar or action.dest
            )

    def _mk_option_name(self, line: paragraph, prefix: str, opt: str) -> None:
        ref_id = self._make_id(f"{prefix}-{opt}")
        ref_title = f"{prefix} {opt}"
        ref = reference("", refid=ref_id, reftitle=ref_title)
        line.attributes["ids"].append(ref_id)
        ref += strong("", "", literal(text=opt))
        self._register_ref(ref_id, ref_title, ref, is_cli_option=True)
        self._std_domain.add_program_option(ws_re.sub("-", prefix), opt, self.env.docname, ref_id)
        line += ref

    def _mk_help_text(self, line: paragraph, help_text: str) -> Sequence[Node]:
        if not help_text:
            return ()
        temp = paragraph()
        self.state.nested_parse(StringList(load_help_text(help_text).split("\n")), 0, temp)
        # only a leading paragraph can share the option's line; anything else becomes a block under it
        if temp.children and isinstance(temp.children[0], paragraph):
            line += Text(" - ")
            line += temp.children[0].children
            return temp.children[1:]
        return temp.children

    def _iter_sub_commands(self) -> Iterator[tuple[list[str], str, ArgumentParser, str]]:
        if (sub_parser := _sub_parser_action(self.parser)) is not None:
            yield from self._load_sub_parsers(sub_parser, self.parser)

    def _load_sub_parsers(
        self, sub_parser: _SubParsersAction[ArgumentParser], parent: ArgumentParser, parent_cmd: str = ""
    ) -> Iterator[tuple[list[str], str, ArgumentParser, str]]:
        parser_to_args: dict[int, list[str]] = defaultdict(list)
        for key, parser in sub_parser._name_parser_map.items():  # ruff:ignore[private-member-access]  # aliases are kept only in this map
            parser_to_args[id(parser)].append(key)
        done_parser: set[int] = set()

        for name, parser in sub_parser.choices.items():
            parser_id = id(parser)
            if parser_id in done_parser:
                continue
            done_parser.add(parser_id)
            aliases = parser_to_args[id(parser)]
            aliases.remove(name)
            # help is stored in a pseudo action
            choice = next((a for a in sub_parser._choices_actions if a.dest == name), None)  # ruff:ignore[private-member-access]  # help is kept only in this list
            if choice is not None and choice.help == SUPPRESS:
                continue
            sub_cmd = f"{parent_cmd} {name}".strip()
            # argparse lists the help under the parent, so %(prog)s names the parent
            yield aliases, "" if choice is None else _expand_help(choice, parent.prog), parser, sub_cmd

            if (sub_sub_parser := _sub_parser_action(parser)) is not None:
                yield from self._load_sub_parsers(sub_sub_parser, parser, sub_cmd)

    def _mk_sub_command(self, aliases: list[str], help_msg: str, parser: ArgumentParser, sub_cmd: str) -> section:
        sub_title_prefix: str = self.options.get("group_sub_title_prefix")
        title_prefix: str = self.options.get("group_title_prefix")

        if sys.version_info >= (3, 14):  # pragma: >=3.14 cover
            # https://github.com/python/cpython/issues/139809
            # needed due to https://github.com/python/cpython/issues/139809
            parser.prog = _ANSI_COLOR_RE.sub("", parser.prog)

        root_prog = self.parser.prog.split("/")[-1]
        title_text = self._resolve_prefix(root_prog, sub_cmd, parser.prog, title_prefix, sub_title_prefix).rstrip()
        title_ref: str = parser.prog
        if aliases:
            aliases_text: str = f" ({', '.join(aliases)})"
            title_text += aliases_text
            title_ref += aliases_text
        title_text = title_text.strip()
        ref_id = self._make_id(title_ref)
        group_section = section("", title("", Text(title_text)), ids=[ref_id], names=[title_ref])
        self._register_ref(ref_id, title_ref, group_section)

        if "usage_first" in self.options:
            group_section += self._mk_usage(parser)

        # help_msg arrives expanded already, so a second pass would turn an escaped %%(prog)s into the prog
        if command_desc := (
            self._pre_format(parser.description.strip(), parser)
            if parser.description
            else self._pre_format(help_msg.strip(), parser, expand_prog=False)
        ):
            group_section += command_desc

        if "usage_first" not in self.options:
            group_section += self._mk_usage(parser)

        for group in parser._action_groups:  # ruff:ignore[private-member-access]  # argparse has no public list of groups
            if actions := _visible_actions(group):
                group_section += self._mk_option_group(group, actions, parser, prefix=parser.prog, sub_cmd=sub_cmd)
        if epilog := self._pre_format(parser.epilog, parser):
            group_section += epilog
        return group_section


def _visible_actions(group: _ArgumentGroup) -> list[Action]:
    # sub-commands get their own sections, and a heading over an empty list helps nobody
    return [
        action
        for action in group._group_actions  # ruff:ignore[private-member-access]  # argparse has no public list of group actions
        if action.help != SUPPRESS and not isinstance(action, _SubParsersAction)
    ]


def _parse_known_args_hook(
    self: ArgumentParser,
    *_args: Sequence[str] | Namespace | None,
    **_kwargs: Sequence[str] | Namespace | None,
) -> None:
    raise _HookError(self)


class _HookError(Exception):
    def __init__(self, parser: ArgumentParser) -> None:
        self.parser = parser


def _update_sub_parser_prog(parser: ArgumentParser, old_prog: str, new_prog: str) -> None:
    if (sub_action := _sub_parser_action(parser)) is None:
        return
    for sub_parser in {id(choice): choice for choice in sub_action.choices.values()}.values():
        sub_parser.prog = sub_parser.prog.replace(old_prog, new_prog, 1)
        _update_sub_parser_prog(sub_parser, old_prog, new_prog)


def make_id_lower(key: str) -> str:  # simplint: ignore[missing-from-all]  # paired tests only
    return _MAKE_ID_LOWER_PATTERN.sub(lambda match: f"_{match.group(0).lower()}", make_id(key))


def make_id(key: str) -> str:  # simplint: ignore[missing-from-all]  # paired tests only
    return "-".join(key.split()).rstrip("-")


def _protect_option_dashes(node: Element) -> None:
    # Wrap each ``--option`` in a smartquotes-exempt inline so its ``--`` survives Sphinx's en-dash transform.
    for text in list(node.findall(Text)):
        if isinstance(text.parent, (literal, FixedTextElement)):
            continue
        # A capturing group makes split() interleave the option tokens (odd indices) with the surrounding text.
        parts = _OPTION_TOKEN.split(text)
        if len(parts) == 1:
            continue
        text.parent.replace(
            text,
            [
                inline("", part, support_smartquotes=False) if index % 2 else Text(part)
                for index, part in enumerate(parts)
                if part
            ],
        )


def _default_text(default: object) -> str:
    text = str(default)
    working_dir = str(Path.cwd())
    if text == working_dir:
        return "{cwd}"
    # only a path inside the working directory is shortened; a sibling such as
    # /home/user/project2 merely starts with the same characters as /home/user/project
    prefix = working_dir if working_dir.endswith(os.sep) else working_dir + os.sep
    if text.startswith(prefix):
        return "{cwd}" + os.sep + text[len(prefix) :]
    return text


def _expand_help(action: Action, prog: str) -> str:
    # mirrors argparse.HelpFormatter._expand_help so the help reads as it does under --help
    help_text = action.help or ""
    if "%" not in help_text:
        return help_text
    params = {
        key: getattr(value, "__name__", value) for key, value in vars(action).items() if value is not SUPPRESS
    } | {"prog": prog}
    if action.choices is not None:
        params["choices"] = ", ".join(map(str, action.choices))
    return help_text % params


def load_help_text(help_text: str) -> str:  # simplint: ignore[missing-from-all]  # paired tests only
    # one pass, so a span nested in another (such as '{name}') stays inside the outer literal instead of splitting it
    return _HELP_LITERAL_SPAN.sub(r"``\g<0>``", help_text)


def _sub_parser_action(parser: ArgumentParser) -> _SubParsersAction[ArgumentParser] | None:
    # add_subparsers reuses the positional group, so the action may sit after positional arguments;
    # isinstance cannot recover the type parameter, hence the cast
    found = next((action for action in parser._actions if isinstance(action, _SubParsersAction)), None)  # ruff:ignore[private-member-access]  # argparse has no public list of actions
    return cast("_SubParsersAction[ArgumentParser] | None", found)


_MAKE_ID_LOWER_PATTERN: Final[re.Pattern[str]] = re.compile(r"[A-Z]")


_DEFAULT_IN_HELP: Final[re.Pattern[str]] = re.compile(r"\bdefaults?\b", re.IGNORECASE)


# a quote glued to a word character is an apostrophe (don't, it's), not the edge of a quoted span
_HELP_LITERAL_SPAN: Final[re.Pattern[str]] = re.compile(
    r"""
    (?<!\w)'[^']+?'(?!\w)  # shortest single-quoted span, not glued to a word
    | (?<!\w)"[^"]+?"(?!\w)  # shortest double-quoted span, not glued to a word
    | [{].+?[}]  # shortest braced span
    """,
    re.VERBOSE,
)


_OPTION_TOKEN: Final[re.Pattern[str]] = re.compile(
    r"""
    (  # the whole token, kept by split
        (?<!\w)  # not glued to a word on the left
        --[a-zA-Z0-9][\w-]*
    )
    """,
    re.VERBOSE,
)


_ANSI_COLOR_RE: Final[re.Pattern[str]] = re.compile(r"\x1b\[[0-9;]*m")


__all__ = [
    "SphinxArgparseCli",
]
