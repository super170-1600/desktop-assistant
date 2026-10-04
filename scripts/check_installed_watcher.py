import json,time,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
profile=Path.home()/'AppData/Local/DeskBox/data/widget-layout.json'
folder=Path.home()/'DeskBoxFiles/01'
name='DeskBox-acceptance-'+str(int(time.time()))
original=folder/(name+'.txt')
renamed=folder/(name+'-renamed.txt')
evidence=root/'.deskbox-cutover/test-evidence'
evidence.mkdir(exist_ok=True)
payload=b'DeskBox installed folder watcher acceptance test\n'
results=[]
def wait_for(present, absent=()):
    deadline=time.monotonic()+25
    while time.monotonic()<deadline:
        try:
            layout=json.loads(profile.read_text(encoding='utf-8-sig'))['layout']
            paths={i['path'] for w in layout['widgets'] for i in w.get('items',[])}
            if all(str(p) in paths for p in present) and all(str(p) not in paths for p in absent):
                return
        except (OSError,ValueError):
            pass
        time.sleep(.5)
    raise RuntimeError('Watcher did not persist expected state')
try:
    with original.open('xb') as f: f.write(payload)
    wait_for([original]); results.append('external-create-detected'); print(results[-1],flush=True)
    original.rename(renamed)
    wait_for([renamed],[original]); results.append('external-rename-detected'); print(results[-1],flush=True)
    assert renamed.read_bytes()==payload
    renamed.rename(evidence/renamed.name)
    wait_for([],[original,renamed]); results.append('external-move-out-detected'); print(results[-1],flush=True)
finally:
    for path in (original,renamed):
        if path.exists() and path.read_bytes()==payload:
            path.rename(evidence/path.name)
    (root/'.deskbox-cutover/watcher-acceptance.json').write_text(json.dumps({'passed':results},indent=2),encoding='utf-8')
