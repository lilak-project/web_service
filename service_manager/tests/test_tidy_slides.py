"""Portal tidy: slide files a note keeps but cannot show (pptx, odp) become one notice a project.
Run: .venv/bin/python tests/test_tidy_slides.py"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("PORTAL_DATA_ROOT", tempfile.mkdtemp(prefix="tidy-slides-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import tidy   # noqa: E402


class R:
    def __init__(self, code, js): self.status_code, self._j = code, js
    def json(self): return self._j


class C:
    def __init__(self, files): self.files = files
    async def get(self, url):
        assert url == "/pp/note/note/api/files/slides", url
        return R(200, {"files": self.files})


assert asyncio.run(tidy._slides(C([]), "note")) == []
out = asyncio.run(tidy._slides(C([{"note": "n1", "name": "talk.pptx"}, {"note": "", "name": "old.odp"}]), "note"))
assert len(out) == 1 and out[0]["target"] == "note" and out[0]["title"].endswith("2개"), out
assert "- files/old.odp\n- n1/talk.pptx" in out[0]["body"], out[0]["body"]
# The same files in another order: the same candidate (asked once).
again = asyncio.run(tidy._slides(C([{"note": "", "name": "old.odp"}, {"note": "n1", "name": "talk.pptx"}]), "note"))
assert again[0]["id"] == out[0]["id"]
print("tidy slides ok")
