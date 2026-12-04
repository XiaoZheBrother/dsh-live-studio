"""One Codex app-server and one recoverable conversation per locally owned task."""
import os
import atexit
import json
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path


def observation_config(effective, web_search):
    # Leave transports and their credentials in the host. Merge just the enabled
    # flag by literal server name; a quoted dotted override creates a new server.
    servers = effective.get('mcp_servers') or {}
    return {
        'mcp_servers': {name: {'enabled': False} for name in servers},
        'features.apps': False, 'features.plugins': False,
        'features.shell_tool': False, 'features.unified_exec': False,
        'features.multi_agent': False, 'features.multi_agent_v2': False,
        'features.computer_use': False,
        'web_search': 'live' if web_search else 'disabled',
    }


class TerraTask:
    def __init__(self, directory, key, checkpoint, web_search=False):
        self.directory = str(Path(directory).resolve())
        self.checkpoint = Path(checkpoint)
        self.key = key
        self.events = queue.Queue()
        self.seq = 0
        self.proc = subprocess.Popen([shutil.which('codex') if os.name != 'nt' else shutil.which('codex.exe'), 'app-server'], cwd=self.directory,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding='utf-8', text=True, bufsize=1)
        atexit.register(self.close)
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.rpc('initialize', {'clientInfo': {'name':'dafeiyu','version':'1'}})
            self.send({'method':'initialized'})
            saved = json.loads(self.checkpoint.read_text('utf8')) if self.checkpoint.exists() else {}
            effective=self.rpc('config/read', {'includeLayers':False,'cwd':self.directory})['config']
            params = dict(config=observation_config(effective, web_search),
                          model='gpt-6.1-terra', cwd=self.directory,
                          sandbox='read-only', approvalPolicy='never')
            if saved.get('key') == key:
                result = self.rpc('thread/resume', dict(params,threadId=saved['thread']))
            else:
                result = self.rpc('thread/start', params)
            self.thread = result['thread']['id']
            tmp = self.checkpoint.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(key=key, thread=self.thread)), 'utf8')
            tmp.replace(self.checkpoint)
        except BaseException:
            self.close()
            raise

    def close(self):
        atexit.unregister(self.close)
        if self.proc.poll() is None:
            try:self.proc.stdin.close()
            except OSError:pass
            try: self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill();self.proc.wait(timeout=5)

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.events.put(json.loads(line))
        finally:
            self.events.put(None)

    def send(self, msg):
        self.proc.stdin.write(json.dumps(msg)+'\n')
        self.proc.stdin.flush()

    def event(self, deadline):
        msg=self.events.get(timeout=max(.01,deadline-time.monotonic()))
        if msg is None: raise RuntimeError('Terra app-server disconnected')
        if 'method' in msg and 'id' in msg:
            self.send({'id':msg['id'],'error':{'code':-32601,'message':'Local task has no interactive client tools'}})
        return msg

    def rpc(self, method, params):
        self.seq += 1
        self.send(dict(id=self.seq, method=method, params=params))
        deadline=time.monotonic()+90
        while True:
            msg=self.event(deadline)
            if msg.get('id') == self.seq and 'method' not in msg:
                if 'error' in msg: raise RuntimeError(msg['error'])
                return msg['result']

    def decide(self, text, paths):
        inputs=[dict(type='text', text=text, text_elements=[])]
        inputs.extend(dict(type='localImage', path=str(p)) for p in paths)
        turn=self.rpc('turn/start', dict(threadId=self.thread,input=inputs,effort='low'))['turn']['id']
        self.last_tokens=None
        answer=''
        deadline=time.monotonic()+180
        while True:
            msg=self.event(deadline)
            p=msg.get('params',{})
            if p.get('threadId') != self.thread: continue
            if msg.get('method')=='thread/tokenUsage/updated' and p.get('turnId')==turn:
                self.last_tokens=p['tokenUsage']['last']['totalTokens']
            if msg.get('method')=='item/completed' and p.get('turnId')==turn:
                item=p['item']
                if item['type']=='agentMessage': answer=item['text']
            if msg.get('method')=='turn/completed' and p['turn']['id']==turn:
                if p['turn']['status']!='completed' or not answer: raise RuntimeError(p['turn'].get('error') or 'No decision returned')
                return answer
