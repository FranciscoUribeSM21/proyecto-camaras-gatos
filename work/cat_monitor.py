import json
from pathlib import Path
import struct
import sys
from time import monotonic

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QProcess, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtMultimedia import QVideoSink
from PyQt6.QtWidgets import QLabel, QWidget


class CatVideo(QWidget):
    """Paint the camera and detections on one surface, at the same aspect ratio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self.image = QImage()
        self.detections = []

    def videoSink(self):
        return self._sink

    def _on_frame(self, frame):
        self.image = frame.toImage() if frame.isValid() else QImage()
        self.update()

    def set_detections(self, detections):
        self.detections = detections
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.image.isNull():
            return
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRectF((self.width() - size.width()) / 2,
                        (self.height() - size.height()) / 2, size.width(), size.height())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, self.image)
        painter.setClipRect(target)
        font = self.font()
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        for box in self.detections:
            rectangle = QRectF(target.x() + box['x'] * target.width(),
                               target.y() + (1 - box['y'] - box['h']) * target.height(),
                               box['w'] * target.width(), box['h'] * target.height())
            painter.setPen(QPen(QColor('#ff3030'), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rectangle)
            text = box.get('name', 'no reconocido')
            label_width = min(target.width(), metrics.horizontalAdvance(text) + 16)
            label_height = metrics.height() + 8
            x = max(target.left(), min(rectangle.left(), target.right() - label_width))
            y = max(target.top(), rectangle.top() - label_height)
            label = QRectF(x, y, label_width, label_height)
            painter.fillRect(label, QColor('#a90000'))
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(label.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, text)


class CatMonitor(QLabel):
    def __init__(self, video):
        super().__init__('Esperando video para buscar gatos…')
        self.video = video
        self.setObjectName('cat_status')
        self.setWordWrap(True)
        self.setStyleSheet('font-size: 18px; font-weight: 600; padding: 8px;')
        folder = Path(__file__).resolve().parent
        self.report_file = folder / 'yoosee-cat-status.json'
        self.process = QProcess(self)
        self.process.setProgram(sys.executable)
        self.process.setArguments(['-X', 'utf8', str(folder / 'cat_engine.py')])
        self.process.readyReadStandardOutput.connect(self.on_result)
        self.process.errorOccurred.connect(self.on_process_error)
        self.process.finished.connect(self.on_process_finished)
        self.pending = False
        self.pending_since = 0
        self.pending_generation = 0
        self.generation = 0
        self.next_sample = 0
        self.last_frame = None
        self.last_result = None
        self.stopping = False
        self.failed = False
        self.stale = False
        self.write_report({'state': 'waiting_for_video', 'detections': []})
        self.watch = QTimer(self, interval=250)
        self.watch.timeout.connect(self.check_freshness)
        self.watch.start()
        self.process.start()

    def write_report(self, value):
        self.report_file.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def reset(self, message='Buscando gatos…'):
        self.generation += 1
        self.last_frame = self.last_result = None
        self.stale = False
        self.video.set_detections([])
        if not self.failed:
            self.setText(message)
            self.write_report({'state': 'waiting_for_video', 'detections': []})

    def accept_frame(self, frame):
        now = monotonic()
        self.last_frame = now
        self.stale = False
        if self.pending or self.failed or now < self.next_sample or self.process.state() != QProcess.ProcessState.Running:
            return
        image = self.video.image
        if image.isNull():
            return
        if image.width() > 1600:
            image = image.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, 'JPEG', 90):
            self.reset('No se pudo leer la imagen. Esperando el siguiente cuadro…')
            return
        self.pending = True
        self.pending_since = now
        self.pending_generation = self.generation
        self.next_sample = now + 0.6
        self.process.write(struct.pack('!I', data.size()) + bytes(data))

    def on_result(self):
        while not self.stopping and self.process.canReadLine():
            line = bytes(self.process.readLine())
            sent_at = self.pending_since
            valid_generation = self.pending_generation == self.generation
            self.pending = False
            try:
                result = json.loads(line)
                if result.get('error') == 'missing_model':
                    self.disable_detector('Falta el modelo de detección. Ejecuta work/download_models.py y vuelve a abrir la app.')
                    return
                if result.get('error') == 'detector_initialization':
                    self.disable_detector('No se pudo cargar el detector. Comprueba los modelos y vuelve a preparar la galería si la usas.')
                    return
                if result.get('error'):
                    raise ValueError('detector error')
                boxes = result['detections']
                identity_enabled = result.get('identity_enabled', True)
                if not isinstance(boxes, list):
                    raise ValueError('invalid detections')
                for box in boxes:
                    if any(not isinstance(box.get(key), (int, float)) or not 0 <= box[key] <= 1 for key in ('x', 'y', 'w', 'h')):
                        raise ValueError('invalid box')
                    if box.get('name') not in ('Phoebe', 'Kobe', 'María elsa', 'no reconocido'):
                        box['name'] = 'no reconocido'
            except (KeyError, ValueError, TypeError):
                self.video.set_detections([])
                self.setText('No se pudo analizar la imagen. Reintentando…')
                self.write_report({'state': 'analysis_error', 'detections': []})
                continue
            # Never apply old results after disconnecting, reconnecting or moving.
            if not valid_generation or self.last_frame is None or monotonic() - sent_at > 3:
                continue
            self.last_result = monotonic()
            self.video.set_detections(boxes)
            self.setToolTip('' if identity_enabled else
                            'La detección está activa. Prepara una galería de fotos para mostrar nombres.')
            if not boxes:
                message = 'No se ven gatos.'
            elif len(boxes) == 1:
                name = boxes[0]['name']
                message = 'Se ve un gato · no reconocido.' if name == 'no reconocido' else f'Se ve un gato · {name}.'
            else:
                message = 'Se ven gatos.'
            if boxes and not identity_enabled:
                message += ' Galería de nombres pendiente.'
            self.setText(message)
            result.update(state='analysing', message=message)
            self.write_report(result)

    def check_freshness(self):
        if self.failed:
            return
        now = monotonic()
        if self.pending and now - self.pending_since > 12:
            self.process.kill()
            self.on_process_error()
            return
        if self.last_frame is not None and now - self.last_frame > 3 and not self.stale:
            self.reset('Sin video reciente. Vuelve a conectar la cámara.')
            self.stale = True
        elif self.last_result is not None and now - self.last_result > 3:
            self.video.set_detections([])
            self.setText('Buscando gatos…')
            self.last_result = None

    def on_process_finished(self, *_):
        self.on_result()
        self.on_process_error()

    def on_process_error(self, *_):
        self.disable_detector('El detector se detuvo. Cierra y vuelve a abrir la app.')

    def disable_detector(self, message):
        if self.stopping or self.failed:
            return
        self.failed = True
        self.pending = False
        self.video.set_detections([])
        self.setText(message)
        self.write_report({'state': 'detector_error', 'detections': []})

    def stop(self):
        self.stopping = True
        self.watch.stop()
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        self.process.closeWriteChannel()
        if not self.process.waitForFinished(1000):
            self.process.kill()
            self.process.waitForFinished(500)
