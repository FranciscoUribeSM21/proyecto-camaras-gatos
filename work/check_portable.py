"""Exercise the public models and worker protocol without private camera data."""
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from cat_identity import CatIdentity, UNKNOWN_NAME, prepare_gallery
from check_reconnect import require


def main():
    fixture = Image.new('RGB', (320, 240), 'black')
    payload = io.BytesIO()
    fixture.save(payload, format='JPEG')
    encoded = payload.getvalue()
    packets = (struct.pack('!I', len(encoded)) + encoded) * 2

    with TemporaryDirectory(prefix='cámaras-gatos-') as temporary:
        root = Path(temporary)
        gallery = root / 'galería.json'
        samples = {
            'Pheobe': ('Phoebe', 'brown', (10, 30, 150, 150)),
            'Kobe': ('Kobe', 'blue', (80, 120, 290, 235)),
            'María elsa': ('María elsa', 'yellow', (210, 15, 280, 225)),
        }
        for folder, (_, color, rectangle) in samples.items():
            destination = root / folder
            destination.mkdir()
            for offset in (0, 3):
                sample = fixture.copy()
                ImageDraw.Draw(sample).rectangle(tuple(coordinate + offset for coordinate in rectangle), fill=color)
                sample.save(destination / f'recorte {offset}.png')
        counts = prepare_gallery(root, gallery)
        require(counts == {'Phoebe': 2, 'Kobe': 2, 'María elsa': 2}, f'Unexpected references: {counts}')
        recognizer = CatIdentity(gallery)
        for folder, (name, _, _) in samples.items():
            with Image.open(root / folder / 'recorte 0.png') as image:
                require(recognizer.identify(image)['name'] == name, f'Could not look up {name}')
        other = Image.new('RGB', (320, 240), 'white')
        require(recognizer.identify(other)['name'] == UNKNOWN_NAME, 'An unfamiliar crop should be rejected')
        recognizer.references['Kobe'] = recognizer.references['Phoebe']
        with Image.open(root / 'Pheobe' / 'recorte 0.png') as image:
            require(recognizer.identify(image)['name'] == UNKNOWN_NAME, 'An ambiguous match should be rejected')

        worker = Path(__file__).with_name('cat_engine.py')
        for path in (root / 'sin galería.json', gallery):
            result = subprocess.run([sys.executable, '-X', 'utf8', str(worker), str(path)],
                                    input=packets, capture_output=True, timeout=45, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            require(len(responses) == 2, f'Expected two worker responses: {responses}')
            for response in responses:
                require(response['detections'] == [], 'A blank frame should have no cats')

    print('PASS: portable gallery, three names, unknown crop and framed ONNX worker')


if __name__ == '__main__':
    main()
