"""Insertion positions for Golden Gate's draggable favorite icons."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DockFavoritesTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_favorite_drop_position_accounts_for_source_index(self):
        source = ROOT / 'integrations/dock-favorites.js'
        script = r'''
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const url = 'data:text/javascript,' + encodeURIComponent(readFileSync(process.argv[1], 'utf8'));
const {favoriteDropPosition} = await import(url);
const centers = [10, 30, 50];
assert.equal(favoriteDropPosition(centers, 0, -1), 0);    // new first
assert.equal(favoriteDropPosition(centers, 35, -1), 2);   // new between two and three
assert.equal(favoriteDropPosition(centers, 70, -1), 3);   // new last
assert.equal(favoriteDropPosition(centers, 35, 0), 1);    // first moved after second
assert.equal(favoriteDropPosition(centers, 20, 0), 0);    // no-op over source
assert.equal(favoriteDropPosition(centers, 0, 2), 0);     // last moved first
assert.equal(favoriteDropPosition([], 42, -1), 0);        // empty favorites
'''
        result = subprocess.run(['node', '--input-type=module', '-e', script, str(source)],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
