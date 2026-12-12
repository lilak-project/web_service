"""scripts/rename-mcp-clients.py: dry run by default, rule files only with --rules, any user's home."""
import importlib.util, json, tempfile, unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("rename", Path(__file__).resolve().parents[2] / "scripts/rename-mcp-clients.py")
rn = importlib.util.module_from_spec(spec); spec.loader.exec_module(rn)


class Rename(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / ".claude/projects/-home-someone/memory").mkdir(parents=True)
        (self.home / ".claude.json").write_text(json.dumps(
            {"mcpServers": {"lilak-manage": {"x": 1}, "lilak-manager2": {}}, "history": ["lilak-manage"]}))
        self.mem = self.home / ".claude/projects/-home-someone/memory/m.md"
        self.mem.write_text("use mcp__lilak-spirit__add_note")
        self.rules = self.home / ".claude/CLAUDE.md"
        self.rules.write_text("lilak-manage")

    def test_dry_run_writes_nothing(self):
        rn.main(False, home=self.home)
        self.assertIn("lilak-manage", json.loads((self.home / ".claude.json").read_text())["mcpServers"])
        self.assertEqual(self.mem.read_text(), "use mcp__lilak-spirit__add_note")

    def test_apply_leaves_rules_unless_asked(self):
        rn.main(True, home=self.home)
        d = json.loads((self.home / ".claude.json").read_text())
        self.assertEqual(list(d["mcpServers"]), ["mcp-manage", "lilak-manager2"])
        self.assertEqual(d["history"], ["lilak-manage"])                    # only the keys
        self.assertEqual(self.mem.read_text(), "use mcp__mcp-spirit__add_note")   # any user's projects/*/memory
        self.assertEqual(self.rules.read_text(), "lilak-manage")
        self.assertFalse(list(self.home.glob(".*.tmp-*")))                    # the temp file was renamed away
        rn.main(True, rules=True, home=self.home)
        self.assertEqual(self.rules.read_text(), "mcp-manage")


if __name__ == "__main__":
    unittest.main()
