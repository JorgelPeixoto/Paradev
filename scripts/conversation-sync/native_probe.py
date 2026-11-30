"""Verify native import using an isolated Codex home, without running a model."""
import json
import os
import select
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path


class Rpc:
    def __init__(self, binary, home):
        env = dict(os.environ, CODEX_HOME=str(home), CLAUDE_CONFIG_DIR=str(home.parent/'claude'))
        env.pop('ELECTRON_RUN_AS_NODE', None)
        self.process = subprocess.Popen([binary, 'app-server'], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, bufsize=1, env=env)
        self.counter = 0
        self.notifications = []
        self.buffer = b''
        self.call('initialize', {'clientInfo': {'name': 'peixoto_sync_probe', 'version': '0.1'},
                                'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized'})

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + '\n')
        self.process.stdin.flush()

    def call(self, method, params, timeout=20):
        self.counter += 1
        identity = self.counter
        self.send({'id': identity, 'method': method, 'params': params})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            while b'\n' not in self.buffer:
                if not select.select([self.process.stdout], [], [], max(0, deadline-time.monotonic()))[0]:
                    raise TimeoutError(method)
                chunk=os.read(self.process.stdout.fileno(),65536)
                if not chunk:raise EOFError(method)
                self.buffer+=chunk
            line,self.buffer=self.buffer.split(b'\n',1)
            value = json.loads(line)
            if value.get('id') == identity:
                if 'error' in value:
                    raise RuntimeError(value['error'])
                return value.get('result')
            self.notifications.append(value)
        raise TimeoutError(method)

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def main():
    binary = str(Path.home()/'.local/bin/codex')
    with tempfile.TemporaryDirectory(prefix='peixoto-native-sync-') as temporary:
        root = Path(temporary)
        home = root/'codex';home.mkdir(mode=0o700)
        project = root/'project';project.mkdir()
        session = str(uuid.uuid4())
        previous = None
        rows = []
        for role, text in [('user', 'Teste isolado de união: FAROL-314.'), ('assistant', 'Registro de origem preservado: FAROL-314.')]:
            identity = str(uuid.uuid4())
            message = {'role': role, 'content': text if role=='user' else [{'type':'text','text':text}]}
            if role=='assistant':message.update({'id':'msg_'+identity,'model':'external-history','type':'message','stop_reason':'end_turn','usage':{'input_tokens':0,'output_tokens':0}})
            rows.append({'type':role,'uuid':identity,'parentUuid':previous,'sessionId':session,'cwd':str(project),'timestamp':'2026-11-30T12:00:00Z','message':message,'isSidechain':False,'userType':'external'})
            previous=identity
        claude_project=Path.home()/'.claude/projects'/('peixoto-isolated-probe-'+session);claude_project.mkdir(mode=0o700,parents=True)
        transcript=claude_project/(session+'.jsonl')
        transcript.write_text('\n'.join(json.dumps(row,ensure_ascii=False) for row in rows)+'\n')
        rpc=Rpc(binary,home)
        try:
            result=rpc.call('externalAgentConfig/import', {'migrationItems':[{'cwd':str(project),'description':'Teste isolado Peixoto','itemType':'SESSIONS','details':{'sessions':[{'cwd':str(project),'path':str(transcript),'title':'Teste isolado Peixoto'}]}}], 'migrationSource':'claude','providerId':'peixoto-sync-probe','source':'peixoto-sync'})
            print('Import request accepted:', bool(result.get('importId')))
            deadline=time.monotonic()+15
            threads=[]
            while time.monotonic()<deadline:
                threads=rpc.call('thread/list', {'limit':10}).get('data',[])
                if threads:break
                time.sleep(.1)
            print('Native threads created:',len(threads))
            if not threads:
                print('Import diagnostics:', json.dumps([n for n in rpc.notifications if 'import' in n.get('method','').lower()],ensure_ascii=False)[-4500:])
                raise RuntimeError('Native importer produced no visible thread')
            thread=threads[0]
            response=rpc.call('thread/read',{'threadId':thread['id'],'includeTurns':True})
            found='FAROL-314' in json.dumps(response,ensure_ascii=False)
            print('Full transcript visible through native thread/read:', found)
            if not found:raise RuntimeError('Native history not visible')
            extra_id=str(uuid.uuid4())
            with transcript.open('a') as output:
                output.write(json.dumps({'type':'user','uuid':extra_id,'parentUuid':previous,'sessionId':session,'cwd':str(project),'timestamp':'2026-11-30T12:00:02Z','message':{'role':'user','content':'NOVA-MENSAGEM-628'},'isSidechain':False,'userType':'external'})+'\n')
            rpc.call('externalAgentConfig/import', {'migrationItems':[{'cwd':str(project),'description':'Teste incremental','itemType':'SESSIONS','details':{'sessions':[{'cwd':str(project),'path':str(transcript),'title':'Teste isolado Peixoto'}]}}], 'migrationSource':'claude','providerId':'peixoto-sync-probe','source':'peixoto-sync'})
            deadline=time.monotonic()+5
            updated=False
            while time.monotonic()<deadline:
                listed=rpc.call('thread/list',{'limit':10}).get('data',[])
                for row in listed:
                    view=rpc.call('thread/read',{'threadId':row['id'],'includeTurns':True})
                    updated|='NOVA-MENSAGEM-628' in json.dumps(view,ensure_ascii=False)
                if updated:break
                time.sleep(.1)
            print('Incremental update visible:',updated,'Thread count:',len(listed))
            # An actual target message must survive a subsequent source import exactly once.
            import sqlite3
            connection=sqlite3.connect(home/'state_5.sqlite')
            rollout=Path(connection.execute('select rollout_path from threads where id=?',(thread['id'],)).fetchone()[0])
            own={'timestamp':'2026-11-30T12:00:03Z','type':'response_item','payload':{'type':'message','id':'own-probe-message','role':'user','content':[{'type':'input_text','text':'MENSAGEM-NATIVA-901'}]}}
            with rollout.open('a') as out:
                for event in [{'timestamp':own['timestamp'],'type':'event_msg','payload':{'type':'task_started','turn_id':'native-probe-turn','model_context_window':100000}}, {'timestamp':own['timestamp'],'type':'event_msg','payload':{'type':'user_message','message':'MENSAGEM-NATIVA-901','images':[],'local_images':[],'text_elements':[]}},own,{'timestamp':own['timestamp'],'type':'event_msg','payload':{'type':'task_complete','turn_id':'native-probe-turn','last_agent_message':None}}]:out.write(json.dumps(event)+'\n')
            before=rpc.call('thread/read',{'threadId':thread['id'],'includeTurns':True})
            print('Own message visible before reimport:', 'MENSAGEM-NATIVA-901' in json.dumps(before))
            with transcript.open('a') as out:out.write(json.dumps({'type':'user','uuid':str(uuid.uuid4()),'parentUuid':extra_id,'sessionId':session,'cwd':str(project),'timestamp':'2026-11-30T12:00:03Z','message':{'role':'user','content':'MENSAGEM-NATIVA-901'},'isSidechain':False,'userType':'external'})+'\n')
            rpc.call('externalAgentConfig/import', {'migrationItems':[{'cwd':str(project),'description':'Teste de preservação','itemType':'SESSIONS','details':{'sessions':[{'cwd':str(project),'path':str(transcript),'title':'Teste isolado Peixoto'}]}}], 'migrationSource':'claude','providerId':'peixoto-sync-probe','source':'peixoto-sync'})
            time.sleep(1)
            view=rpc.call('thread/read',{'threadId':thread['id'],'includeTurns':True})
            native=[i for t in view['thread']['turns'] for i in t['items'] if 'MENSAGEM-NATIVA-901' in json.dumps(i)]
            print('Own target message occurrences after reimport:',len(native)); print('Own target IDs:', [i.get('id') for i in native]); print('Original native record preserved:', 'own-probe-message' in rollout.read_text()); print('Completed import jobs:', len([n for n in rpc.notifications if n.get('method','').endswith('/completed')]));print('Last job result:',json.dumps([n for n in rpc.notifications if n.get('method','').endswith('/completed')][-1].get('params',{})))

            rpc.call('thread/resume',{'threadId':thread['id']})
            rpc.call('thread/inject_items',{'threadId':thread['id'],'items':[{'type':'message','id':'sync-native-probe','role':'user','content':[{'type':'input_text','text':'INJETADA-432'}]}]})
            check=rpc.call('thread/read',{'threadId':thread['id'],'includeTurns':True})
            print('Injected message visible:', 'INJETADA-432' in json.dumps(check))
            print('Injected message persisted:', 'INJETADA-432' in rollout.read_text())

            from worker import replace_codex
            replacement=replace_codex(rpc,{'cwd':str(project),'canonicalPath':str(transcript),'canonicalClaudeId':session,'codexThreadId':thread['id'],'title':'Teste isolado atualizado'},'probe-rotation',4)
            updated_view=rpc.call('thread/read',{'threadId':replacement,'includeTurns':True})
            print('Verified replacement distinct from original:',replacement!=thread['id'])
            print('Replacement includes own original message:', 'MENSAGEM-NATIVA-901' in json.dumps(updated_view))
            print('Original transcript still exists:',rollout.exists())


        finally:
            rpc.close()
            shutil.rmtree(claude_project)


if __name__=='__main__':main()
