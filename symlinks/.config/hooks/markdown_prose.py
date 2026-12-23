import re

FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"(`+).+?\1")


def prose_lines(text):
    fence = None

    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1) == fence:
                fence = None

            continue

        if fence is None:
            yield number, line


def strip_inline_code(line):
    return INLINE_CODE.sub("", line)
