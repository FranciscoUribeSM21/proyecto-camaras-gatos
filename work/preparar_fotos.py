import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys

from PyQt6.QtGui import QImage


def main():
    root = (Path.home() / 'Desktop' / 'Proyecto camaras')
    categories = ('Pheobe', 'Kobe', 'María elsa', 'varios', 'patio sin gatos')
    originals = root / 'fotos originales'
    edited = root / 'fotos editadas'
    for name in categories:
        (originals / name).mkdir(parents=True, exist_ok=True)
        (edited / name).mkdir(parents=True, exist_ok=True)
    review = edited / 'revisar sin detección'
    review.mkdir(parents=True, exist_ok=True)
    files = [(name, photo) for name in categories for photo in sorted((root / name).iterdir())
             if photo.is_file() and photo.suffix.lower() in ('.jpg', '.jpeg', '.png')]
    detector = subprocess.Popen([str(Path(__file__).with_name('detect_animals'))],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    results = []
    try:
        for index, (name, photo) in enumerate(files, 1):
            destination = originals / name / photo.name
            if not destination.exists():
                shutil.copy2(photo, destination)
            detector.stdin.write(str(photo) + '\n')
            detector.stdin.flush()
            response = detector.stdout.readline()
            if not response:
                raise RuntimeError('El detector de gatos dejó de responder')
            outcome = json.loads(response)
            candidates = [item for item in outcome.get('detections', []) if item['confidence'] >= 0.30]
            image = QImage(str(photo))
            if image.isNull():
                results.append((name, photo.name, 'imagen ilegible', '', ''))
                continue
            if not candidates:
                if name != 'patio sin gatos':
                    (review / name).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(photo, review / name / photo.name)
                results.append((name, photo.name, 'sin gato detectado', '', ''))
            else:
                for number, box in enumerate(candidates, 1):
                    width, height = image.width(), image.height()
                    padding_x, padding_y = box['w'] * 0.12, box['h'] * 0.12
                    left = max(0, int((box['x'] - padding_x) * width))
                    top = max(0, int((1 - box['y'] - box['h'] - padding_y) * height))
                    right = min(width, int((box['x'] + box['w'] + padding_x) * width))
                    bottom = min(height, int((1 - box['y'] + padding_y) * height))
                    if right <= left or bottom <= top:
                        results.append((name, photo.name, 'recorte inválido', '', ''))
                        continue
                    crop = image.copy(left, top, right - left, bottom - top)
                    crop_name = f'{photo.stem}_gato{number}.jpg'
                    crop_path = edited / name / crop_name
                    if not crop.save(str(crop_path), 'JPEG', 95):
                        raise OSError(f'No se pudo guardar {crop_path}')
                    status = 'revisar etiqueta' if name in ('varios', 'patio sin gatos') or len(candidates) > 1 else 'recortado automáticamente'
                    results.append((name, photo.name, status, crop_name, round(box['confidence'], 3)))
            if index % 10 == 0:
                print(f'Procesadas {index}/{len(files)}', flush=True)
    finally:
        detector.stdin.close()
        detector.wait(timeout=10)
    with (edited / 'resumen.csv').open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.writer(file)
        writer.writerow(('carpeta original', 'foto original', 'estado', 'foto editada', 'confianza detector'))
        writer.writerows(results)
    print(f'Terminadas {len(files)} fotos, {len(results)} registros', flush=True)


if __name__ == '__main__':
    main()
