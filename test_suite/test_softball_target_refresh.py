import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.softball_target_refresh import ROOT, refresh


class TargetRefreshTests(unittest.TestCase):
    def test_checkpoint_skips_completed_work_and_rejects_changed_identities(self):
        class Adapter:
            calls = 0
            def get_event_identity(self, url):
                return '42'
            def extract_event_details(self, url, driver):
                Adapter.calls += 1
                return {'Tournament-name': 'Synthetic event'}
        (ROOT / 'Tests').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / 'Tests') as directory:
            root = Path(directory)
            manifest = root / 'targets.json'
            targets = [{'provider': 'fixture', 'sourceUrl': 'https://events.example.test/42'}]
            manifest.write_text(json.dumps(targets), encoding='utf-8')
            with patch('scripts.softball_target_refresh.softball_registry', return_value={'fixture': Adapter}):
                first = refresh(manifest, root / 'job', replay=True)
                self.assertEqual(refresh(manifest, root / 'job', replay=True), first)
                self.assertEqual(Adapter.calls, 1)
                self.assertEqual(json.loads((root / 'job/status.json').read_text())['status'], 'complete')
                targets[0]['sourceUrl'] += 'changed'
                manifest.write_text(json.dumps(targets), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Cannot change identities'):
                    refresh(manifest, root / 'job', replay=True)
