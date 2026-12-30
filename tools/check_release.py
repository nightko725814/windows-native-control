"""Validate release metadata only. Never read machine-local task data."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
version = (root / "VERSION").read_text(encoding="utf-8").rstrip("\n")
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-r[0-9]+)?", version):
    raise SystemExit("Invalid version")
note = root / "releases" / f"{version}.md"
if note.is_symlink() or not note.is_file():
    raise SystemExit("Missing public release note")
body = note.read_text(encoding="utf-8")
for title in ["本版变化", "优势", "验证结果", "需要持续改进的地方", "安装与升级"]:
    if "## " + title not in body.splitlines():
        raise SystemExit("Required heading missing: " + title)
if not body.startswith("# Native Control " + version + " "):
    raise SystemExit("Version mismatch")
if re.search(r"(?i)(?:\b[a-z]:[\\/]|file:/{2}|/users/|/home/|\.jsonl\b|!\[|gh[pousr]_|github_pat_|sk-[\w-]{16,}|[\w.+-]+@[\w.-]+\.[a-z]{2,})", body):
    raise SystemExit("Review for non-public data")
print("Release note structure checked:", version)
