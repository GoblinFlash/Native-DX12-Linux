"""Exercise the dependency CLI with a small, entirely local pinned file set."""
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


class FetchReceiptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        deps = self.root / 'source' / 'deps'
        deps.mkdir(parents=True)
        self.cli = deps / 'prepare_deps.py'
        shutil.copyfile(Path(__file__).with_name(self.cli.name), self.cli)
        self.python = [sys.executable, '-I', '-B'] + ['-O'] * sys.flags.optimize
        self.input = self.root / 'input'
        self.input.write_bytes(b'local pinned data')
        self.size = self.input.stat().st_size
        self.digest = hashlib.sha256(self.input.read_bytes()).hexdigest()
        manifest = deps / 'manifest.json'
        manifest.write_text(json.dumps({'schema': 'ndx12.tree-manifest.v1',
            'files': [['data', self.size, self.digest]], 'symlinks': []}))
        source = {'name': 'sample', 'kind': 'file-set', 'manifest': manifest.name,
                  'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
                  'files': [{'path': 'data', 'url': 'local-only', 'sha256': self.digest,
                             'bytes': self.size}]}
        self.lock = deps / 'deps.lock.json'
        self.lock.write_text(json.dumps({'schema': 'ndx12.ubuntu-deps-lock.v1',
                                        'sources': [source], 'blobs': []}))
        self.cache = self.root / 'cache'
        self.receipt = self.cache / 'fetch-receipt.json'

    def cli_run(self, *args):
        return subprocess.run([*self.python, str(self.cli), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, timeout=10)

    def fetch(self, *args):
        return self.cli_run('fetch', '--cache', self.cache, *args)

    def status(self):
        return json.loads(self.receipt.read_bytes())['status']

    def seed_pass(self):
        completed = self.fetch('--file-override', self.input)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.status(), 'PASS')

    def test_bad_override_replaces_previous_pass_and_preserves_cache(self):
        self.seed_pass()
        result = self.fetch('--git-mirror', 'missing-equals')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('GIT_MIRROR_SYNTAX', result.stderr)
        self.assertEqual(self.status(), 'FAIL:GIT_MIRROR_SYNTAX')
        self.assertEqual((self.cache / 'trees/sample/data').read_bytes(), self.input.read_bytes())
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 0)
        self.seed_pass()

    def test_usage_error_only_updates_an_unambiguous_cache(self):
        self.seed_pass()
        previous = self.receipt.read_bytes()
        for args in (['--help'], ['--cache', 'cache', '--bad-option'],
                     ['--cache', self.cache, '--cache', self.root, '--bad-option']):
            with self.subTest(args=args):
                result = self.cli_run('fetch', *args)
                self.assertEqual(result.returncode, 0 if args == ['--help'] else 2)
                self.assertEqual(self.receipt.read_bytes(), previous)
        result = self.cli_run('fetch', '--cache=' + str(self.cache), '--file-override')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.status(), 'FAIL:FETCH_ARGUMENTS')

    def test_untrusted_or_unusable_targets_do_not_update_previous_cache(self):
        self.seed_pass()
        previous = self.receipt.read_bytes()
        alias = self.root / 'alias'
        alias.symlink_to(self.cache, target_is_directory=True)
        for target in ('cache', alias, self.input, self.cli.parent):
            with self.subTest(target=target):
                result = self.cli_run('fetch', '--cache', target, '--bad-option')
                self.assertEqual(result.returncode, 2)
                self.assertEqual(self.receipt.read_bytes(), previous)
        self.assertFalse((self.cli.parent / self.receipt.name).exists())

    def test_cache_below_writable_parent_is_rejected_before_creation(self):
        parent = self.root / 'shared'
        parent.mkdir()
        target = parent / 'new' / 'nested'
        for mode in (0o777, 0o770):
            with self.subTest(mode=mode):
                parent.chmod(mode)
                result = self.cli_run('fetch', '--cache', target, '--bad-option')
                self.assertEqual(result.returncode, 2)
                self.assertFalse((parent / 'new').exists())

    def test_empty_filter_still_fetches_all_sources(self):
        result = self.fetch('--only', '', '--file-override', self.input)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('sample', json.loads(self.receipt.read_bytes())['methods'])
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 0)

    def test_lock_and_selection_errors_replace_pass(self):
        self.seed_pass()
        result = self.fetch('--only', 'unknown')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.status(), 'FAIL:UNKNOWN_SOURCE')
        self.seed_pass()
        self.lock.unlink()
        result = self.fetch()
        self.assertNotEqual(result.returncode, 0)
        record = json.loads(self.receipt.read_bytes())
        self.assertEqual(record['status'], 'FAIL:FileNotFoundError')
        self.assertIsNone(record['lock_sha256'])

    def test_acquisition_failure_and_full_verification(self):
        self.seed_pass()
        lock = json.loads(self.lock.read_bytes())
        lock['sources'].append(dict(lock['sources'][0], name='second'))
        self.lock.write_text(json.dumps(lock))
        # The second source has no local override and its fixture URL refuses before network.
        result = self.fetch()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.status(), 'FAIL:URL_NOT_HTTPS:local-only')
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 1)
        self.assertEqual(self.fetch('--only', 'sample').returncode, 0)
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 1)
        self.seed_pass()
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 0)

    def test_tree_mismatch_preserves_cached_data_and_open_receipt(self):
        self.seed_pass()
        data = self.cache / 'trees/sample/data'
        data.write_bytes(b'changed')
        neighbor = self.cache / 'fetch-receipt.json.tmp'
        neighbor.write_bytes(b'keep')
        with self.receipt.open() as previous:
            result = self.fetch()
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.status(), 'FAIL:CACHE_TREE_DIFFERS:sample')
            self.assertEqual(json.load(previous)['status'], 'PASS')
        self.assertEqual(data.read_bytes(), b'changed')
        self.assertEqual(neighbor.read_bytes(), b'keep')
        self.assertEqual(self.cli_run('verify', '--cache', self.cache).returncode, 1)

    def test_interrupted_fetch_cannot_leave_previous_pass_current(self):
        self.seed_pass()
        self.lock.unlink()
        os.mkfifo(self.lock)
        process = subprocess.Popen([*self.python, str(self.cli), 'fetch',
                                    '--cache', str(self.cache)])
        try:
            # Opening the FIFO writer succeeds only after this CLI reaches load_lock().
            deadline = time.monotonic() + 5
            while True:
                try:
                    writer = os.open(self.lock, os.O_WRONLY | os.O_NONBLOCK)
                except OSError as error:
                    if error.errno != errno.ENXIO or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
                else:
                    break
            try:
                self.assertEqual(self.status(), 'IN_PROGRESS')
                fd = os.open(self.cache, os.O_DIRECTORY)
                try:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    os.close(fd)
                process.terminate()
                process.wait(timeout=5)
            finally:
                os.close(writer)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(self.status(), 'IN_PROGRESS')


if __name__ == '__main__':
    unittest.main()
