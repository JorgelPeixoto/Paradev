"""Apply a verified local update only after the user has closed Peixoto IA."""
import fcntl
import json
import subprocess
from pathlib import Path
from publish import STATE,private_json


def app_running():
    processes=subprocess.check_output(['ps','-axo','command='],text=True)
    return any(line.strip().startswith('/Applications/Peixoto IA.app/Contents/MacOS/') and '/dist/main/pty-daemon.js ' not in line for line in processes.splitlines())


def main():
    pending=STATE.parent/'pending-update.json'
    if not pending.exists():return
    job=json.loads(pending.read_text())
    if job.get('status')=='installed':return
    if app_running():return
    with (STATE/'worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        if app_running():return
        application=Path(job['application'])
        manifest=json.loads((application/'Contents/Resources/peixoto-build.json').read_text())
        if manifest['commit']!=job['commit']:raise RuntimeError('O pacote pendente mudou; instalação suspensa.')
        installer=application/'Contents/Resources/peixoto-tools/install.mjs'
        subprocess.run([job['node'],str(installer),str(application),'--check'],check=True,stdout=subprocess.DEVNULL)
        subprocess.run([job['node'],str(installer),str(application)],check=True)
        job['status']='installed';private_json(pending,job)


if __name__=='__main__':main()
