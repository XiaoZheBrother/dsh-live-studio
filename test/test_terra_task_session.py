import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from terra_task_session import TerraTask


class SessionBoundary(unittest.TestCase):
    def exercise(self, directory, saved=None, fail=False, task_key='match-1', **options):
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
        with patch('terra_task_session.codex_executable',return_value='codex'), \
             patch('terra_task_session.subprocess.Popen', return_value=proc), \
             patch('terra_task_session.threading.Thread.start'), patch.object(TerraTask, 'rpc', rpc):
            if fail:
                with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                    TerraTask(directory, 'match-1', checkpoint)
            else:
                task = TerraTask(directory, task_key, checkpoint, **options)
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

    def test_installed_memory_is_explicit_scoped_and_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve()
            packages=home/'profiles/web/node_modules'
            module=packages/'dsh-live-studio/backend/terra_task_session.py'
            bridge=packages/'dsh-bilibili-dafeiyu/lib/publication-memory-mcp.mjs'
            subject='douyin-work-123'
            source='douyin:publication:123'
            scoped=dict(task_key=subject,publication_source=source)
            db=home/'feiyu-runtime/character.sqlite3'
            for path in (module,bridge,db):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.touch()
            with patch('terra_task_session.__file__',str(module)), patch('terra_task_session.shutil.which',return_value='node'):
                _,plain=self.exercise(tmp,task_key=subject)
                self.assertNotIn('feiyu_memory',plain['thread/start']['config']['mcp_servers'])
                path,first=self.exercise(tmp,memory_home=home,**scoped)
                _,again=self.exercise(tmp,json.loads(path.read_text('utf8')),memory_home=home,**scoped)
                for options in (first['thread/start'],again['thread/resume']):
                    servers=options['config']['mcp_servers']
                    self.assertEqual(servers['my.server'],{'enabled':False})
                    cfg=servers['feiyu_memory']
                    self.assertEqual(cfg['args'],[str(bridge),str(home),subject,source])
                    self.assertEqual(set(cfg['enabled_tools']),{'feiyu_character_note','feiyu_experience_recall'})
                _,isolated=self.exercise(tmp,task_key=subject)
                self.assertIn('thread/start',isolated)
                self.assertNotIn('feiyu_memory',isolated['thread/start']['config']['mcp_servers'])
                with self.assertRaises(RuntimeError):
                    self.exercise(tmp,memory_home=home.parent,**scoped)
                with self.assertRaises(RuntimeError):
                    self.exercise(tmp,memory_home=home,task_key=subject,publication_source='douyin:publication:456')
                with self.assertRaises(RuntimeError):
                    self.exercise(tmp,memory_home=home)
                with self.assertRaises(RuntimeError):
                    self.exercise(tmp,memory_home=home,web_search=True,**scoped)
                db.unlink()
                with self.assertRaises(RuntimeError):
                    self.exercise(tmp,memory_home=home,**scoped)

    def test_missing_cli_is_diagnosed_before_launch(self):
        with tempfile.TemporaryDirectory() as directory, \
              patch('terra_task_session.shutil.which',return_value=None), \
              patch('terra_task_session.windows_desktop_codex',return_value=None), \
              patch('terra_task_session.subprocess.Popen') as child:
            with self.assertRaisesRegex(RuntimeError,'Codex'):
                TerraTask(directory,'test',Path(directory)/'thread.json')
            child.assert_not_called()

    def test_failed_resume_reaps_child_and_preserves_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            saved = {'key': 'match-1', 'thread': 'previous'}
            path, _ = self.exercise(directory, saved, fail=True)
            self.assertEqual(json.loads(path.read_text('utf8')), saved)


if __name__ == '__main__':
    unittest.main()
