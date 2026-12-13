"""Check model reload, real labelled crops, background rejection and binary framing."""
import json
from pathlib import Path
import struct
import subprocess
from time import monotonic
import io
from PIL import Image
from cat_identity import CatIdentity

FOLDER=Path(__file__).parent
ROOT=Path.home()/'Desktop/Proyecto camaras'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    identity=CatIdentity()
    results=[]
    for folder,expected in [('Pheobe','Phoebe'),('María elsa','María elsa'),('Kobe','Kobe')]:
        paths=sorted(p for p in (ROOT/'fotos editadas'/folder).iterdir() if p.suffix.lower() in ('.jpg','.png','.jpeg'))
        predictions=[]
        for path in paths:
            answer=identity.predict(Image.open(path))
            predictions.append(answer['name'])
        require(predictions.count(expected)>=len(paths)*.80,f'{expected}: too many training crop failures: {predictions}')
        require(not any(x not in (expected,'no reconocido') for x in predictions),f'{expected}: wrong label on training crop')
        results.append({'class':expected,'crops':len(paths),'correct':predictions.count(expected),'rejected':predictions.count('no reconocido')})
    require(identity.predict(Image.new('RGB',(100,100),'black'))['name']=='no reconocido','Blank image must be rejected')
    require(identity.predict(Image.new('RGB',(8,8),'white'))['name']=='no reconocido','Tiny crop must be rejected')
    process=subprocess.Popen([str(FOLDER/'.venv-cats/bin/python'),str(FOLDER/'cat_engine.py'),str(FOLDER/'cat_gallery.json')],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        path=next((ROOT/'fotos originales/María elsa').glob('2026-12-13_15-13-14*'))
        with Image.open(path) as image:
            image.thumbnail((1600,1600));buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=90);data=buffer.getvalue()
        process.stdin.write(struct.pack('!I',len(data))+data);process.stdin.flush()
        answer=json.loads(process.stdout.readline())
        require(any(b['name']=='María elsa' for b in answer['detections']),f'End-to-end must identify María elsa: {answer}')
        results.append({'case':'binary_engine_protocol','detections':answer['detections']})
    finally:
        process.stdin.close()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait()
    (FOLDER/'identity-smoke-check.json').write_text(json.dumps({'passed':True,'cases':results},ensure_ascii=False,indent=2))
    print(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
