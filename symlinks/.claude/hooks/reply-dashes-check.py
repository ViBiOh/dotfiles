#!/usr/bin/env python3
import json
import re
import sys

FENCE = re.compile(r"^\s*(```|~~~)")
TABLE_SEPARATOR = re.compile(r"^(?=.*\|)(?=.*-)[\s|:-]+$")
HORIZONTAL_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
LIST_BULLET = re.compile(r"^\s*(?:>\s*)*[-*+]\s+")
INLINE_CODE = re.compile(r"(`+).+?\1")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
URL = re.compile(r"<?https?://\S+")
PUNCTUATION_DASH = re.compile(r"[–—]|--|(?:^|\s)-(?:\s|$)")


def prose_lines(message):
    fence = None
    for line in message.splitlines():
        marker = FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1) == fence:
                fence = None

            continue

        if fence or TABLE_SEPARATOR.match(line) or HORIZONTAL_RULE.match(line):
            continue

        yield line


def offending_lines(message):
    offending = []
    for line in prose_lines(message):
        prose = LIST_BULLET.sub("", line, count=1)
        prose = INLINE_CODE.sub("", prose)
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
