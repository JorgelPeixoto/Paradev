"""Publish unified histories as new native sessions, preserving all source chats."""
import argparse
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from native_probe import Rpc

NAMESPACE=uuid.UUID('7be591df-c038-4db0-bb59-6407ae8701b4')
STATE=Path.home()/'.local/share/peixoto-ia/conversation-sync'


def private_json(path,data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    with temporary.open('w') as output:
        temporary.chmod(0o600);json.dump(data,output,ensure_ascii=False,indent=2)
    temporary.replace(path)


def canonical_transcript(group,archive):
    identity=str(uuid.uuid5(NAMESPACE,group['key']))
    cwd=STATE/'workspaces'/group['key'];cwd.mkdir(mode=0o700,parents=True,exist_ok=True)
    directory=Path.home()/'.claude/projects'/str(cwd).replace('/','-')
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=directory/(identity+'.jsonl')
    previous=None
    rows=[]
    for item in archive['messages']:
        message_id=str(uuid.uuid5(NAMESPACE,item['id']))
        content=[{'type':'text','text':item['text'] or '[Anexo preservado na conversa original]'}]
        message={'role':item['role'],'content':content}
        if item['role']=='assistant':message.update({'id':'msg_'+message_id,'type':'message','model':'historico-importado','stop_reason':'end_turn','stop_sequence':None,'usage':{'input_tokens':0,'output_tokens':0}})
        rows.append({'type':item['role'],'uuid':message_id,'parentUuid':previous,'sessionId':identity,'cwd':str(cwd),'timestamp':datetime.fromtimestamp(item['at']/1000,timezone.utc).isoformat().replace('+00:00','Z'),'message':message,'isSidechain':False,'userType':'external','version':'2.1.231','peixotoSync':{'sourceId':item['id'],'origin':item['origin']}})
        previous=message_id
    text=''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows)
    if path.exists():
        if path.read_text()!=text:raise RuntimeError('Existing canonical history changed; incremental publishing requires the sync worker')
    else:
        with path.open('x') as output:path.chmod(0o600);output.write(text)
    return identity,cwd,path


def register_claude(identity,cwd,title,messages):
    cards=Path.home()/'Library/Application Support/Claude/claude-code-sessions'
    template=next(cards.glob('*/*/local_cf706fef-d36b-4f9f-a759-0dc010703607.json'))
    old=json.loads(template.read_text())
    local='local_'+identity
    card={
        'sessionId':local,'cliSessionId':identity,'cwd':str(cwd),'originCwd':str(cwd),
        'folderPlace':{'cwd':str(cwd),'realPath':str(cwd)},'title':title,'titleSource':'user',
        'createdAt':messages[0]['at'] if messages else int(time.time()*1000),
        'lastActivityAt':messages[-1]['at'] if messages else int(time.time()*1000),
        'lastFocusedAt':0,'model':old.get('model'),'effort':old.get('effort'),
        'permissionMode':old.get('permissionMode','default'),'isArchived':False,
        'autoArchiveExempt':True,'completedTurns':0,
    }
    path=template.parent/(local+'.json')
    if not path.exists():private_json(path,card)
    return local,str(path)


def publish(group,rpc):
    archive=json.loads(Path(group['archive']).read_text())
    identity,cwd,path=canonical_transcript(group,archive)
    ledger_path=STATE/'ledger.json'
    ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {'groups':{}}
    existing=ledger['groups'].get(group['key'])
    if existing and existing.get('codexThreadId'):
        print(json.dumps({'key':group['key'],'status':'already-published'}),flush=True);return
    rpc.call('externalAgentConfig/import',{'migrationItems':[{'cwd':str(cwd),'description':'Histórico unificado solicitado por Jorge','itemType':'SESSIONS','details':{'sessions':[{'cwd':str(cwd),'path':str(path),'title':group['title']}]}}],'migrationSource':'claude','providerId':'peixoto-conversation-sync','source':'peixoto-sync'})
    deadline=time.monotonic()+30
    imported=None
    while time.monotonic()<deadline:
        result=rpc.call('thread/list',{'limit':100})
        imported=next((row for row in result.get('data',[]) if Path(row.get('cwd',''))==cwd),None)
        if imported:break
        time.sleep(.1)
    if not imported:raise RuntimeError('Native import failed; no replacement published')
    rpc.call('thread/name/set',{'threadId':imported['id'],'name':group['title']})
    read=rpc.call('thread/read',{'threadId':imported['id'],'includeTurns':True})
    thread=read.get('thread',{})
    native_count=sum(1 for turn in thread.get('turns',[]) for item in turn.get('items',[]) if item.get('type') in ('userMessage','agentMessage'))
    local,card=register_claude(identity,cwd,group['title'],archive['messages'])
    ledger['groups'][group['key']]={'title':group['title'],'canonicalClaudeId':identity,'claudeDesktopId':local,'claudeCard':card,'canonicalPath':str(path),'cwd':str(cwd),'codexThreadId':imported['id'],'sourceArchive':group['archive'],'messageCount':len(archive['messages']),'sources':archive['sources'],'status':'native-copies-published-pins-pending','publishedAt':datetime.now(timezone.utc).isoformat(),'nativeReadCount':native_count}
    private_json(ledger_path,ledger)
    print(json.dumps({'key':group['key'],'codex':imported['id'],'claude':local,'messages':len(archive['messages']),'nativeReadCount':native_count}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--key',action='append')
    args=parser.parse_args()
    plan=json.loads(args.plan.read_text())
    groups=[g for g in plan['groups'] if not args.key or g['key'] in args.key]
    rpc=Rpc(str(Path.home()/'.local/bin/codex'),Path.home()/'.codex')
    try:
        for group in groups:publish(group,rpc)
    finally:rpc.close()


if __name__=='__main__':main()
