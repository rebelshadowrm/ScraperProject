import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CliLaunchTests(unittest.TestCase):
    def test_parent_directory_launch_reaches_play365_menu_without_parent_state(self):
        self.check_launch(ROOT / 'main.py')

    def test_direct_cli_launch_reaches_play365_menu_without_parent_state(self):
        self.check_launch(ROOT / 'ui/cli.py')

    def check_launch(self, entry):
        # Exercise real configuration/menu loading, then cancel before selecting
        # a provider. Test mode keeps the resulting manifest out of live state.
        code = """
import runpy
import sys
from unittest.mock import patch
entry = sys.argv[1]
sys.argv = [entry, '--test']
with patch('builtins.input', side_effect=['2', '5', KeyboardInterrupt]):
    runpy.run_path(entry, run_name='__main__')
"""
        with tempfile.TemporaryDirectory() as parent:
            result = subprocess.run([sys.executable, '-c', code, str(entry)], cwd=parent,
                                    capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(result.returncode, 130, result.stdout + result.stderr)
            self.assertIn('Available Play365 scrapers', result.stdout)
            self.assertIn('FiveToolYouth', result.stdout)
            self.assertNotIn('locations.json not found', result.stdout + result.stderr)
            self.assertEqual(list(Path(parent).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
