import re
import shlex

SHELL_OPERATORS = set(";&|()\n")
HEREDOC = re.compile(
    r"(?<!<)<<-?(?!<)[ \t]*(['\"]?)(\w+)\1([^\n]*\n)[\s\S]*?^[ \t]*\2[ \t]*$",
    re.MULTILINE,
)


def strip_heredocs(command):
    # Bodies are data, and unbalanced quotes in them (`don't`) would break the lexer.
    return HEREDOC.sub(lambda match: f"<<{match.group(2)}{match.group(3)}", command)


def tokenize(command):
    # Unquoted newlines separate commands, so they are lexed as operators once line continuations are joined.
    lexer = shlex.shlex(
        command.replace("\\\n", " "), posix=True, punctuation_chars=";&|()\n"
    )
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True

    return list(lexer)


def is_operator(token):
    return set(token) <= SHELL_OPERATORS
