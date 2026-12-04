import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from terra_task_session import TerraTask


class SessionBoundary(unittest.TestCase):
    def exercise(self, directory, saved=None, fail=False):
        checkpoint = Path(directory) / 'thread.json'
        if saved:
            checkpoint.write_text(json.dumps(saved), encoding='utf8')
        calls = {}
        def rpc(instance, method, params):
            calls[method] = params
            if method == 'config/read':
                return {'config': {'mcp_servers': {'my.server': {
                    'command': 'private-path', 'env': {'EXAMPLE': 'private-value'}}}}}
            if method.startswith('thread/'):
                if fail:
                    raise RuntimeError('thread unavailable')
                return {'thread': {'id': 'test-thread'}}
            return {}
        proc = MagicMock()
        proc.poll.return_value = None
        with patch('terra_task_session.subprocess.Popen', return_value=proc), \
             patch('terra_task_session.threading.Thread.start'), patch.object(TerraTask, 'rpc', rpc):
            if fail:
                with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                    TerraTask(directory, 'match-1', checkpoint)
            else:
                task = TerraTask(directory, 'match-1', checkpoint)
                task.close()
        proc.stdin.close.assert_called_once()
        proc.wait.assert_called_once()
        return checkpoint, calls

    def test_start_and_resume_keep_tools_isolated_without_copying_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            path, first = self.exercise(directory)
            _, second = self.exercise(directory, json.loads(path.read_text('utf8')))
            for options in (first['thread/start'], second['thread/resume']):
                self.assertEqual(options['sandbox'], 'read-only')
                self.assertEqual(options['approvalPolicy'], 'never')
                config = options['config']
                self.assertEqual(config['mcp_servers'], {'my.server': {'enabled': False}})
                self.assertNotIn('private-value', json.dumps(config))
                self.assertFalse(config['features.plugins'])
                self.assertFalse(config['features.apps'])
                self.assertEqual(config['web_search'], 'disabled')
            self.assertEqual(second['thread/resume']['threadId'], 'test-thread')

    def test_failed_resume_reaps_child_and_preserves_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            saved = {'key': 'match-1', 'thread': 'previous'}
            path, _ = self.exercise(directory, saved, fail=True)
            self.assertEqual(json.loads(path.read_text('utf8')), saved)


if __name__ == '__main__':
    unittest.main()
