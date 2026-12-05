"""Execute literal runbook stages against disposable synthetic files only."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


DOC = Path('docs/codex-stop-validation.md')


class RunbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.ch = self.root / 'codex'
        self.ch.mkdir()
        self.run_dir = self.root / 'run'
        self.original = {'hooks.json': json.dumps({'hooks': {
            'Stop': [{'hooks': [{'type': 'command', 'command': 'true'}]}],
            'PostToolUse': [{'hooks': [{'type': 'command', 'command': 'true'}]}]
        }, 'synthetic_unknown_key': True}).encode() + b'\n',
                         'config.toml': b'# synthetic original\n'}
        for name, value in self.original.items():
            (self.ch / name).write_bytes(value)
        self.env = dict(os.environ, CH=str(self.ch), RUN=str(self.run_dir),
                        REPO=str(Path.cwd()), PY=sys.executable, CODEX='/usr/bin/true')

    def stage(self, name, fail_command=None, fail_call=1):
        text = DOC.read_text()
        # Markers surround the exact copy/paste blocks, not test-only replicas.
        match = re.search(r'<!-- stage:' + name + r' -->\s*```sh\n(.*?)\n```', text, re.S)
        self.assertIsNotNone(match, 'missing literal stage ' + name)
        assert match is not None
        env = self.env.copy()
        if fail_command:
            shim = self.root / 'bin'
            shim.mkdir(exist_ok=True)
            count = self.root / 'calls'
            count.write_text('0')
            script = shim / fail_command
            real_command = shutil.which(fail_command)
            assert real_command is not None
            script.write_text('#!/bin/sh\n'
                              'n=$(cat "$FAULT_COUNT"); n=$((n+1))\n'
                              'printf "%s" "$n" > "$FAULT_COUNT"\n'
                              '[ "$n" -ne "$FAULT_CALL" ] || exit 73\n'
                              'exec ' + shlex.quote(real_command) + ' "$@"\n')
            script.chmod(0o700)
            env.update(PATH=str(shim) + ':' + env['PATH'],
                       FAULT_COUNT=str(count), FAULT_CALL=str(fail_call))
        return subprocess.run(['/bin/sh', '-c', match[1]], env=env,
                              text=True, capture_output=True, timeout=10)

    def prepared(self):
        self.assertEqual(self.stage('preflight').returncode, 0)
        self.assertEqual(self.stage('candidate').returncode, 0)

    def assert_original(self):
        for name, value in self.original.items():
            self.assertEqual((self.ch / name).read_bytes(), value)

    def test_symlink_preflight_cannot_progress_to_install(self):
        target = self.root / 'target'
        (self.ch / 'hooks.json').rename(target)
        (self.ch / 'hooks.json').symlink_to(target)
        self.assertNotEqual(self.stage('preflight').returncode, 0)
        self.assertNotEqual(self.stage('candidate').returncode, 0)
        self.assertNotEqual(self.stage('install').returncode, 0)
        self.assertEqual(target.read_bytes(), self.original['hooks.json'])

    def test_missing_target_refuses_preflight(self):
        (self.ch / 'config.toml').unlink()
        self.assertNotEqual(self.stage('preflight').returncode, 0)
        self.assertFalse(self.run_dir.exists())
        self.assertNotEqual(self.stage('install').returncode, 0)
        self.assertEqual((self.ch / 'hooks.json').read_bytes(), self.original['hooks.json'])

    def test_failed_path_resolution_refuses_preflight(self):
        self.env['REPO'] = str(self.root / 'absent')
        self.assertNotEqual(self.stage('preflight').returncode, 0)
        self.assertFalse(self.run_dir.exists())
        self.assert_original()

    def test_failed_backup_copy_or_comparison_cannot_unlock_install(self):
        for command in ('cp', 'cmp'):
            for call in (1, 2):
                with self.subTest(command=command, call=call):
                    self.run_dir = self.root / (command + str(call))
                    self.env['RUN'] = str(self.run_dir)
                    self.assertNotEqual(self.stage('preflight', command, call).returncode, 0)
                    self.assertFalse((self.run_dir / 'preflight.ready').exists())
                    self.assertNotEqual(self.stage('candidate').returncode, 0)
                    self.assertNotEqual(self.stage('install').returncode, 0)
                    self.assert_original()

    def test_failed_install_copy_or_move_keeps_originals(self):
        self.prepared()
        for command in ('cp', 'mv'):
            with self.subTest(command=command):
                self.assertNotEqual(self.stage('install', command).returncode, 0)
                self.assert_original()
        # Rollback is valid even before installation, without a trust snapshot.
        self.assertEqual(self.stage('rollback').returncode, 0)
        self.assert_original()

    def test_restore_copy_failure_does_not_mutate_either_target(self):
        self.prepared()
        self.assertEqual(self.stage('install').returncode, 0)
        (self.ch / 'config.toml').write_bytes(b'# synthetic trust change\n')
        self.assertEqual(self.stage('snapshot').returncode, 0)
        installed = {name: (self.ch / name).read_bytes() for name in self.original}
        for call in (1, 2):
            with self.subTest(call=call):
                self.assertNotEqual(self.stage('rollback', 'cp', call).returncode, 0)
                self.assertEqual({name: (self.ch / name).read_bytes() for name in self.original},
                                 installed)
        self.assertEqual(self.stage('rollback').returncode, 0)
        self.assert_original()

    def test_restore_move_failure_stops_and_allows_exact_retry(self):
        self.prepared()
        self.assertEqual(self.stage('install').returncode, 0)
        (self.ch / 'config.toml').write_bytes(b'# synthetic trust change\n')
        self.assertEqual(self.stage('snapshot').returncode, 0)
        candidate = (self.ch / 'hooks.json').read_bytes()
        self.assertNotEqual(self.stage('rollback', 'mv', 1).returncode, 0)
        self.assertEqual((self.ch / 'hooks.json').read_bytes(), candidate)
        self.assertEqual((self.ch / 'config.toml').read_bytes(), b'# synthetic trust change\n')
        self.assertNotEqual(self.stage('rollback', 'mv', 2).returncode, 0)
        self.assertEqual((self.ch / 'hooks.json').read_bytes(), self.original['hooks.json'])
        self.assertEqual((self.ch / 'config.toml').read_bytes(), b'# synthetic trust change\n')
        for name, backup in (('hooks.json', 'hooks.before.json'),
                             ('config.toml', 'config.before.toml')):
            self.assertEqual((self.run_dir / backup).read_bytes(), self.original[name])
        self.assertEqual(self.stage('rollback').returncode, 0)
        self.assert_original()

    def test_failed_trust_snapshot_requires_manual_recovery(self):
        self.prepared()
        self.assertEqual(self.stage('install').returncode, 0)
        (self.ch / 'config.toml').write_bytes(b'# synthetic trust change\n')
        self.assertNotEqual(self.stage('snapshot', 'cp').returncode, 0)
        self.assertFalse((self.run_dir / 'review.ready').exists())
        candidate = (self.ch / 'hooks.json').read_bytes()
        self.assertNotEqual(self.stage('rollback').returncode, 0)
        self.assertEqual((self.ch / 'hooks.json').read_bytes(), candidate)
        self.assertEqual((self.ch / 'config.toml').read_bytes(), b'# synthetic trust change\n')

    def test_concurrent_config_change_refuses_both_restores(self):
        self.prepared()
        self.assertEqual(self.stage('install').returncode, 0)
        self.assertEqual(self.stage('snapshot').returncode, 0)
        (self.ch / 'config.toml').write_bytes(b'# unrelated later edit\n')
        candidate = (self.ch / 'hooks.json').read_bytes()
        self.assertNotEqual(self.stage('rollback').returncode, 0)
        self.assertEqual((self.ch / 'hooks.json').read_bytes(), candidate)
        self.assertEqual((self.ch / 'config.toml').read_bytes(), b'# unrelated later edit\n')

    def test_success_preserves_existing_handlers_and_restores_exact_bytes(self):
        self.prepared()
        before = json.loads(self.original['hooks.json'])
        candidate = json.loads((self.run_dir / 'hooks.candidate.json').read_text())
        appended = candidate['hooks']['Stop'].pop()
        self.assertEqual(candidate, before)
        self.assertEqual(appended['hooks'][0]['timeout'], 5)
        self.assertEqual(self.stage('install').returncode, 0)
        self.assertEqual(self.stage('rollback').returncode, 0)
        self.assert_original()


if __name__ == '__main__':
    unittest.main()
