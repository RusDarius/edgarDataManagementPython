"""JSON merge patch (RFC 7396) for day judgment files: apply a small patch instead of rewriting a 200 KB file.

``merge_patch(target, patch)``: an object in the patch merges key by key into the target object (recursively); ``null``
deletes the key; any other value (a list, string or number) replaces it. ``changed_paths`` lists the dotted paths that
differ, for the summary line. ``apply_patch_files`` reads the judgment, applies the patches in order, writes it back
(indent 1, UTF-8) and keeps the previous file beside it once per call (``<name>.premerge.json``) unless told not to.

It does not validate page blocks, courses or capital plans: the page render (``--strict``) and ``capital-plan`` do.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Sequence


def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7396: returns the merged value (the target is not modified)."""
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    out = copy.deepcopy(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            out.pop(key, None)
        elif isinstance(value, dict):
            out[key] = merge_patch(out.get(key), value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def changed_paths(before: Any, after: Any, prefix: str = "", limit: int = 200) -> list[str]:
    """Dotted paths whose value differs (objects are walked; lists and scalars compare whole)."""
    out: list[str] = []

    def walk(a: Any, b: Any, path: str) -> None:
        if len(out) >= limit:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for k in list(a.keys()) + [k for k in b.keys() if k not in a]:
                if k not in b:
                    out.append(f"{path}{k} (deleted)")
                elif k not in a:
                    out.append(f"{path}{k} (added)")
                else:
                    walk(a[k], b[k], f"{path}{k}.")
            return
        if a != b:
            out.append(path.rstrip("."))

    walk(before, after, prefix)
    return out


def load_patch(source: str) -> Any:
    """A patch from a file path, or inline JSON text when it starts with '{'."""
    text = source.strip()
    if text.startswith("{"):
        return json.loads(text)
    return json.loads(Path(source).read_text(encoding="utf-8"))


def apply_patch_files(judgment: str | Path, patches: Sequence[str], *, out: str | Path | None = None,
                      dry_run: bool = False, backup: bool = True) -> dict[str, Any]:
    path = Path(judgment)
    before = json.loads(path.read_text(encoding="utf-8"))
    after = before
    for p in patches:
        after = merge_patch(after, load_patch(p))
    paths = changed_paths(before, after)
    target = Path(out) if out else path
    if not dry_run and paths:
        if backup and target == path:
            path.with_name(path.stem + ".premerge.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        target.write_text(json.dumps(after, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"judgment": path.as_posix(), "out": target.as_posix(), "patches": len(patches), "changed": len(paths),
            "paths": paths, "dry_run": dry_run, "bytes": len(json.dumps(after, indent=1, ensure_ascii=False).encode("utf-8"))}
