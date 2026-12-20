"""Check tracked and proposed Markdown against the repository publication policy."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ROOT = {"README.md", "AGENTS.md", "CONTRIBUTING.md", "SECURITY.md", "LICENSE.md"}


def violations(root=ROOT):
    result = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.md"],
                            cwd=root, capture_output=True, check=True)
    paths = set(result.stdout.decode("utf-8").split("\0")) - {""}
    return sorted(p for p in paths if (root / p).exists() and p not in PUBLIC_ROOT
                  and not p.startswith((".agents/skills/", "test_suite/", ".github/ISSUE_TEMPLATE/"))
                  and p != ".github/pull_request_template.md")


if __name__ == "__main__":
    invalid = violations()
    for path in invalid:
        print("Internal Markdown must move to ignored docs/internal/: " + path)
    print("Public documentation policy: " + ("failed" if invalid else "passed"))
    raise SystemExit(bool(invalid))
