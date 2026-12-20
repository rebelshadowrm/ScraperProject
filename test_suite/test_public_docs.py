import subprocess
import tempfile
import unittest
from pathlib import Path
from scripts.check_public_docs import violations


class DocumentationPolicyTests(unittest.TestCase):
    def test_tracked_internal_notes_require_removal_not_just_ignore_rules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for name in ("README.md", "PLAN.md", "docs/internal/old.md", ".agents/skills/example/SKILL.md", "test_suite/README.md"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("example", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            (root / ".gitignore").write_text("/docs/\n", encoding="utf-8")
            self.assertEqual(violations(root), ["PLAN.md", "docs/internal/old.md"])
            (root / "PLAN.md").rename(root / "docs/internal/PLAN.md")
            (root / "docs/internal/old.md").unlink()
            self.assertEqual(violations(root), [])


if __name__ == "__main__":
    unittest.main()
