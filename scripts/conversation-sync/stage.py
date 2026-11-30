"""Create private review archives only; no native history is changed."""
import argparse
import itertools
import json
import re
import unicodedata
from pathlib import Path
from history import read_claude, read_codex, write_archive
from peixoto import Peixoto

ALIASES = {
    'wrapflow': 'envelopador',
    'roger': 'roger-ajuste-de-sessoes',
    'petdoor': 'petdoor',
    'marcela': 'marcela',
    'villafacil-para-frontpark-migration': 'frontpark-condominio',
}


def slug(text):
    text=unicodedata.normalize('NFKD',text).encode('ascii','ignore').decode().lower()
    return re.sub('[^a-z0-9]+','-',text).strip('-')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-peixoto', action='store_true')
    args=parser.parse_args()
    inventory=json.loads(args.inventory.read_text())
    home=Path.home()
    all_codex=list((home/'.codex/sessions').glob('**/*.jsonl*'))
    all_claude=[]
    for root in [home/'.claude/projects',home/'.claude-conta2/projects']:
        if root.is_dir():all_claude.extend(root.glob('*/*.jsonl'))
    all_claude=list({p.resolve() for p in all_claude})
    groups={}
    for chat in inventory['codex']:
        key=slug(chat['title'])
        matches=[p for p in all_codex if chat['id'] in p.name]
        if len(matches)!=1:raise RuntimeError(f"Expected unique Codex source for {chat['title']}")
        groups.setdefault(key,{'title':chat['title'],'sources':[]})['sources'].append({'origin':'codex','id':chat['id'],'path':str(matches[0])})
    ambiguous=[]
    for chat in inventory['claudeCode']:
        key=ALIASES.get(slug(chat['title']),slug(chat['title']))
        if len(chat['candidates'])!=1:
            ambiguous.append({'title':chat['title'],'reason':'exact pinned session must be identified','candidates':chat['candidates']})
            continue
        source=chat['candidates'][0]
        matches=[p for p in all_claude if p.stem==source['cliSessionId']]
        if len(matches)!=1:
            ambiguous.append({'title':chat['title'],'reason':'transcript path not unique or missing'})
            continue
        groups.setdefault(key,{'title':chat['title'],'sources':[]})['sources'].append({'origin':'claude','id':source['cliSessionId'],'path':str(matches[0])})
    api=Peixoto() if args.include_peixoto else None
    workspaces=api.call('workspace.list',{},main=True) if api else []
    plan=[]
    for key,group in groups.items():
        streams=[]
        for source in group['sources']:
            reader=read_codex if source['origin']=='codex' else read_claude
            streams.append(reader(source['path'],source['id']))
        workspace=next((w for w in workspaces if slug(w['name'])==key),None)
        if workspace:
            streams.append(api.messages(workspace['id']))
            group['sources'].append({'origin':'peixoto','workspaceId':workspace['id']})
        path=args.output/(key+'.json')
        data=write_archive(path,itertools.chain.from_iterable(streams),group['sources'])
        plan.append({'key':key,'title':group['title'],'sources':len(group['sources']),'messages':len(data['messages']),'archive':str(path),'status':'review-only'})
    args.output.mkdir(mode=0o700,parents=True,exist_ok=True)
    report=args.output/'plan.json'
    report.write_text(json.dumps({'groups':plan,'needsReview':ambiguous,'published':False},ensure_ascii=False,indent=2))
    report.chmod(0o600)
    print(json.dumps({'groups':len(plan),'mergedCandidates':[x for x in plan if x['sources']>1],'needsReview':ambiguous,'published':False},ensure_ascii=False))


if __name__=='__main__':main()
