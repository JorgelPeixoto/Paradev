"""Create an idle Peixoto mirror of a unified conversation, without prompting it."""
import argparse
import json
import uuid
from pathlib import Path
from history import merge
from peixoto import Peixoto
from publish import STATE,private_json
from stage import slug


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key',action='append')
    args=parser.parse_args()
    ledger_path=STATE/'ledger.json';ledger=json.loads(ledger_path.read_text());api=Peixoto()
    workspaces=api.call('workspace.list',{},main=True)
    for key,group in ledger['groups'].items():
        if args.key and key not in args.key:continue
        if group.get('peixotoSessionId'):continue
        workspace=next((w for w in workspaces if slug(w['name'])==key),None)
        if not workspace:
            result=api.call('workspaces.createSession',{'name':group['title'],'tags':['importadas']},main=True,mutation=True)
            workspace=result['workspace'];workspaces.append(workspace)
        sessions=api.call('listSessions',{'limit':200})
        if any(s.get('scopeId')==workspace['id'] and s.get('live') and s['status']not in ['idle','dead'] for s in sessions):
            print(json.dumps({'key':key,'status':'deferred-busy'}),flush=True);continue
        archive=json.loads(Path(group['sourceArchive']).read_text())
        # Stable message identities are preserved in the mirror for later deduplication.
        messages=[{'id':'sync:'+m['id'],'turnId':'sync-turn:'+m['id'],'role':m['role'],'text':m['text'] or '[Anexo preservado na conversa original]','at':m['at']} for m in archive['messages']]
        made=api.call('createSession',{'commandId':str(uuid.uuid4()),'workspaceId':workspace['id'],'harness':'claude-acp','terminalId':str(uuid.uuid4()),'historyImport':{'title':group['title'],'messages':messages}},mutation=True)
        group.update({'peixotoSessionId':made['sessionId'],'peixotoWorkspaceId':workspace['id'],'status':'native-copies-published-pins-pending'})
        private_json(ledger_path,ledger)
        api.call('panes.newTab',{'workspaceId':workspace['id'],'sessionId':made['sessionId'],'focus':True},main=True,mutation=True)
        print(json.dumps({'key':key,'sessionId':made['sessionId'],'messages':len(messages)}),flush=True)


if __name__=='__main__':main()
