"""Split a large unified diff into small, independently applicable review pieces.
Hunks in the same file that are close together (or under the same enclosing function) stay together."""
import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


@dataclass
class Hunk:
    old_start: int; old_len: int; context: str; lines: list; changed: int


@dataclass
class FileDiff:
    header: list; hunks: list = field(default_factory=list)


def parse(diff: str):
    files, cur, hunk = [], None, None
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            cur = FileDiff([line]); files.append(cur); hunk = None
        elif cur is not None and hunk is None and not line.startswith("@@"):
            cur.header.append(line)
        elif m := HUNK.match(line):
            hunk = Hunk(int(m[1]), int(m[2] or 1), m[5], [line], 0); cur.hunks.append(hunk)
        elif hunk is not None:
            hunk.lines.append(line); hunk.changed += line[:1] in "+-" and not line.startswith(("+++", "---"))
    return files


def split(diff: str, max_changed=40, gap=8):
    """Returns a list of patch strings, each <= max_changed changed lines unless a single cluster is larger."""
    units = []                                  # (file, [hunks]) clusters
    for f in parse(diff):
        cluster = []
        for h in f.hunks:
            if cluster and (h.old_start - (cluster[-1].old_start + cluster[-1].old_len) > gap and h.context != cluster[-1].context):
                units.append((f, cluster)); cluster = []
            cluster.append(h)
        if cluster:
            units.append((f, cluster))
    pieces, cur, size = [], [], 0
    for f, hs in units:
        n = sum(h.changed for h in hs)
        if cur and size + n > max_changed:
            pieces.append(cur); cur, size = [], 0
        cur.append((f, hs)); size += n
    if cur:
        pieces.append(cur)
    out = []
    for piece in pieces:
        text = []
        for f, hs in piece:
            text += f.header + [l for h in hs for l in h.lines]
        out.append("\n".join(text) + "\n")
    return out
