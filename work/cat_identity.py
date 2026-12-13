"""Build and use a portable gallery of ResNet-18 image features."""
import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import onnx
import onnxruntime as ort
from PIL import Image, ImageOps

from download_models import IDENTITY_MODEL, IDENTITY_SHA256, sha256


PORTABLE_GALLERY = Path(__file__).resolve().with_name('cat_gallery_portable.json')
CAT_FOLDERS = {'Phoebe': ('Phoebe', 'Pheobe'), 'Kobe': ('Kobe',), 'María elsa': ('María elsa',)}
UNKNOWN_NAME = 'no reconocido'
FEATURE_SIZE = 512
GALLERY_VERSION = 1
MIN_REFERENCES = 2


class CatFeatures:
    def __init__(self):
        if sha256(IDENTITY_MODEL) != IDENTITY_SHA256:
            raise ValueError('Modelo de identidad inválido. Ejecuta work/download_models.py.')
        model = onnx.load(IDENTITY_MODEL)
        # Expose the pooled features before the ImageNet classifier.
        pool, = [node for node in model.graph.node if node.op_type == 'GlobalAveragePool']
        self.output = pool.output[0]
        del model.graph.output[:]
        model.graph.output.append(onnx.helper.make_tensor_value_info(
            self.output, onnx.TensorProto.FLOAT, [None, FEATURE_SIZE, 1, 1]))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(model.SerializeToString(), sess_options=options,
                                           providers=['CPUExecutionProvider'])
        self.input = self.session.get_inputs()[0].name

    def encode(self, image):
        image = ImageOps.exif_transpose(image).convert('RGB')
        scale = 256 / min(image.size)
        image = image.resize(tuple(round(length * scale) for length in image.size), Image.Resampling.BILINEAR)
        left, top = (image.width - 224) // 2, (image.height - 224) // 2
        image = image.crop((left, top, left + 224, top + 224))
        pixels = np.asarray(image, dtype=np.float32) / 255
        pixels -= np.array([0.485, 0.456, 0.406], dtype=np.float32)
        pixels /= np.array([0.229, 0.224, 0.225], dtype=np.float32)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        vector = self.session.run([self.output], {self.input: tensor})[0].reshape(FEATURE_SIZE)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError('El modelo produjo una referencia inválida.')
        return vector / norm


class CatIdentity:
    def __init__(self, gallery):
        data = json.loads(gallery.read_text(encoding='utf-8'))
        if data['version'] != GALLERY_VERSION or data['model_sha256'] != IDENTITY_SHA256:
            raise ValueError('Galería incompatible. Vuelve a prepararla con cat_identity.py.')
        self.references = {}
        for name in CAT_FOLDERS:
            vectors = np.asarray(data['references'][name], dtype=np.float32)
            if (vectors.ndim != 2 or vectors.shape[1] != FEATURE_SIZE or len(vectors) < MIN_REFERENCES
                    or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4)):
                raise ValueError(f'Referencias inválidas para {name}.')
            self.references[name] = vectors
        self.features = CatFeatures()

    def identify(self, image):
        query = self.features.encode(image)
        scores = []
        for name, vectors in self.references.items():
            distances = np.clip(1 - vectors @ query, 0, 2)
            nearest = np.partition(distances, MIN_REFERENCES - 1)[:MIN_REFERENCES]
            scores.append((float(nearest.mean()), name))
        (best, name), (second, _), _ = sorted(scores)
        if best <= 0.20 and second - best >= 0.05 and best <= second * 0.80:
            return {'name': name}
        return {'name': UNKNOWN_NAME}


def prepare_gallery(root, output):
    features = CatFeatures()
    references = {}
    for name, aliases in CAT_FOLDERS.items():
        images = sorted(path for alias in aliases if (root / alias).is_dir()
                        for path in (root / alias).iterdir()
                        if path.is_file() and path.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp'})
        if len(images) < MIN_REFERENCES:
            raise ValueError(f'Se necesitan al menos {MIN_REFERENCES} fotos recortadas de {name} en {root}.')
        references[name] = []
        for path in images:
            with Image.open(path) as image:
                references[name].append(features.encode(image).tolist())

    gallery = {'version': GALLERY_VERSION, 'model_sha256': IDENTITY_SHA256, 'references': references}
    stream = NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent,
                                prefix='.cat-gallery-', suffix='.tmp', delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(gallery, stream, ensure_ascii=False, allow_nan=False)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {name: len(vectors) for name, vectors in references.items()}


def main():
    parser = argparse.ArgumentParser(description='Construye una galería local con fotos recortadas de cada gato.')
    parser.add_argument('fotos', type=Path)
    parser.add_argument('--salida', type=Path, default=PORTABLE_GALLERY)
    args = parser.parse_args()
    try:
        counts = prepare_gallery(args.fotos, args.salida)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(f'Galería guardada en {args.salida}')
    for name, count in counts.items():
        print(f'{name}: {count} referencias')


if __name__ == '__main__':
    main()
