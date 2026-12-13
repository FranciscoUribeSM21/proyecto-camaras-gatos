"""Local cat detection (YOLOv5) plus conservative matching to the user's gallery."""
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
from cat_identity import CatIdentity

FOLDER = Path(__file__).parent
CAT_CLASS = 15  # COCO: cat


class CatEngine:
    def __init__(self, gallery):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(FOLDER / 'models/yolov5s.onnx'), sess_options=options,
                                           providers=['CPUExecutionProvider'])
        self.input_name = self.session.get_inputs()[0].name
        self.dtype = np.float16 if self.session.get_inputs()[0].type == 'tensor(float16)' else np.float32
        self.recognizer = subprocess.Popen([str(FOLDER / 'cat_detector'), str(gallery)],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.identity = CatIdentity()

    def detect_region(self, image, origin):
        ratio = min(640 / image.width, 640 / image.height)
        width, height = round(image.width * ratio), round(image.height * ratio)
        left, top = (640 - width) // 2, (640 - height) // 2
        scaled = Image.new('RGB', (640, 640), (114, 114, 114))
        scaled.paste(image.resize((width, height), Image.Resampling.BILINEAR), (left, top))
        tensor = np.ascontiguousarray(np.asarray(scaled).transpose(2, 0, 1)[None], dtype=self.dtype) / self.dtype(255.0)
        predictions = self.session.run(None, {self.input_name: tensor})[0][0]
        predictions = predictions[predictions[:, 4] >= 0.25]
        if not len(predictions):
            return []
        categories = np.argmax(predictions[:, 5:], axis=1)
        confidence = predictions[:, 4] * predictions[:, 5 + CAT_CLASS]
        predictions = predictions[(categories == CAT_CLASS) & (confidence >= 0.30)]
        found = []
        for row in predictions:
            cx, cy, w, h = map(float, row[:4])
            x1 = max(0, (cx - w / 2 - left) / ratio) + origin[0]
            y1 = max(0, (cy - h / 2 - top) / ratio) + origin[1]
            x2 = min(image.width, (cx + w / 2 - left) / ratio) + origin[0]
            y2 = min(image.height, (cy + h / 2 - top) / ratio) + origin[1]
            if x2 > x1 and y2 > y1:
                found.append((x1, y1, x2, y2, float(row[4] * row[5 + CAT_CLASS])))
        return found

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
        native = self.native_analysis(image)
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
        boxes = native['detections']
        for x1, y1, x2, y2, confidence in unique:
            if any(self.overlaps((x1, y1, x2, y2),
                    (b['x'] * width, (1 - b['y'] - b['h']) * height,
                     (b['x'] + b['w']) * width, (1 - b['y']) * height)) for b in boxes):
                continue
            box = {'x': x1 / width, 'y': 1 - y2 / height, 'w': (x2 - x1) / width,
                   'h': (y2 - y1) / height, 'confidence': confidence, 'name': 'no reconocido'}
            if min(x2 - x1, y2 - y1) >= 40:
                pad_x, pad_y = (x2 - x1) * 0.12, (y2 - y1) * 0.12
                crop = image.crop((max(0, round(x1 - pad_x)), max(0, round(y1 - pad_y)),
                                   min(width, round(x2 + pad_x)), min(height, round(y2 + pad_y))))
                box.update(self.native_analysis(crop, classify_only=True))
            boxes.append(box)
        # Detection is unchanged. All names now come from the trained identity head.
        for box in boxes:
            x1 = box['x'] * width
            y1 = (1 - box['y'] - box['h']) * height
            x2 = (box['x'] + box['w']) * width
            y2 = (1 - box['y']) * height
            pad_x, pad_y = (x2 - x1) * 0.10, (y2 - y1) * 0.10
            crop = image.crop((max(0, round(x1 - pad_x)), max(0, round(y1 - pad_y)),
                               min(width, round(x2 + pad_x)), min(height, round(y2 + pad_y))))
            box.pop('distance', None)
            box.pop('runnerUpDistance', None)
            box.update(self.identity.predict(crop))
        return {'detections': boxes, 'milliseconds': (monotonic() - started) * 1000}

    def close(self):
        self.recognizer.stdin.close()
        try:
            self.recognizer.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.recognizer.kill()
            self.recognizer.wait()


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def read_exactly(size):
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sys.stdin.buffer.read(size - len(chunks))
        if not chunk:
            return None
        chunks.extend(chunk)
    return chunks


def main():
    engine = CatEngine(Path(sys.argv[1]))
    try:
        if '--files' in sys.argv:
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


if __name__ == '__main__':
    main()
