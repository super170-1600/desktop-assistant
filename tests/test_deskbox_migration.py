import json
import tempfile
import unittest
from pathlib import Path

from scripts.migrate_to_deskbox import export_profile, make_profile


class DeskBoxMigrationTests(unittest.TestCase):
    def test_profile_preserves_groups_and_never_moves_originals(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            document = root / 'work.txt'
            document.write_text('original')
            shortcut = root / 'app.url'
            shortcut.write_text('[InternetShortcut]\nURL=https://example.com')
            config = {'boxes': [
                {'id': 'a', 'name': 'Work', 'apps': [{'path': str(document)}, {'path': str(shortcut)}]},
                {'id': 'b', 'name': 'Other', 'apps': [{'path': str(root / 'missing')}]}
            ], 'container_groups': [['a', 'b']]}
            source = root / 'legacy.json'
            source.write_text(json.dumps(config))
            output = root / 'preview'
            manifest = export_profile(source, output)
            settings = json.loads((output / 'data/settings.json').read_text())
            self.assertEqual(2, len(settings['widgets']))
            self.assertEqual(2, len(settings['widgetGroups'][0]['memberIds']))
            self.assertEqual(1, len(manifest['warnings']))
            self.assertEqual(1, len(manifest['links']))
            self.assertEqual('original', document.read_text())
            self.assertEqual(shortcut.read_bytes(), Path(manifest['copies'][0]['target']).read_bytes())
            self.assertEqual(source.read_bytes(), (output / 'legacy-config.json').read_bytes())
            with self.assertRaises(FileExistsError):
                export_profile(source, output)

    def test_same_names_do_not_overwrite_each_other(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = []
            for part in ('one', 'two'):
                (root / part).mkdir()
                path = root / part / 'same.txt'
                path.write_text(part)
                paths.append({'path': str(path)})
            config = {'boxes': [{'name': '../../outside', 'apps': paths}]}
            settings, manifest = make_profile(config, root / 'preview')
            targets = [Path(item['target']) for item in manifest['links']]
            self.assertEqual(2, len(set(targets)))
            self.assertTrue(all(p.is_relative_to(root / 'preview') for p in targets))
            again, _ = make_profile(config, root / 'preview')
            self.assertEqual(settings['widgets'][0]['id'], again['widgets'][0]['id'])
