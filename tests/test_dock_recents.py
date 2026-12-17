"""Behavioral tests for the merged dock's recent-app row."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DockRecentAppsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_recent_apps_exclude_favorites_and_running_and_keep_three(self):
        source = ROOT / 'integrations/dock-recent-apps.js'
        script = r'''
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const url = 'data:text/javascript,' + encodeURIComponent(readFileSync(process.argv[1], 'utf8'));
const {recentDockApps} = await import(url);
const apps = new Map(['a','b','c','d','e'].map(id => [id, {get_id: () => id}]));
const result = recentDockApps(['b','a','c','d','e','b'], new Set(['a']), new Set(['c']),
    id => apps.get(id));
assert.deepEqual(result.map(app => app.get_id()), ['b','d','e']);
assert.deepEqual(recentDockApps(['x'], new Set(), new Set(), id => apps.get(id)), []);
'''
        result = subprocess.run(['node', '--input-type=module', '-e', script, str(source)],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
