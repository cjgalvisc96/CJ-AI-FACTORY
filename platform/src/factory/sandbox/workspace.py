"""Pure helpers of the sandbox: what a model may write, and how a repository is summarised."""

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

# The agent may not rewrite the checks that judge it, nor anything inside the Git directory.
PROTECTED = (".git/", ".gitea/", ".github/", ".ai-factory/")
MAX_FILE_CHARS = 12000
MAX_CONTEXT_CHARS = 60000
TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".cfg",
    ".ini",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".sh",
    "",
}
_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def safe_path(path: str) -> bool:
    candidate = PurePosixPath(path)
    if candidate.is_absolute() or ".." in candidate.parts or not candidate.parts:
        return False
    normal = candidate.as_posix()  # "./.git/x" and ".//.git/x" are still ".git/x"
    return not any(f"{normal}/".startswith(prefix) for prefix in PROTECTED)


def parse_change(text: str) -> dict[str, Any] | None:
    """A model reply is usable only as `{"summary": str, "files": [{"path", "content"}]}`."""
    match = _JSON_OBJECT.search(text)
    if not match:
        return None
    try:
        change = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    files = change.get("files") if isinstance(change, dict) else None
    if not isinstance(files, list) or not files:
        return None
    for item in files:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("path"), str)
            or not isinstance(item.get("content"), str)
        ):
            return None
        if not safe_path(item["path"]):
            return None
    return {"summary": str(change.get("summary", "")), "files": files}


def describe(root: Path) -> str:
    """The repository as prompt context: every small text file, largest budget first come."""
    parts: list[str] = []
    used = 0
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative.startswith(".git/") or path.suffix not in TEXT_SUFFIXES:
            continue
        try:
            content = path.read_text()[:MAX_FILE_CHARS]
        except UnicodeDecodeError:
            continue
        block = f"--- {relative} ---\n{content}\n"
        if used + len(block) > MAX_CONTEXT_CHARS:
            parts.append(f"--- {relative} --- (omitted, context budget reached)\n")
            continue
        parts.append(block)
        used += len(block)
    return "\n".join(parts)


def apply(root: Path, files: list[dict[str, str]]) -> list[str]:
    written = []
    for item in files:
        target = root / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["content"])
        written.append(item["path"])
    return written


def offline_change(root: Path, config: dict[str, Any], use_case: str, title: str) -> dict[str, Any]:
    """The deterministic change made when no model is available. It is real but trivial: it
    records the request where the repository says such records go, and says so."""
    list_path = config.get("offlineList")
    if isinstance(list_path, str) and safe_path(list_path) and (root / list_path).exists():
        entries = json.loads((root / list_path).read_text())
        if not any(e.get("id") == use_case for e in entries):
            entries.append({"id": use_case, "title": title})
        content, path = json.dumps(entries, indent=2) + "\n", list_path
    else:
        path = "CHANGELOG.md"
        existing = (root / path).read_text() if (root / path).exists() else "# Changelog\n"
        content = existing.rstrip("\n") + f"\n- {title} ({use_case})\n"
    return {
        "summary": f"Offline mode (no model available): recorded '{title}' in `{path}`. A human or a model-backed run must implement the behaviour.",
        "files": [{"path": path, "content": content}],
    }


def title_of(instructions: str) -> str:
    for line in instructions.splitlines():
        if line.startswith("# "):
            return line[2:].removeprefix("Spec:").strip()[:120]
    return next(
        (line.strip()[:120] for line in instructions.splitlines() if line.strip()), "change"
    )
