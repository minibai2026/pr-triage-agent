"""Parse unified diffs into structured data.

The agent never executes anything from a diff. A diff is *data*: it is
parsed, scored and quoted, never run. This module is the only place that
reads raw diff text, so every consumer downstream works on typed objects.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class DiffLine:
    kind: str  # "add" | "del" | "ctx"
    text: str  # line content without the leading +/-/space marker
    old_no: int | None = None
    new_no: int | None = None


@dataclass
class Hunk:
    old_start: int
    new_start: int
    lines: list[DiffLine] = field(default_factory=list)

    @property
    def added(self) -> list[DiffLine]:
        return [ln for ln in self.lines if ln.kind == "add"]

    @property
    def removed(self) -> list[DiffLine]:
        return [ln for ln in self.lines if ln.kind == "del"]


@dataclass
class DiffFile:
    old_path: str | None
    new_path: str | None
    hunks: list[Hunk] = field(default_factory=list)
    is_binary: bool = False
    is_new: bool = False
    is_deleted: bool = False

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or "(unknown)"

    @property
    def added_lines(self) -> list[DiffLine]:
        out: list[DiffLine] = []
        for h in self.hunks:
            out.extend(h.added)
        return out

    @property
    def removed_lines(self) -> list[DiffLine]:
        out: list[DiffLine] = []
        for h in self.hunks:
            out.extend(h.removed)
        return out

    @property
    def changed_count(self) -> int:
        return len(self.added_lines) + len(self.removed_lines)


_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_FILE_RE = re.compile(r"^diff --git a/(.*) b/(.*)$")
_HEADER_PATH_RE = re.compile(r"^(?:a/|b/)?(.*)$")


def _header_path(raw_path: str) -> str | None:
    """Path from a `---`/`+++` header line: strip the a/ or b/ prefix.

    `/dev/null` means the file does not exist on that side (new/deleted).
    """
    p = raw_path.strip()
    if p == "/dev/null":
        return None
    return _HEADER_PATH_RE.match(p).group(1)


def parse_diff(text: str) -> list[DiffFile]:
    """Parse unified diff text into a list of DiffFile objects.

    Tolerant of truncated or slightly malformed diffs: unparseable hunks
    are skipped rather than crashing the run.

    Accepts both `git diff` output (with `diff --git` headers) and
    headerless unified diffs (`--- a/<path>` / `+++ b/<path>` pairs, as
    pasted into a PR description): a headerless pair starts a new file,
    so a pasted diff is never silently dropped.
    """
    files: list[DiffFile] = []
    cur: DiffFile | None = None
    hunk: Hunk | None = None
    old_no = new_no = 0

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        m = _FILE_RE.match(raw)
        if m:
            cur = DiffFile(old_path=m.group(1), new_path=m.group(2))
            files.append(cur)
            hunk = None
            i += 1
            continue
        if (raw.startswith("--- ")
                and i + 1 < len(lines)
                and lines[i + 1].startswith("+++ ")):
            # `--- <old>` / `+++ <new>` pair: a new file, unless it is the
            # header pair of the file a `diff --git` line just opened.
            # (`/dev/null` on one side means new/deleted file, so a None
            # side matches whatever the `diff --git` header said.)
            old = _header_path(raw[4:])
            new = _header_path(lines[i + 1][4:])
            if (cur is not None and not cur.hunks
                    and ((new == cur.new_path
                          and (old == cur.old_path or old is None))
                         or (old == cur.old_path
                             and (new == cur.new_path or new is None)))):
                i += 2
                continue
            cur = DiffFile(old_path=old, new_path=new,
                           is_new=(old is None), is_deleted=(new is None))
            files.append(cur)
            hunk = None
            i += 2
            continue
        if cur is None:
            # Lines before the first file header are ignored.
            i += 1
            continue
        if raw.startswith("Binary files "):
            cur.is_binary = True
            i += 1
            continue
        if raw.startswith("new file mode"):
            cur.is_new = True
            i += 1
            continue
        if raw.startswith("deleted file mode"):
            cur.is_deleted = True
            i += 1
            continue
        hm = _HUNK_RE.match(raw)
        if hm:
            hunk = Hunk(old_start=int(hm.group(1)), new_start=int(hm.group(2)))
            cur.hunks.append(hunk)
            old_no, new_no = hunk.old_start, hunk.new_start
            i += 1
            continue
        if hunk is None:
            i += 1
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            hunk.lines.append(DiffLine("add", raw[1:], new_no=new_no))
            new_no += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            hunk.lines.append(DiffLine("del", raw[1:], old_no=old_no))
            old_no += 1
        elif raw.startswith(" "):
            hunk.lines.append(
                DiffLine("ctx", raw[1:], old_no=old_no, new_no=new_no)
            )
            old_no += 1
            new_no += 1
        elif raw == "\\ No newline at end of file":
            pass
        # Anything else inside a hunk is ignored (e.g. "\ No newline").
        i += 1

    return files


def diff_stats(files: list[DiffFile]) -> dict:
    added = sum(len(f.added_lines) for f in files)
    removed = sum(len(f.removed_lines) for f in files)
    return {
        "files": len(files),
        "added": added,
        "removed": removed,
        "total": added + removed,
        "binary_files": sum(1 for f in files if f.is_binary),
    }
