#!/usr/bin/env python3
import re
import shlex
import subprocess

from shell_tokens import calls, run_policy, tokenize

# Allowlist, so a mutating subcommand missing from it is blocked rather than let through.
READ_ONLY_SUBCOMMANDS = {
    "annotate",
    "blame",
    "cat-file",
    "check-attr",
    "check-ignore",
    "check-mailmap",
    "check-ref-format",
    "cherry",
    "count-objects",
    "describe",
    "diff",
    "diff-files",
    "diff-index",
    "diff-tree",
    "fetch",
    "for-each-ref",
    "grep",
    "help",
    "log",
    "ls-files",
    "ls-remote",
    "ls-tree",
    "merge-base",
    "name-rev",
    "range-diff",
    "rev-list",
    "rev-parse",
    "shortlog",
    "show",
    "show-branch",
    "show-ref",
    "status",
    "var",
    "verify-commit",
    "verify-tag",
    "version",
    "whatchanged",
}

FLAG = "flag"
VALUE = "value"
# Optional short values must be attached (`-n5`), a separate token is a positional.
ATTACHED = "attached"

GLOBAL_VALUE_FLAGS = {
    "-C",
    "-c",
    "--attr-source",
    "--config-env",
    "--git-dir",
    "--namespace",
    "--super-prefix",
    "--work-tree",
}

# Allowlists, so abbreviated long options (`--del`) and unknown flags are blocked.
BRANCH_FLAGS = {
    "-a": FLAG,
    "-i": FLAG,
    "-l": FLAG,
    "-r": FLAG,
    "-v": FLAG,
    "--abbrev": FLAG,
    "--all": FLAG,
    "--color": FLAG,
    "--column": FLAG,
    "--contains": FLAG,
    "--format": VALUE,
    "--ignore-case": FLAG,
    "--list": FLAG,
    "--merged": FLAG,
    "--no-abbrev": FLAG,
    "--no-color": FLAG,
    "--no-column": FLAG,
    "--no-contains": FLAG,
    "--no-merged": FLAG,
    "--omit-empty": FLAG,
    "--points-at": VALUE,
    "--remotes": FLAG,
    "--show-current": FLAG,
    "--sort": VALUE,
    "--verbose": FLAG,
}
# Without one of these, a positional is the name of a branch to create.
BRANCH_LIST_FLAGS = {
    "-l",
    "--list",
    "--contains",
    "--no-contains",
    "--merged",
    "--no-merged",
    "--points-at",
}

CONFIG_READ_ACTIONS = {
    "-l",
    "--list",
    "--get",
    "--get-all",
    "--get-color",
    "--get-colorbool",
    "--get-regexp",
    "--get-urlmatch",
}
CONFIG_FLAGS = dict.fromkeys(CONFIG_READ_ACTIONS, FLAG) | {
    "-f": VALUE,
    "-z": FLAG,
    "--all": FLAG,
    "--blob": VALUE,
    "--bool": FLAG,
    "--bool-or-int": FLAG,
    "--bool-or-str": FLAG,
    "--default": VALUE,
    "--expiry-date": FLAG,
    "--file": VALUE,
    "--fixed-value": FLAG,
    "--global": FLAG,
    "--includes": FLAG,
    "--int": FLAG,
    "--local": FLAG,
    "--name-only": FLAG,
    "--no-includes": FLAG,
    "--no-type": FLAG,
    "--null": FLAG,
    "--path": FLAG,
    "--regexp": FLAG,
    "--show-names": FLAG,
    "--show-origin": FLAG,
    "--show-scope": FLAG,
    "--system": FLAG,
    "--type": VALUE,
    "--url": VALUE,
    "--value": VALUE,
    "--worktree": FLAG,
}

REFLOG_WRITE_SUBCOMMANDS = {"delete", "drop", "expire"}

REMOTE_FLAGS = {
    "-n": FLAG,
    "-v": FLAG,
    "--all": FLAG,
    "--push": FLAG,
    "--verbose": FLAG,
}

SYMBOLIC_REF_FLAGS = {
    "-q": FLAG,
    "--no-recurse": FLAG,
    "--quiet": FLAG,
    "--recurse": FLAG,
    "--short": FLAG,
}

TAG_FLAGS = {
    "-i": FLAG,
    "-l": FLAG,
    "-n": ATTACHED,
    "-v": FLAG,
    "--color": FLAG,
    "--column": FLAG,
    "--contains": FLAG,
    "--format": VALUE,
    "--ignore-case": FLAG,
    "--list": FLAG,
    "--merged": FLAG,
    "--no-color": FLAG,
    "--no-column": FLAG,
    "--no-contains": FLAG,
    "--no-merged": FLAG,
    "--omit-empty": FLAG,
    "--points-at": VALUE,
    "--sort": VALUE,
    "--verify": FLAG,
}
# Without one of these, a positional is the name of a tag to create.
TAG_READ_FLAGS = {
    "-l",
    "-n",
    "-v",
    "--contains",
    "--list",
    "--merged",
    "--no-contains",
    "--no-merged",
    "--points-at",
    "--verify",
}

COMMAND_HINT = re.compile(r"\bgit\b")
MAX_ALIAS_DEPTH = 10


class UnknownFlagError(Exception):
    pass


