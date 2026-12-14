"""Collect distinct cat photographs from successfully analysed frames."""
from datetime import datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from PyQt6.QtCore import QIODevice, QSaveFile
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QLabel


class AutoCapture(QLabel):
    def __init__(self, folder, parent=None):
        super().__init__(parent)
        self.folder = Path(folder)
        self.enabled = True
        self.saved_count = 0
        self.last_saved_at = None
        self.references = []
        self.empty_since = None
        self.last_observation = None
        self.candidate_count = 0
        self.count_confirmations = 0
        self.setWordWrap(True)
        self.setToolTip(str(self.folder))
        self.show_status('Esperando un gato.')

    def show_status(self, detail):
        self.setText(f'Captura automática · {self.saved_count} fotos guardadas. {detail}')

    def toggle(self):
        self.enabled = not self.enabled
        self.interrupted()
        self.show_status('Esperando un gato.' if self.enabled else 'Pausada.')

    def interrupted(self):
        # A disconnect or camera movement is not evidence that a cat has left.
        self.empty_since = None
        self.last_observation = None
        self.candidate_count = 0
        self.count_confirmations = 0

    @staticmethod
    def signature(image, box):
        width, height = image.width(), image.height()
        left = max(0, int(box['x'] * width))
        top = max(0, int((1 - box['y'] - box['h']) * height))
        right = min(width, int((box['x'] + box['w']) * width))
        bottom = min(height, int((1 - box['y']) * height))
        if right - left < 16 or bottom - top < 16:
            return None
        crop = image.copy(left, top, right - left, bottom - top).scaled(32, 32)
        gray = crop.convertToFormat(QImage.Format.Format_Grayscale8)
        data = bytes(gray.constBits().asstring(gray.sizeInBytes()))
        # 32-pixel rows have no padding in this format.
        mean = sum(data) / len(data)
        return {'pixels': tuple(value - mean for value in data),
                'center': (box['x'] + box['w'] / 2, box['y'] + box['h'] / 2)}

    @staticmethod
    def different(current, previous):
        difference = sum(abs(a - b) for a, b in zip(current['pixels'], previous['pixels'])) / (1024 * 255)
        movement = sum((a - b) ** 2 for a, b in zip(current['center'], previous['center'])) ** .5
        return difference >= .08 or movement >= .08

    def observe(self, image, boxes, now=None):
        if not self.enabled or image.isNull():
            return
        now = monotonic() if now is None else now
        if self.last_observation is not None and now - self.last_observation > 12:
            self.interrupted()
        self.last_observation = now
        if not boxes:
            if self.empty_since is None:
                self.empty_since = now
            if now - self.empty_since >= 30:
                self.references = []
            self.candidate_count = self.count_confirmations = 0
            self.show_status('Esperando un gato.')
            return
        if self.empty_since is not None and now - self.empty_since >= 30:
            self.references = []
        self.empty_since = None
        current = [signature for box in boxes if (signature := self.signature(image, box)) is not None]
        if not current:
            return
        if self.candidate_count == len(current):
            self.count_confirmations += 1
        else:
            self.candidate_count = len(current)
            self.count_confirmations = 1
        if self.last_saved_at is not None and now - self.last_saved_at < 10:
            return
        save = not self.references
        if self.references:
            remaining = list(self.references)
            changed = False
            for item in current:
                if not remaining:
                    break
                match = min(remaining, key=lambda previous: sum((a-b)**2 for a,b in zip(item['center'], previous['center'])))
                changed |= self.different(item, match)
                remaining.remove(match)
            extra_cat = len(current) > len(self.references)
            save = (self.count_confirmations >= 2) if extra_cat else changed
        if not save:
            self.show_status('Gato presente. Esperando una toma diferente.')
            return
        try:
            path = self.write_image(image)
        except OSError:
            self.show_status('No se pudo guardar. Revisa el espacio y los permisos de la carpeta.')
            return
        # Advance deduplication state only after an atomic, successful save.
        self.references = current
        self.last_saved_at = now
        self.saved_count += 1
        self.setToolTip(str(path))
        self.show_status(f'Última foto a las {datetime.now():%H:%M:%S}.')

    def write_image(self, image):
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f'{datetime.now():%Y-%m-%d_%H-%M-%S_%f}_{uuid4().hex[:8]}.jpg'
        path = self.folder / name
        output = QSaveFile(str(path))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError('Cannot open capture')
        if not image.save(output, 'JPEG', 95):
            output.cancelWriting()
            raise OSError('Cannot encode capture')
        if not output.commit():
            raise OSError('Cannot commit capture')
        return path
