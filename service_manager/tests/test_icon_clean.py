"""Letter icons (`txt:AB`) survive the icon cleaning every save goes through."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.registry import clean_icon  # noqa: E402

assert [clean_icon(x) for x in ["txt:vg", "TXT:a-b", "txt:", "Baby", "txt:abcde", None, "x<y"]] == \
    ["txt:VG", "txt:AB", "", "baby", "txt:ABCD", "", "xy"]
print("icon clean ok")
