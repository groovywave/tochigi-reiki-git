"""Verify version comparisons that require multiple corpus commits."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import build_web


class HistoryTest(unittest.TestCase):
    def test_modification_move_and_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out = root / "out"

            def git(*args):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

            git("init")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            old = root / "laws/jorei/sample.md"
            new = root / "laws/kisoku/sample.md"
            old.parent.mkdir(parents=True)
            new.parent.mkdir(parents=True)
            header = "---\nid: sample\ntitle: 例規\nsource_url: https://pref.tochigi.g-reiki.net/\n---\n\n"
            old.write_text(header + "### 第1条\n旧税率\n", encoding="utf-8")
            git("add", "laws")
            git("commit", "-m", "start")
            old.rename(new)
            new.write_text(header + "### 第1条\n新税率\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-m", "move and edit")
            new.unlink()
            git("add", "-A")
            git("commit", "-m", "remove")
            with patch.object(build_web, "ROOT", root), patch.object(build_web, "OUT", out):
                index = build_web.history()
            self.assertEqual(index, [{"id": "sample", "path": "laws/kisoku/sample.md", "revisions": 3}])
            versions = json.loads((out / "history/sample.json").read_text(encoding="utf-8"))
            self.assertEqual(versions[0]["rows"], [[1, 1, ["### 第1条", "新税率"], []]])
            self.assertEqual(versions[1]["rows"], [[2, 2, ["旧税率"], ["新税率"]]])
            self.assertEqual(versions[2]["rows"], [[1, 1, [], ["### 第1条", "旧税率"]]])