def parse(args, spec):
    flags = set()
    positionals = []

    index = 0
    while index < len(args):
        arg = args[index]
        index += 1

        if arg == "--":
            positionals.extend(args[index:])
            break

        if arg.startswith("--"):
            name, has_value, _ = arg.partition("=")
            kind = spec.get(name)
            if kind is None:
                raise UnknownFlagError(name)

            if kind == VALUE and not has_value:
                index += 1

            flags.add(name)
        elif arg.startswith("-") and arg != "-":
            for position in range(1, len(arg)):
                name = f"-{arg[position]}"
                kind = spec.get(name)
                if kind is None:
                    raise UnknownFlagError(name)

                flags.add(name)

                if kind == VALUE and position == len(arg) - 1:
                    index += 1

                if kind in (VALUE, ATTACHED):
                    break
        else:
            positionals.append(arg)

    return flags, positionals


def branch_allowed(args):
    flags, positionals = parse(args, BRANCH_FLAGS)

    return not positionals or bool(flags & BRANCH_LIST_FLAGS)


def config_allowed(args):
    flags, positionals = parse(args, CONFIG_FLAGS)

    if positionals[:1] in (["get"], ["list"]):
        return True

    # A single `section.key` is a read, a dotless word is a subcommand such as `edit` or `unset`.
    single_key = len(positionals) == 1 and "." in positionals[0]

    return bool(flags & CONFIG_READ_ACTIONS) or not positionals or single_key


def reflog_allowed(args):
    return not args or args[0] not in REFLOG_WRITE_SUBCOMMANDS


def remote_allowed(args):
    _, positionals = parse(args, REMOTE_FLAGS)

    return not positionals or positionals[0] in ("get-url", "show")


def stash_allowed(args):
    return bool(args) and args[0] in ("list", "show")


def submodule_allowed(args):
    subcommand = next((arg for arg in args if not arg.startswith("-")), None)

    return subcommand in (None, "status", "summary")


def symbolic_ref_allowed(args):
    _, positionals = parse(args, SYMBOLIC_REF_FLAGS)

    return len(positionals) <= 1


def tag_allowed(args):
    flags, positionals = parse(args, TAG_FLAGS)

    return not positionals or bool(flags & TAG_READ_FLAGS)


def worktree_allowed(args):
    return bool(args) and args[0] == "list"


RULES = {
    "branch": (
        branch_allowed,
        "list (no name, or --list, --contains, --merged, --points-at) or --show-current",
    ),
    "config": (config_allowed, "list, get, --get*, --list, or a single key"),
    "reflog": (reflog_allowed, "show, exists or a ref"),
    "remote": (remote_allowed, "no subcommand, show or get-url"),
    "stash": (stash_allowed, "list or show"),
    "submodule": (submodule_allowed, "status or summary"),
    "symbolic-ref": (symbolic_ref_allowed, "a single ref to read"),
    "tag": (
        tag_allowed,
        "list (no name, or --list, -n, --contains, --merged, --points-at) or --verify",
    ),
    "worktree": (worktree_allowed, "list"),
}


def split_subcommand(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if not arg.startswith("-"):
            return args[:index], arg, args[index + 1 :]

        if arg in GLOBAL_VALUE_FLAGS:
            index += 1

        index += 1

    return args, None, []


def lookup_alias(global_args, name, cwd):
    # Global args are kept so `-C` and inline `-c alias.<name>=` resolve like git would.
    result = subprocess.run(
        ["git", *global_args, "config", "--get", f"alias.{name}"],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    if result.returncode != 0:
        return None

    return result.stdout.strip()


def alias_violation(global_args, name, rest, cwd, depth):
    try:
        alias = lookup_alias(global_args, name, cwd)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"git {name} cannot be checked for an alias: {error}"

    if alias is None:
        return f"git {name} is not known to be read-only"

    if depth >= MAX_ALIAS_DEPTH:
        return f"git alias {name} expands too deeply to be inspected"

    if alias.startswith("!"):
        reason = violation(f"{alias[1:]} {shlex.join(rest)}", cwd, depth + 1)
    else:
        try:
            expansion = shlex.split(alias)
        except ValueError as error:
            return f"git alias {name} cannot be parsed: {error}"

        reason = call_violation([*global_args, *expansion, *rest], cwd, depth + 1)

    if reason:
        return f"git alias {name}: {reason}"

    return None


def call_violation(args, cwd, depth):
    global_args, subcommand, rest = split_subcommand(args)
    if subcommand is None or subcommand in READ_ONLY_SUBCOMMANDS:
        return None

    if subcommand not in RULES:
        return alias_violation(global_args, subcommand, rest, cwd, depth)

    rule, hint = RULES[subcommand]

    try:
        allowed = rule(rest)
    except UnknownFlagError as error:
        return f"git {subcommand} {error} is not known to be read-only, allowed forms: {hint}"

    if not allowed:
        return f"git {subcommand} is read-only, allowed forms: {hint}"

    return None


def violation(command, cwd, depth=0):
    try:
        tokens = tokenize(command)
    except ValueError as error:
        return f"git command cannot be parsed: {error}"

    for args in calls(tokens, "git"):
        reason = call_violation(args, cwd, depth)
        if reason:
            return reason

    return None


if __name__ == "__main__":
    run_policy(COMMAND_HINT, violation)
