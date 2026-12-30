"""Canonical input shared by the relay (scripts/codex_session_relay.py) and the queue controls. In app/: the portal must start whatever `scripts` is on its path."""
import json
import re
from pathlib import Path


def prompt_for(mid, text, attachments=None):
    body = re.sub(r"^@codex(?:\s+|$)", "", text, count=1, flags=re.I)
    lines = [f"포털 System #{mid}"]
    for file in attachments or ():
        name = str(file.get("name") or "파일")[:200]
        mime = str(file.get("type") or "").lower()
        image = mime.startswith("image/") or Path(name).suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".avif", ".heic",
        }
        kind = "이미지" if image else "파일"
        lines.append(f"[첨부 {kind}] {json.dumps(name, ensure_ascii=False)}")
    if body or not attachments:
        lines.append(body)
    return "\n".join(lines)
