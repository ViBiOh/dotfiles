import json
import os
import re
import shlex
import sys

SHELL_OPERATORS = set(";&|()\n")
HEREDOC = re.compile(
    r"(?<!<)<<-?(?!<)[ \t]*(['\"]?)(\w+)\1([^\n]*\n)[\s\S]*?^[ \t]*\2[ \t]*$",
    re.MULTILINE,
)
REDIRECTION_START = re.compile(r"[<>]")
# `&` is lexed as an operator, so `2>&1` arrives as `2>`, `&` and `1`.
BARE_REDIRECTION = re.compile(r">>?|<<<|<<-?|<")


def strip_heredocs(command):
    # Bodies are data, and unbalanced quotes in them (`don't`) would break the lexer.
    return HEREDOC.sub(lambda match: f"<<{match.group(2)}{match.group(3)}", command)


def is_operator(token):
    return bool(token) and set(token) <= SHELL_OPERATORS


def drop_redirections(tokens):
    kept = []
    target_pending = False

    for token in tokens:
        if target_pending and not is_operator(token):
            target_pending = False
            continue

        redirection = REDIRECTION_START.search(token)
        if redirection is None:
            kept.append(token)
            target_pending = False
            continue

        # Bash reads the word glued before `>` as a file descriptor only when it is all digits.
        word = token[: redirection.start()]
        if word and not word.isdigit():
            kept.append(word)

        # A bare operator (`>`, `2>`) takes its target from the next token.
        operator = token[redirection.start() :]
        target_pending = BARE_REDIRECTION.fullmatch(operator) is not None

    return kept


def tokenize(command):
    # Unquoted newlines separate commands, so they are lexed as operators once line continuations are joined.
    lexer = shlex.shlex(
        strip_heredocs(command).replace("\\\n", " "),
        posix=True,
        punctuation_chars=";&|()\n",
    )
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True

    return drop_redirections(lexer)


def calls(tokens, program):
    found = []
    current = None

    for token in tokens:
        if is_operator(token):
            current = None
        elif current is not None:
            current.append(token)
        elif os.path.basename(token) == program:
            current = []
            found.append(current)

    return found


def run_policy(hint, violation):
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")

    if not hint.search(command):
        return

    reason = violation(command, payload.get("cwd", os.getcwd()))
    if reason:
        print(f"Blocked: {reason}", file=sys.stderr)
        sys.exit(2)
