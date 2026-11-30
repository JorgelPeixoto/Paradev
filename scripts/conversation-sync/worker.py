"""Local, model-free sync. Native histories update only while their apps are closed."""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path
from history import read_claude, read_codex
from native_probe import Rpc
from peixoto import Peixoto
from publish import NAMESPACE, STATE, private_json


def running(name):
    processes=subprocess.check_output(['/bin/ps','-axo','comm='],text=True)
    executables={Path(line.strip()).name for line in processes.splitlines() if line.strip()}
    return name in executables


def digest(messages):
    return hashlib.sha256(json.dumps(messages,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def extend(old, incoming):
    known={m['id']:m for m in old}
    additions=[]
    for message in incoming:
        previous=known.get(message['id'])
        if previous:
            if any(previous[k]!=message[k] for k in ('role','text')):
                raise ValueError('Uma mensagem de origem mudou; atualização suspensa para preservar o histórico')
            continue
        known[message['id']]=message;additions.append(message)
    return old+sorted(additions,key=lambda m:(m['at'],m['id']))


def append_claude(group,messages):
    path=Path(group['canonicalPath']); present=set();parent=None
    for line in path.read_text().splitlines():
        row=json.loads(line)
        if row.get('uuid'):parent=row['uuid']
        if row.get('peixotoSync'):present.add(row['peixotoSync']['sourceId'])
        elif row.get('uuid'):present.add('claude:'+group['canonicalClaudeId']+':'+row['uuid'])
    rows=[]
    from datetime import datetime,timezone
    for message in messages:
        if message['id'] in present:continue
        identity=str(uuid.uuid5(NAMESPACE,message['id']))
        content={'role':message['role'],'content':[{'type':'text','text':message['text'] or '[Anexo preservado na conversa original]'}]}
        if message['role']=='assistant':content.update(id='msg_'+identity,type='message',model='historico-importado',stop_reason='end_turn',usage={'input_tokens':0,'output_tokens':0})
        rows.append({'type':message['role'],'uuid':identity,'parentUuid':parent,'sessionId':group['canonicalClaudeId'],'cwd':group['cwd'],'timestamp':datetime.fromtimestamp(message['at']/1000,timezone.utc).isoformat(),'message':content,'isSidechain':False,'userType':'external','version':'2.1.231','peixotoSync':{'sourceId':message['id'],'origin':message['origin']}})
        parent=identity
    if rows:
        backup=STATE/'backups'/f"{group['canonicalClaudeId']}-{time.time_ns()}.jsonl"
        backup.parent.mkdir(mode=0o700,parents=True,exist_ok=True);shutil.copy2(path,backup);backup.chmod(0o600)
        # Never replace the transcript: native IDs and native tool records remain intact.
        with path.open('a') as out:
            out.write(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows));out.flush();os.fsync(out.fileno())
    return len(rows)


def rollout(identity):
    db=sqlite3.connect('file:'+str(Path.home()/'.codex/state_5.sqlite')+'?mode=ro',uri=True)
    try:
        row=db.execute('select rollout_path from threads where id=?',(identity,)).fetchone()
        return Path(row[0]) if row else None
    finally:db.close()


def pins(ledger):
    if running('Claude'):return 'aguardando o Claude fechar'
    path=Path.home()/'Library/Application Support/Claude/claude_desktop_config.json'
    config=json.loads(path.read_text());prefs=config['preferences']['epitaxyPrefs']
    target=[g['claudeDesktopId'] for g in ledger['groups'].values()]
    original=ledger.get('originalClaudePins',[])
    kept=[p for p in prefs.get('starred-local-code-sessions',[]) if p not in original and p not in target]
    if prefs.get('starred-local-code-sessions')!=target+kept:
        backup=STATE/'backups'/f'claude-config-{time.time_ns()}.json';backup.parent.mkdir(parents=True,mode=0o700,exist_ok=True);shutil.copy2(path,backup);backup.chmod(0o600)
        prefs['starred-local-code-sessions']=target+kept
        private_json(path,config)
    return 'fixadas'


def snapshot_for_codex(group,version):
    identity=str(uuid.uuid5(NAMESPACE,'codex-snapshot:'+group['canonicalClaudeId']+':'+version))
    original=Path(group['canonicalPath']);snapshot=original.parent/(identity+'.jsonl')
    if not snapshot.exists():
        rows=[]
        for line in original.read_text().splitlines():
            row=json.loads(line);row['sessionId']=identity;rows.append(row)
        with snapshot.open('x') as out:
            snapshot.chmod(0o600);out.write(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    return snapshot


def replace_codex(rpc,group,version,count):
    snapshot=snapshot_for_codex(group,version)
    result=rpc.call('externalAgentConfig/import',{'migrationItems':[{'cwd':group['cwd'],'description':'Histórico unificado atualizado','itemType':'SESSIONS','details':{'sessions':[{'cwd':group['cwd'],'path':str(snapshot),'title':group['title']}]}}],'migrationSource':'claude','providerId':'peixoto-conversation-sync','source':'peixoto-sync'})
    deadline=time.monotonic()+60;import_id=result.get('importId')
    while not any(n.get('method','').endswith('/completed') and n.get('params',{}).get('importId')==import_id for n in rpc.notifications):
        if time.monotonic()>deadline:raise TimeoutError('A importação ainda está em andamento')
        rpc.call('thread/list',{'limit':100});time.sleep(.1)
    # Import history identifies the actual resulting thread, including retry after interruption.
    candidates=rpc.call('thread/list',{'limit':100}).get('data',[])
    candidates=[r for r in candidates if r.get('cwd')==group['cwd'] and r['id']!=group['codexThreadId'] and r['id']not in group.get('previousCodexIds',[])]
    for candidate in candidates:
        view=rpc.call('thread/read',{'threadId':candidate['id'],'includeTurns':True})
        messages=[i for t in view['thread'].get('turns',[]) for i in t.get('items',[]) if i.get('type')in ('userMessage','agentMessage')]
        if len(messages)!=count+1:continue
        rpc.call('thread/name/set',{'threadId':candidate['id'],'name':group['title']})
        return candidate['id']
    raise RuntimeError('A cópia atualizada não foi confirmada; a anterior continua preservada')


def codex_pins(rpc,ledger):
    sections=rpc.call('threadSection/list',{}).get('data',[])
    section=next(s['id'] for s in sections if s['name']=='Pinned')
    original=ledger.get('originalCodexPins',[])
    current=[g['codexThreadId'] for g in ledger['groups'].values()]
    retired=original+[identity for g in ledger['groups'].values() for identity in g.get('previousCodexIds',[])]
    if ledger.get('codexPinsApplied')==current:return
    for identity in retired:
        if identity not in current:
            rpc.call('thread/section/move',{'threadId':identity,'sectionId':None})
    for identity in current:rpc.call('thread/section/move',{'threadId':identity,'sectionId':section})
    ledger['codexPinsApplied']=current


def once():
    ledger_path=STATE/'ledger.json';ledger=json.loads(ledger_path.read_text())
    native_closed={'claude':not running('Claude'),'codex':not running('ChatGPT') and not running('Codex')}
    statuses={};rpc=None
    try:api=Peixoto();sessions=api.call('listSessions',{'limit':200})
    except Exception:api=None;sessions=[]
    try:
        for key,group in ledger['groups'].items():
            try:
                archive_path=Path(group['sourceArchive']);archive=json.loads(archive_path.read_text());incoming=[]
                for source in group['sources']:
                    origin=source['origin']
                    if origin in native_closed and native_closed[origin]:
                        path=(rollout(source['id']) or Path(source['path'])) if origin=='codex' else Path(source['path'])
                        if path.exists():incoming.extend((read_codex if origin=='codex' else read_claude)(path,source['id']))
                if native_closed['claude']:incoming.extend(read_claude(group['canonicalPath'],group['canonicalClaudeId'],skip_imports=True))
                if native_closed['codex']:
                    path=rollout(group['codexThreadId'])
                    if path:incoming.extend(read_codex(path,group['codexThreadId'],skip_imports=True))
                workspace=group.get('peixotoWorkspaceId')
                busy=any(s.get('scopeId')==workspace and s.get('live') and s['status'] not in ('idle','dead') for s in sessions)
                if api and workspace and not busy:incoming.extend(api.messages(workspace))
                old=archive['messages'];messages=extend(old,incoming);version=digest(messages)
                if len(messages)!=len(old):
                    archive['messages']=messages;archive['status']='canonical';private_json(archive_path,archive)
                if native_closed['claude'] and not running('Claude'):
                    append_claude(group,messages);group['claudeVersion']=version
                if native_closed['codex'] and not running('ChatGPT') and not running('Codex') and group.get('claudeVersion')==version and group.get('codexVersion')!=version:
                    if not rpc:rpc=Rpc(str(Path.home()/'.local/bin/codex'),Path.home()/'.codex')
                    replacement=replace_codex(rpc,group,version,len(messages))
                    group.setdefault('previousCodexIds',[]).append(group['codexThreadId'])
                    group['codexThreadId']=replacement;group['codexVersion']=version
                    private_json(ledger_path,ledger)
                if api and workspace and not busy and group.get('peixotoVersion')!=version:
                    own_items=api.item_ids(group['peixotoSessionId'])
                    for start in range(0,len(messages),500):
                        chunk=[{'id':'sync:'+m['id'],'role':m['role'],'text':m['text'] or '[Anexo preservado na conversa original]','at':m['at']} for m in messages[start:start+500] if not (m['origin']=='peixoto' and m['session']==workspace and m['id'].removeprefix('peixoto:'+workspace+':') in own_items)]
                        if chunk:api.call('syncHistory',{'commandId':str(uuid.uuid4()),'sessionId':group['peixotoSessionId'],'scopeId':workspace,'messages':chunk},mutation=True)
                    group['peixotoVersion']=version
                group['messageCount']=len(messages)
                statuses[key]={'mensagens':len(messages),'claude':'atualizado' if group.get('claudeVersion')==version else 'aguardando fechar o Claude','codex':'atualizado' if group.get('codexVersion')==version else 'aguardando fechar o Codex','peixoto':'atualizado' if group.get('peixotoVersion')==version else 'aguardando Peixoto IA disponível e ocioso'}
            except Exception as error:statuses[key]={'estado':'pendente','motivo':str(error)[:250]}
            private_json(ledger_path,ledger)
        if native_closed['codex']:
            if not rpc:rpc=Rpc(str(Path.home()/'.local/bin/codex'),Path.home()/'.codex')
            codex_pins(rpc,ledger)
            private_json(ledger_path,ledger)
        pin_status=pins(ledger)
        private_json(STATE/'status.json',{'verificadoEm':int(time.time()),'fixacoesClaude':pin_status,'conversas':statuses})
    finally:
        if rpc:rpc.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--status',action='store_true');args=parser.parse_args()
    if args.status:
        print((STATE/'status.json').read_text() if (STATE/'status.json').exists() else 'Sincronização ainda não executada');return
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (STATE/'worker.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        once()


if __name__=='__main__':main()
