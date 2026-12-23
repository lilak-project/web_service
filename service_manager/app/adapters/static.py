"""`mode: static` — nothing runs: the portal serves the files itself (routers/webpages.py)."""
from __future__ import annotations

from typing import Optional

from .base import Adapter


class StaticAdapter(Adapter):
    mode = "static"

    def status(self, name: str, manifest: dict) -> dict:
        return {"running": True, "port": None, "url": None, "static": True}

    def start(self, name: str, manifest: dict) -> dict:
        return self.status(name, manifest)

    def stop(self, name: str, manifest: dict) -> dict:
        return {"stopped": False, "reason": "static service (nothing runs)"}

    def target_base(self, name: str, manifest: dict) -> Optional[str]:
        return None
