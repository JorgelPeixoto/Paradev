"""Queue the authorized update; never closes the user's running app."""
import argparse
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path
from publish import STATE,private_json


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('application',type=Path);args=parser.parse_args()
    app=args.application.resolve();node=Path.home()/'.local/node/bin/node'
    installer=app/'Contents/Resources/peixoto-tools/install.mjs'
    subprocess.run([str(node),str(installer),str(app),'--check'],check=True)
    manifest=json.loads((app/'Contents/Resources/peixoto-build.json').read_text())
    destination=STATE.parent/('pending-'+manifest['version']+'.app')
    if destination.exists():raise RuntimeError('Já existe pacote pendente; confira seu manifesto antes de substituir.')
    subprocess.run(['ditto',str(app),str(destination)],check=True)
    private_json(STATE.parent/'pending-update.json',{'application':str(destination),'commit':manifest['commit'],'node':str(node),'status':'waiting-for-app-close'})
    # Stable tools are independent of the disposable build checkout.
    tools=STATE/'tools';tools.mkdir(parents=True,mode=0o700,exist_ok=True)
    import shutil
    for name in ['install_pending.py','publish.py']:shutil.copy2(Path(__file__).parent/name,tools/name)
    service=Path.home()/'Library/LaunchAgents/com.peixoto.install-pending.plist'
    service.write_bytes(plistlib.dumps({'Label':'com.peixoto.install-pending','ProgramArguments':[sys.executable,str(tools/'install_pending.py')],'StartInterval':60,'RunAtLoad':True,'ProcessType':'Background','StandardOutPath':str(STATE/'install.log'),'StandardErrorPath':str(STATE/'install-error.log')}));service.chmod(0o600)
    domain='gui/'+str(os.getuid());subprocess.run(['launchctl','bootout',domain+'/com.peixoto.install-pending'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    subprocess.run(['launchctl','bootstrap',domain,str(service)],check=True)
    print('Atualização verificada e preparada. Aguarda o fechamento do Peixoto IA.')


if __name__=='__main__':main()
