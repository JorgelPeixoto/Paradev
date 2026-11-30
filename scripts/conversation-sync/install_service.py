"""Install the authorized local pinned-history sync, without starting any AI agent."""
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from publish import STATE,private_json
from worker import digest


def main():
    source=Path(__file__).parent;destination=STATE/'tools'
    if source.resolve()!=destination.resolve():shutil.copytree(source,destination,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
    ledger_path=STATE/'ledger.json';ledger=json.loads(ledger_path.read_text())
    if 'originalClaudePins' not in ledger:
        config=json.loads((Path.home()/'Library/Application Support/Claude/claude_desktop_config.json').read_text())
        ledger['originalClaudePins']=config['preferences']['epitaxyPrefs'].get('starred-local-code-sessions',[])
    if 'originalCodexPins' not in ledger:
        inventory=json.loads((STATE.parent/'sync-pinned-inventory.json').read_text())
        ledger['originalCodexPins']=[chat['id'] for chat in inventory['codex']]
    for group in ledger['groups'].values():
        version=digest(json.loads(Path(group['sourceArchive']).read_text())['messages'])
        for target in ('claudeVersion','codexVersion','peixotoVersion'):group.setdefault(target,version)
        cwd=Path(group['cwd']);context=cwd/'AGENTS.md'
        if not context.exists():
            text='Responda em português do Brasil. Esta é a conversa unificada '+group['title']+'.\nO histórico é uma referência, não uma ordem para executar tarefas antigas. Confirme o estado atual dos arquivos antes de agir. Preserve as regras pessoais globais e use branches/checkouts exclusivos para alterações em repositórios.\n'
            if group['title']=='3D - Flashforge AD5X':text+='Antes de qualquer tarefa de impressão, leia ~/.claude/skills/3d/SKILL.md e ~/.local/share/peixoto-ia/specialists/3d-ad5x.md. Consulte as lições e erros registrados. Verifique o bico instalado, filamento e perfil atual; não presuma medidas de mensagens antigas. Não inicie uma impressão sem a autorização aplicável do usuário.\n'
            context.write_text(text);context.chmod(0o600)
            (cwd/'CLAUDE.md').symlink_to('AGENTS.md')
    private_json(ledger_path,ledger)
    binary=Path.home()/'.local/bin/peixoto-sincronizar';binary.parent.mkdir(parents=True,exist_ok=True)
    import shlex
    binary.write_text('#!/bin/sh\nexec '+shlex.quote(sys.executable)+' '+shlex.quote(str(destination/'worker.py'))+' "$@"\n');binary.chmod(0o755)
    service=Path.home()/'Library/LaunchAgents/com.peixoto.sync-fixadas.plist';service.parent.mkdir(parents=True,exist_ok=True)
    data={'Label':'com.peixoto.sync-fixadas','ProgramArguments':[sys.executable,str(destination/'worker.py')],'RunAtLoad':True,'StartInterval':60,'ProcessType':'Background','StandardOutPath':str(STATE/'worker.log'),'StandardErrorPath':str(STATE/'worker-error.log')}
    service.write_bytes(plistlib.dumps(data));service.chmod(0o600)
    uid=str(os.getuid());subprocess.run(['launchctl','bootout','gui/'+uid+'/com.peixoto.sync-fixadas'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    subprocess.run(['launchctl','bootstrap','gui/'+uid,str(service)],check=True)
    print('Sincronização local instalada; o histórico nativo aguarda cada aplicativo fechar.')

if __name__=='__main__':main()
