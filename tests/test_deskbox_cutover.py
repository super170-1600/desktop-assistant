import tempfile
import unittest
from pathlib import Path
from scripts.deskbox_cutover import apply, read, rollback, plan


class CutoverTests(unittest.TestCase):
    def test_real_move_and_rollback_preserve_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, target = root / 'source', root / 'files/target'
            source.mkdir()
            (source / 'important.txt').write_text('important')
            journal = root / 'journal.json'
            apply({'moves': [{'source': str(source), 'target': str(target)}]}, journal)
            self.assertFalse(source.exists())
            self.assertEqual('important', (target / 'important.txt').read_text())
            rollback(journal)
            self.assertFalse(target.exists())
            self.assertEqual('important', (source / 'important.txt').read_text())

    def test_failure_rolls_back_prior_moves_without_overwriting(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b, dest = root / 'a.txt', root / 'b.txt', root / 'dest'
            dest.mkdir()
            a.write_text('a')
            b.write_text('b')
            (dest / 'b.txt').write_text('existing')
            journal = root / 'journal.json'
            with self.assertRaises(FileExistsError):
                apply({'moves': [{'source': str(p), 'target': str(dest / p.name)} for p in (a, b)]}, journal)
            self.assertEqual('a', a.read_text())
            self.assertEqual('b', b.read_text())
            self.assertEqual('existing', (dest / 'b.txt').read_text())
            self.assertEqual('rolled_back', read(journal)['status'])

    def test_identical_shortcuts_archived_but_documents_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apps = []
            for subdir in ['a', 'b']:
                folder = root / subdir
                folder.mkdir()
                for name in ['same.url', 'same.txt']:
                    path = folder / name
                    path.write_text('same')
                    apps.append({'path': str(path)})
            result = plan({'boxes': [{'name': 'box', 'apps': apps}]},
                          {'widgets': [{'name': 'box'}]}, root / 'storage', root / 'backup',
                          [root / 'a', root / 'b'], root / 'workspace')
            self.assertEqual(4, len(result['moves']))
            self.assertEqual(1, sum(m['archive'] for m in result['moves']))
            self.assertEqual(3, len(result['widgets'][0]['items']))
