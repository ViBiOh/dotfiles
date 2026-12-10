#!/usr/bin/env python3
import json
import os
import re
import shlex
import sys

SHELL_OPERATORS = set(";&|()\n")
FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field"}
FILE_FIELD_FLAGS = {"-F", "--field"}
WRITE_FLAGS = FIELD_FLAGS | {"-X", "--method", "--input"}
VALUE_FLAGS = WRITE_FLAGS | {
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
SHORT_VALUE_FLAG = re.compile(r"-[fFXHqtp].+")
# Command substitution and heredocs build the query at runtime, so the hook cannot see it.
UNINSPECTABLE = re.compile(r"\$\(|`|<<")
# A single alternation scanned left to right, so a `#` inside a string is not taken for a comment.
GRAPHQL_IGNORED = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|#[^\n]*')
GRAPHQL_WRITE = re.compile(r"\b(?:mutation|subscription)\b")


def tokenize(command):
    # Unquoted newlines separate commands, so they are lexed as operators once line continuations are joined.
    lexer = shlex.shlex(command.replace("\\\n", " "), posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True

    return list(lexer)


def gh_api_calls(tokens):
    calls = []
    current = None

    for index, token in enumerate(tokens):
        if set(token) <= SHELL_OPERATORS:
            current = None
        elif current is not None:
            current.append(token)
        elif token == "api" and index > 0 and os.path.basename(tokens[index - 1]) == "gh":
            current = []
            calls.append(current)

    return calls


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


def graphql_violation(command, flags, cwd):
    if UNINSPECTABLE.search(command):
        return "gh api graphql query built with command substitution or heredoc cannot be inspected"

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
            return "gh api graphql is read-only, mutations and subscriptions are blocked"

    return None


def violation(command, cwd):
    try:
        tokens = tokenize(command)
    except ValueError as error:
        return f"gh api command cannot be parsed: {error}"

    for args in gh_api_calls(tokens):
        endpoint, flags = parse(args)

        if endpoint == "graphql":
            reason = graphql_violation(command, flags, cwd)
            if reason:
                return reason

            continue

        writes = sorted({name for name, _ in flags if name in WRITE_FLAGS})
        if writes:
            return f"gh api REST calls are read-only, remove {', '.join(writes)}"

    return None


def main():
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")

    if "api" not in command:
        return

    reason = violation(command, payload.get("cwd", os.getcwd()))
    if reason:
        print(f"Blocked: {reason}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
