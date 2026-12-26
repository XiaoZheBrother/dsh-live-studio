"""One Codex app-server and one recoverable conversation per locally owned task."""
import os
import atexit
import json
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path


def windows_desktop_codex():
    """A scheduled Windows process does not inherit the desktop app's PATH."""
    if os.name != 'nt':
        return None
    shell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    query = ('[Console]::OutputEncoding=[Text.Encoding]::UTF8; '
             '(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation')
    try:
        result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', query],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                encoding='utf-8-sig', check=True, timeout=15,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None
    executable = Path(result.stdout.strip()) / 'app/resources/codex.exe'
    return str(executable) if executable.is_absolute() and executable.is_file() else None


def codex_executable():
    command = shutil.which('codex.exe' if os.name == 'nt' else 'codex') or windows_desktop_codex()
    if not command:
        raise RuntimeError('Codex CLI unavailable. Install Codex for this account or add it to PATH.')
    return command


def enable_task_memory(config, home, subject, source):
    """Only a trusted local caller can opt into the installed workbench bridge."""
    home = Path(home).resolve()
    module = Path(__file__).resolve()
    packages = module.parents[2]
    modules = packages.parent if packages.name == '@xiaozhebrother' else packages
    bridge = packages / 'dsh-bilibili-dafeiyu/lib/publication-memory-mcp.mjs'
    db = home / 'feiyu-runtime/character.sqlite3'
    if not isinstance(subject,str) or not isinstance(source,str):
        raise RuntimeError('A specific publication receipt is required.')
    work = subject.partition('-work-')[2]
    if not ((re.fullmatch(r'bilibili-work-BV[A-Za-z0-9]{10}',subject) and source in {
            'bilibili:catalog:'+work, 'bilibili:publication:'+work+':0',
            'bilibili:public:'+work, 'bilibili:creator-status:'+work})
            or (re.fullmatch(r'douyin-work-[1-9][0-9]{0,18}',subject)
                and source == 'douyin:publication:'+work)):
        raise RuntimeError('Publication subject and receipt must refer to the same work.')
    node = shutil.which('node.exe' if os.name == 'nt' else 'node')
    if (not node or modules.name != 'node_modules' or modules.parent.parent != home / 'profiles'
            or module != packages / 'dsh-live-studio/backend/terra_task_session.py'
            or not bridge.is_file() or bridge.resolve() != bridge
            or not db.is_file() or db.resolve() != db):
        raise RuntimeError('Task memory needs Node and a matching installed workbench profile.')
    servers = config['mcp_servers']
    name = 'feiyu_memory'
    while name in servers:
        name += '_local'
    tools = ['feiyu_character_note', 'feiyu_experience_recall']
    servers[name] = {
        'enabled': True, 'command': node, 'args': [str(bridge), str(home), subject, source],
        'enabled_tools': tools, 'tools': {key: {'approval_mode': 'approve'} for key in tools},
        'startup_timeout_sec': 20, 'tool_timeout_sec': 60,
    }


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
    def __init__(self, directory, key, checkpoint, web_search=False, *, memory_home=None, publication_source=None):
        self.directory = str(Path(directory).resolve())
        self.checkpoint = Path(checkpoint)
        self.key = key
        self.events = queue.Queue()
        self.seq = 0
        self.proc = subprocess.Popen([codex_executable(), 'app-server'], cwd=self.directory,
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
            memory_scope = None
            if memory_home is not None or publication_source is not None:
                if not memory_home or web_search:
                    raise RuntimeError('Publication memory requires a local profile and no web search.')
                enable_task_memory(params['config'], memory_home, key, publication_source)
                memory_scope = [str(Path(memory_home).resolve()), publication_source]
            if saved.get('key') == key and saved.get('memory_home') == memory_scope:
                result = self.rpc('thread/resume', dict(params,threadId=saved['thread']))
            else:
                result = self.rpc('thread/start', params)
            self.thread = result['thread']['id']
            tmp = self.checkpoint.with_suffix('.tmp')
            state = dict(key=key, thread=self.thread)
            if memory_scope:
                state['memory_home'] = memory_scope
            tmp.write_text(json.dumps(state), 'utf8')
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
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Terra app-server timed out')
        try:
            msg = self.events.get(timeout=remaining)
        except queue.Empty:
            raise TimeoutError('Terra app-server timed out') from None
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
