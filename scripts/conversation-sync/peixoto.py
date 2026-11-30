"""Read the local Peixoto history through its API; never prints host credentials."""
import json
import urllib.parse
import urllib.request
from pathlib import Path
from history import record


class Peixoto:
    def __init__(self):
        paths=list((Path.home()/'.paradev/host').glob('*/manifest.json'))
        configs=[json.loads(path.read_text()) for path in paths]
        self.config=next(value for value in configs if value['endpoint'].startswith('http://127.0.0.1:'))

    def call(self, method, args, main=False, mutation=False):
        data={'json':args} if main else args
        endpoint=self.config['endpoint']+('/trpc/' if main else '/chat-v3/trpc/')+method
        headers={'Authorization':'Bearer '+self.config['authToken']}
        if mutation:
            body=json.dumps(data).encode();headers['Content-Type']='application/json'
            request=urllib.request.Request(endpoint,data=body,headers=headers,method='POST')
        else:
            request=urllib.request.Request(endpoint+'?input='+urllib.parse.quote(json.dumps(data)),headers=headers)
        response=json.load(urllib.request.urlopen(request,timeout=30))['result']['data']
        return response.get('json',response) if main and isinstance(response,dict) else response

    def item_ids(self, session):
        found=set();before=None
        while True:
            page=self.call('getItems',{'sessionId':session,'limit':500,**({'before':before} if before else {})})
            if not page.get('ok'):raise RuntimeError('Histórico indisponível')
            found.update(e['event']['item']['id'] for e in page['envelopes'] if e['event']['type']=='item')
            before=page.get('nextBefore')
            if not before:return found

    def messages(self, workspace):
        sessions=self.call('listSessions',{'limit':200,'workspaceId':workspace})
        # The read endpoint scopes by scopeId in the returned rows.
        sessions=[s for s in sessions if s.get('scopeId')==workspace]
        seen=set()
        for session in sessions:
            before=None
            while True:
                page=self.call('getItems',{'sessionId':session['sessionId'],'limit':500,**({'before':before} if before else {})})
                if not page.get('ok'):raise RuntimeError('History unavailable')
                for envelope in reversed(page['envelopes']):
                    event=envelope['event'];item=event.get('item',{})
                    if event['type']!='item' or item.get('kind')not in ('user_message','agent_message'):continue
                    # Imports are already read from their original source. Keep only work added in Peixoto.
                    if item['id'].startswith(('import-','conversation-','sync:')):continue
                    if item['id'] in seen:continue
                    seen.add(item['id'])
                    if item['kind']=='user_message':
                        text='\n'.join(p.get('text','') for p in item.get('content',[]) if p.get('type')=='text' and not p.get('hidden'))
                        role='user'
                    else:text=item.get('text','');role='assistant'
                    if text.strip():yield record('peixoto',workspace,role,text,item.get('startedAtMs'),item['id'],sequence=envelope.get('seq',0))
                before=page.get('nextBefore')
                if not before:break
