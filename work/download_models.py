"""Download and verify the public ONNX weights used by the app."""
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen


MODELS_DIR = Path(__file__).resolve().parent / 'models'
DETECTION_MODEL = MODELS_DIR / 'yolo26n.onnx'
LEGACY_DETECTION_MODEL = MODELS_DIR / 'yolov5s.onnx'
IDENTITY_MODEL = MODELS_DIR / 'resnet18-v1-7.onnx'
IDENTITY_SHA256 = '4e8f8653e7a2222b3904cc3fe8e304cd8b339ce1d05fd24688162f86fb6df52c'
DOWNLOADS = (
    (DETECTION_MODEL,
     'https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.onnx',
     '2e947b787d9e787b93a16772a5f55b1d4d8c4d86f53146149c5d6a642442d6f7'),
    (IDENTITY_MODEL,
     'https://huggingface.co/onnxmodelzoo/resnet18-v1-7/resolve/main/resnet18-v1-7.onnx',
     IDENTITY_SHA256),
)


def sha256(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def download(path, url, expected_hash):
    if path.is_file() and sha256(path) == expected_hash:
        print(f'{path.name}: verificado')
        return
    print(f'Descargando {path.name}…', flush=True)
    output = NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False)
    temporary = Path(output.name)
    try:
        request = Request(url, headers={'User-Agent': 'proyecto-camaras-gatos'})
        with output, urlopen(request, timeout=60) as response:
            copyfileobj(response, output)
        if sha256(temporary) != expected_hash:
            raise ValueError(f'La descarga de {path.name} no coincide con el SHA-256 esperado.')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for path, url, checksum in DOWNLOADS:
        download(path, url, checksum)


if __name__ == '__main__':
    main()
