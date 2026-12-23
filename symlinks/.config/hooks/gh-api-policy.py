#!/usr/bin/env python3
import os
import re

from shell_tokens import calls, run_policy, tokenize

FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field"}
FILE_FIELD_FLAGS = {"-F", "--field"}
METHOD_FLAGS = {"-X", "--method"}
VALUE_FLAGS = (
    FIELD_FLAGS
    | METHOD_FLAGS
    | {
        "--input",
        "-H",
        "--header",
        "--hostname",
        "-q",
        "--jq",
        "-t",
        "--template",
        "--cache",
        "-p",
        "--preview",
    }
)
SHORT_VALUE_FLAG = re.compile(r"-[fFXHqtp].+")
# Command substitution builds the query at runtime, so the hook cannot see it.
UNINSPECTABLE = re.compile(r"\$\(|`")
# A single alternation scanned left to right, so a `#` inside a string is not taken for a comment.
GRAPHQL_IGNORED = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|#[^\n]*')
GRAPHQL_WRITE = re.compile(r"\b(?:mutation|subscription)\b")
COMMAND_HINT = re.compile(r"\bgh\b")


def api_calls(tokens):
    return [args[1:] for args in calls(tokens, "gh") if args[:1] == ["api"]]


def parse(args):
    endpoint = None
    flags = []

    index = 0
    while index < len(args):
        arg = args[index]

        if arg.startswith("--") and "=" in arg:
            flags.append(tuple(arg.split("=", 1)))
        elif arg in VALUE_FLAGS:
            flags.append((arg, args[index + 1] if index + 1 < len(args) else ""))
            index += 1
        elif SHORT_VALUE_FLAG.fullmatch(arg):
            flags.append((arg[:2], arg[2:]))
        elif arg.startswith("-"):
            flags.append((arg, None))
        elif endpoint is None:
            endpoint = arg

        index += 1

    return endpoint, flags


def read_query(name, value, cwd):
    text = value.removeprefix("query=")
    if name not in FILE_FIELD_FLAGS or not text.startswith("@"):
        return text

    path = text[1:]
    if path == "-":
        raise OSError("query read from stdin")

    with open(os.path.join(cwd, path), encoding="utf-8") as handle:
        return handle.read()


def graphql_violation(args, flags, cwd):
    if any(UNINSPECTABLE.search(arg) for arg in args):
        return (
            "gh api graphql query built with command substitution cannot be inspected"
        )

    if any(name == "--input" for name, _ in flags):
        return "gh api graphql --input cannot be inspected"

    for name, value in flags:
        if name not in FIELD_FLAGS or not value.startswith("query="):
            continue

        try:
            query = read_query(name, value, cwd)
        except OSError as error:
            return f"gh api graphql query cannot be read: {error}"

        if GRAPHQL_WRITE.search(GRAPHQL_IGNORED.sub(" ", query)):
            return (
                "gh api graphql is read-only, mutations and subscriptions are blocked"
            )

    return None


def rest_violation(flags):
    names = {name for name, _ in flags}
    if "--input" in names:
        return "gh api REST calls are read-only, --input sends a request body"

    # gh keeps the last method given, like any repeated flag.
    methods = [value.upper() for name, value in flags if name in METHOD_FLAGS]
    method = methods[-1] if methods else None

    if method not in (None, "GET"):
        return (
            f"gh api REST calls are read-only, {method or 'an empty method'} is blocked"
        )

    if method is None and names & FIELD_FLAGS:
        return "gh api fields switch the request to POST, add -X GET to send them as query parameters"

    return None


def violation(command, cwd):
    try:
        tokens = tokenize(command)
    except ValueError as error:
        return f"gh api command cannot be parsed: {error}"

    for args in api_calls(tokens):
        endpoint, flags = parse(args)

        if endpoint == "graphql":
            reason = graphql_violation(args, flags, cwd)
        else:
            reason = rest_violation(flags)

        if reason:
            return reason

    return None


if __name__ == "__main__":
    run_policy(COMMAND_HINT, violation)
