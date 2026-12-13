"""Local cat detection and matching against the user's gallery."""
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
from time import monotonic

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from cat_identity import CatIdentity, PORTABLE_GALLERY, UNKNOWN_NAME
from download_models import DETECTION_MODEL, LEGACY_DETECTION_MODEL


FOLDER = Path(__file__).resolve().parent
APPLE_GALLERY = FOLDER / 'cat_gallery.json'
CAT_CLASS = 15  # COCO: cat
MIN_CONFIDENCE = 0.30


class CatEngine:
    def __init__(self, gallery=None, *, identify=True):
        self.model = DETECTION_MODEL if DETECTION_MODEL.is_file() else LEGACY_DETECTION_MODEL
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(self.model), sess_options=options,
                                           providers=['CPUExecutionProvider'])
        self.input_name = self.session.get_inputs()[0].name
        self.dtype = np.float16 if self.session.get_inputs()[0].type == 'tensor(float16)' else np.float32
        self.identity = None
        self.recognizer = None
        if not identify:
            return
        if gallery is None:
            gallery = PORTABLE_GALLERY if PORTABLE_GALLERY.is_file() else APPLE_GALLERY
        if gallery.is_file():
            if gallery == APPLE_GALLERY:
                native = FOLDER / 'cat_detector'
                if sys.platform == 'darwin' and native.is_file():
                    self.recognizer = subprocess.Popen([str(native), str(gallery)],
                                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            else:
                self.identity = CatIdentity(gallery)

    def detect_region(self, image, origin):
        ratio = min(640 / image.width, 640 / image.height)
        width, height = max(1, round(image.width * ratio)), max(1, round(image.height * ratio))
        left, top = (640 - width) // 2, (640 - height) // 2
        scaled = Image.new('RGB', (640, 640), (114, 114, 114))
        scaled.paste(image.resize((width, height), Image.Resampling.BILINEAR), (left, top))
        tensor = np.ascontiguousarray(np.asarray(scaled).transpose(2, 0, 1)[None], dtype=self.dtype) / self.dtype(255.0)
        predictions = self.session.run(None, {self.input_name: tensor})[0][0]
        found = []
        for x1, y1, x2, y2, confidence in self.cat_predictions(predictions):
            x1 = max(0, (float(x1) - left) / ratio) + origin[0]
            y1 = max(0, (float(y1) - top) / ratio) + origin[1]
            x2 = min(image.width, (float(x2) - left) / ratio) + origin[0]
            y2 = min(image.height, (float(y2) - top) / ratio) + origin[1]
            if x2 > x1 and y2 > y1:
                found.append((x1, y1, x2, y2, float(confidence)))
        return found

    def cat_predictions(self, predictions):
        if self.model == DETECTION_MODEL:
            # The end-to-end export returns x1, y1, x2, y2, confidence, class.
            matches = (predictions[:, 5] == CAT_CLASS) & (predictions[:, 4] >= MIN_CONFIDENCE)
            for x1, y1, x2, y2, confidence, _ in predictions[matches]:
                yield x1, y1, x2, y2, confidence
            return

        # Existing YOLOv5 installations return center, size and per-class scores.
        predictions = predictions[predictions[:, 4] >= MIN_CONFIDENCE]
        categories = np.argmax(predictions[:, 5:], axis=1)
        scores = predictions[:, 4] * predictions[:, 5 + CAT_CLASS]
        for row in predictions[(categories == CAT_CLASS) & (scores >= MIN_CONFIDENCE)]:
            cx, cy, w, h = map(float, row[:4])
            yield cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, row[4] * row[5 + CAT_CLASS]

    @staticmethod
    def overlaps(a, b):
        area_a = (a[2] - a[0]) * (a[3] - a[1])
        area_b = (b[2] - b[0]) * (b[3] - b[1])
        intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
        return intersection / max(area_a + area_b - intersection, 1) > 0.45 or intersection / max(min(area_a, area_b), 1) > 0.70

    def native_analysis(self, image, classify_only=False):
        buffer = io.BytesIO()
        image.save(buffer, format='JPEG', quality=95)
        data = buffer.getvalue()
        size = len(data) | (0x80000000 if classify_only else 0)
        self.recognizer.stdin.write(struct.pack('!I', size) + data)
        self.recognizer.stdin.flush()
        line = self.recognizer.stdout.readline()
        if not line:
            raise RuntimeError('Cat recognizer stopped')
        result = json.loads(line)
        if 'error' in result:
            raise RuntimeError('Cat recognizer could not analyse crop')
        return result

    def analyse(self, image):
        started = monotonic()
        image = ImageOps.exif_transpose(image).convert('RGB')
        width, height = image.size
        boxes = self.native_analysis(image)['detections'] if self.recognizer else []
        found = self.detect_region(image, (0, 0))
        # A few overlapping views retain detail in cats far from the camera.
        tile_w, tile_h = round(width * 0.6), round(height * 0.6)
        for y in (0, height - tile_h):
            for x in (0, width - tile_w):
                found.extend(self.detect_region(image.crop((x, y, x + tile_w, y + tile_h)), (x, y)))
        unique = []
        for item in sorted(found, key=lambda item: item[4], reverse=True):
            if not any(self.overlaps(item, other) for other in unique):
                unique.append(item)
        for x1, y1, x2, y2, confidence in unique:
            if any(self.overlaps((x1, y1, x2, y2),
                    (b['x'] * width, (1 - b['y'] - b['h']) * height,
                     (b['x'] + b['w']) * width, (1 - b['y']) * height)) for b in boxes):
                continue
            box = {'x': x1 / width, 'y': 1 - y2 / height, 'w': (x2 - x1) / width,
                   'h': (y2 - y1) / height, 'confidence': confidence, 'name': UNKNOWN_NAME}
            if (self.identity or self.recognizer) and min(x2 - x1, y2 - y1) >= 40:
                pad_x, pad_y = (x2 - x1) * 0.12, (y2 - y1) * 0.12
                crop = image.crop((max(0, round(x1 - pad_x)), max(0, round(y1 - pad_y)),
                                   min(width, round(x2 + pad_x)), min(height, round(y2 + pad_y))))
                match = self.identity.identify(crop) if self.identity else self.native_analysis(crop, classify_only=True)
                box.update(match)
            boxes.append(box)
        return {'detections': boxes, 'milliseconds': (monotonic() - started) * 1000,
                'detector': self.model.stem, 'identity_enabled': bool(self.identity or self.recognizer)}

    def close(self):
        if self.recognizer is None:
            return
        self.recognizer.stdin.close()
        try:
            self.recognizer.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.recognizer.kill()
            self.recognizer.wait()


def emit(value):
    print(json.dumps(value), flush=True)


def read_exactly(size):
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sys.stdin.buffer.read(size - len(chunks))
        if not chunk:
            return None
        chunks.extend(chunk)
    return chunks


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('gallery', nargs='?', type=lambda value: Path(value).resolve())
    parser.add_argument('--files', action='store_true')
    args = parser.parse_args()
    if not any(model.is_file() for model in (DETECTION_MODEL, LEGACY_DETECTION_MODEL)):
        emit({'error': 'missing_model'})
        return 1
    try:
        engine = CatEngine(args.gallery)
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        emit({'error': 'detector_initialization'})
        return 1
    try:
        if args.files:
            for line in sys.stdin:
                path = line.rstrip('\n')
                try:
                    with Image.open(path) as image:
                        result = engine.analyse(image)
                    result['source'] = path
                    emit(result)
                except Exception as error:
                    print(type(error).__name__, file=sys.stderr)
                    emit({'source': path, 'error': 'image_analysis'})
        else:
            while header := read_exactly(4):
                size, = struct.unpack('!I', header)
                if not 0 < size < 20_000_000 or not (data := read_exactly(size)):
                    break
                try:
                    with Image.open(io.BytesIO(data)) as image:
                        emit(engine.analyse(image))
                except Exception as error:
                    print(type(error).__name__, file=sys.stderr)
                    emit({'error': 'image_analysis'})
    finally:
        engine.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
