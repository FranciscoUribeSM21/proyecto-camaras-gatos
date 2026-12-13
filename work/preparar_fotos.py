import argparse
import csv
from pathlib import Path
import shutil

from PIL import Image, ImageOps, UnidentifiedImageError
from PyQt6.QtCore import QStandardPaths

from cat_engine import CatEngine


def main():
    desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    default_root = (Path(desktop) if desktop else Path.home() / 'Desktop') / 'Proyecto camaras'
    parser = argparse.ArgumentParser(description='Copia y recorta las capturas de gatos.')
    parser.add_argument('--raiz', type=Path, default=default_root)
    root = parser.parse_args().raiz
    categories = ('Pheobe', 'Kobe', 'María elsa', 'varios', 'patio sin gatos')
    originals = root / 'fotos originales'
    edited = root / 'fotos editadas'
    for name in categories:
        (originals / name).mkdir(parents=True, exist_ok=True)
        (edited / name).mkdir(parents=True, exist_ok=True)
    review = edited / 'revisar sin detección'
    review.mkdir(parents=True, exist_ok=True)
    files = [(name, photo) for name in categories if (root / name).is_dir()
             for photo in sorted((root / name).iterdir())
             if photo.is_file() and photo.suffix.lower() in ('.jpg', '.jpeg', '.png')]
    detector = CatEngine(identify=False)
    results = []
    try:
        for index, (name, photo) in enumerate(files, 1):
            destination = originals / name / photo.name
            if not destination.exists():
                shutil.copy2(photo, destination)
            try:
                with Image.open(photo) as source:
                    image = ImageOps.exif_transpose(source).convert('RGB')
            except (UnidentifiedImageError, OSError):
                results.append((name, photo.name, 'imagen ilegible', '', ''))
                continue
            candidates = detector.analyse(image)['detections']
            if not candidates:
                if name != 'patio sin gatos':
                    (review / name).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(photo, review / name / photo.name)
                results.append((name, photo.name, 'sin gato detectado', '', ''))
            else:
                for number, box in enumerate(candidates, 1):
                    width, height = image.size
                    padding_x, padding_y = box['w'] * 0.12, box['h'] * 0.12
                    left = max(0, int((box['x'] - padding_x) * width))
                    top = max(0, int((1 - box['y'] - box['h'] - padding_y) * height))
                    right = min(width, int((box['x'] + box['w'] + padding_x) * width))
                    bottom = min(height, int((1 - box['y'] + padding_y) * height))
                    if right <= left or bottom <= top:
                        results.append((name, photo.name, 'recorte inválido', '', ''))
                        continue
                    crop = image.crop((left, top, right, bottom))
                    crop_name = f'{photo.stem}_gato{number}.jpg'
                    crop_path = edited / name / crop_name
                    crop.save(crop_path, 'JPEG', quality=95)
                    status = 'revisar etiqueta' if name in ('varios', 'patio sin gatos') or len(candidates) > 1 else 'recortado automáticamente'
                    results.append((name, photo.name, status, crop_name, round(box['confidence'], 3)))
            if index % 10 == 0:
                print(f'Procesadas {index}/{len(files)}', flush=True)
    finally:
        detector.close()
    with (edited / 'resumen.csv').open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.writer(file)
        writer.writerow(('carpeta original', 'foto original', 'estado', 'foto editada', 'confianza detector'))
        writer.writerows(results)
    print(f'Terminadas {len(files)} fotos, {len(results)} registros', flush=True)


if __name__ == '__main__':
    main()
