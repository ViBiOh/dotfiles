#!/usr/bin/env python3
import json
import re
import sys

from markdown_prose import prose_lines, strip_inline_code

TABLE_SEPARATOR = re.compile(r"^(?=.*\|)(?=.*-)[\s|:-]+$")
HORIZONTAL_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
LIST_BULLET = re.compile(r"^\s*(?:>\s*)*[-*+]\s+")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
URL = re.compile(r"<?https?://\S+")
PUNCTUATION_DASH = re.compile(r"[–—]|--|(?:^|\s)-(?:\s|$)")


def offending_lines(message):
    offending = []
    for _, line in prose_lines(message):
        if TABLE_SEPARATOR.match(line) or HORIZONTAL_RULE.match(line):
            continue

        prose = LIST_BULLET.sub("", line, count=1)
        prose = strip_inline_code(prose)
        prose = LINK_TARGET.sub("]", prose)
        prose = URL.sub("", prose)
        if PUNCTUATION_DASH.search(prose):
            offending.append(line.strip())

    return offending


def main():
    payload = json.load(sys.stdin)

    # stop_hook_active is ignored on purpose: a rewrite can always drop the dashes, and Claude Code caps consecutive stop hook continuations.
    offending = offending_lines(payload.get("last_assistant_message") or "")
    if not offending:
        return 0

    reason = "\n".join(
        [
            "Your reply uses dashes as punctuation (em dash, en dash, double hyphen or a spaced hyphen), which the user's instructions forbid. Send the reply again, rewritten without them. Offending lines:",
            *(f"  {line}" for line in offending),
        ]
    )
    print(json.dumps({"decision": "block", "reason": reason}))

    return 0


if __name__ == "__main__":
    sys.exit(main())
