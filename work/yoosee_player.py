import ipaddress
import json
import os
from datetime import datetime
from pathlib import Path
import sys
from time import monotonic
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtCore import QEvent, QIODevice, QSaveFile, QStandardPaths, QTimer, QUrl
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtWidgets import QApplication, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from camera_ptz import CameraPTZ, PTZTask
from cat_monitor import CatMonitor, CatVideo
from auto_capture import AutoCapture


class CameraWindow(QWidget):
    def __init__(self, candidates, status_file):
        super().__init__()
        self.status_file = status_file
        self.setWindowTitle('Cámara · Gatos')
        self.resize(900, 720)
        self.ptz = None
        self.ptz_task = None
        self.closing = False
        self.last_frame_time = None
        self.capture_names = ('fotos no verificadas',)
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        self.capture_root = (Path(desktop) if desktop else Path.home() / 'Desktop') / 'Proyecto camaras'

        self.address = QComboBox()
        self.address.setEditable(True)
        self.address.addItems([f"{device['address']}:{device['port']}" for device in candidates])
        if len(candidates) != 1:
            self.address.setEditText('')
        self.address.lineEdit().setPlaceholderText('Ejemplo 192.168.100.50')
        self.user = QLineEdit('admin')
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.button = QPushButton('Ver cámara')
        self.status = QLabel('Ingresa la clave que configuraste en Conexión NVR.' if len(candidates) == 1 else 'Ingresa la IP de la cámara y la clave de Conexión NVR.')
        self.status.setWordWrap(True)
        form = QFormLayout()
        form.addRow('IP de la cámara', self.address)
        form.addRow('Usuario NVR', self.user)
        form.addRow('Clave NVR', self.password)
        self.connection_panel = QWidget()
        connection_layout = QVBoxLayout(self.connection_panel)
        connection_layout.setContentsMargins(0, 0, 0, 0)
        connection_layout.addLayout(form)
        connection_layout.addWidget(self.button)

        self.expand_button = QPushButton('Ampliar cámara')
        self.expand_button.clicked.connect(self.toggle_camera_size)
        view_bar = QHBoxLayout()
        view_bar.addWidget(self.status, stretch=1)
        view_bar.addWidget(self.expand_button)

        self.video = CatVideo()
        self.video.setMinimumSize(320, 150)
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video.setStyleSheet('background: black')
        self.player = QMediaPlayer(self)
        self.player.setVideoSink(self.video.videoSink())
        self.cat_monitor = CatMonitor(self.video)
        self.timeout = QTimer(self, singleShot=True)
        self.timeout.setInterval(15000)
        self.timeout.timeout.connect(self.try_next_path)
        self.reconnect_timer = QTimer(self, singleShot=True)
        self.reconnect_timer.timeout.connect(self.reconnect)
        self.reconnect_url = QUrl()
        self.reconnect_attempts = 0
        self.player.errorOccurred.connect(self.on_error)
        self.video.videoSink().videoFrameChanged.connect(self.on_frame)
        self.button.clicked.connect(self.start)
        self.password.returnPressed.connect(self.button.click)

        self.ptz_buttons = []
        controls = QGridLayout()
        controls.setColumnStretch(0, 1)
        controls.setColumnStretch(4, 1)
        for label, name, row, column, direction in (
            ('↑ Arriba', 'up', 0, 2, (0, 0.5)),
            ('← Izquierda', 'left', 1, 1, (-0.5, 0)),
            ('Derecha →', 'right', 1, 3, (0.5, 0)),
            ('↓ Abajo', 'down', 2, 2, (0, -0.5)),
        ):
            button = QPushButton(label)
            button.setObjectName(f'ptz_{name}')
            button.setEnabled(False)
            button.clicked.connect(lambda checked=False, direction=direction: self.move_camera(direction))
            controls.addWidget(button, row, column)
            self.ptz_buttons.append(button)
        self.ptz_status = QLabel('Conecta la cámara para habilitar el movimiento.')
        self.ptz_status.setWordWrap(True)

        self.capture_buttons = []
        capture_row = QHBoxLayout()
        for name in self.capture_names:
            capture_button = QPushButton('Tomar foto')
            capture_button.setMinimumHeight(34)
            capture_button.setToolTip(f'Guardar la imagen actual en {name}')
            capture_button.setEnabled(False)
            capture_button.clicked.connect(lambda checked=False, name=name: self.save_snapshot(name))
            capture_row.addWidget(capture_button)
            self.capture_buttons.append(capture_button)
        self.capture_status = QLabel('Las capturas van a fotos no verificadas. Después clasifica el original y su recorte.')
        self.capture_status.setWordWrap(True)
        self.capture_status.setToolTip(str(self.capture_root))
        self.auto_capture = AutoCapture(self.capture_root / 'capturas automáticas', self)
        self.cat_monitor.analysed.connect(self.auto_capture.observe)
        self.cat_monitor.interrupted.connect(self.auto_capture.interrupted)
        self.auto_button = QPushButton('Pausar captura automática')
        self.auto_button.clicked.connect(self.toggle_auto_capture)
        capture_row.addWidget(self.auto_button)
        self.frame_watch = QTimer(self, interval=1000)
        self.frame_watch.timeout.connect(self.update_capture_buttons)
        self.frame_watch.timeout.connect(self.check_stream)
        self.frame_watch.start()

        layout = QVBoxLayout(self)
        layout.addWidget(self.connection_panel)
        layout.addLayout(view_bar)
        layout.addWidget(self.video, stretch=1)
        layout.addWidget(QLabel('Capturas pendientes de clasificar'))
        layout.addLayout(capture_row)
        layout.addWidget(self.capture_status)
        layout.addWidget(self.auto_capture)
        layout.addLayout(controls)
        layout.addWidget(self.ptz_status)
        layout.addWidget(self.cat_monitor)
        self.source = None
        self.path = None
        self.playing = False
        self.password.setFocus() if len(candidates) == 1 else self.address.setFocus()
        self.write_status('waiting_for_password' if len(candidates) == 1 else 'waiting_for_address')

    def write_status(self, state):
        self.status_file.write_text(state)
        # Log only state and error enum: multimedia error text may contain the RTSP key.
        event = {'time': datetime.now().isoformat(timespec='seconds'),
                 'state': state, 'error': self.player.error().name}
        with self.status_file.with_suffix('.events.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps(event) + '\n')

    def toggle_auto_capture(self):
        self.auto_capture.toggle()
        self.auto_button.setText('Pausar captura automática' if self.auto_capture.enabled else 'Activar captura automática')

    def start(self):
        address, separator, port = self.address.currentText().strip().partition(':')
        try:
            host = str(ipaddress.IPv4Address(address))
            port = int(port) if separator else 554
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            self.status.setText('Ingresa una dirección IPv4 de la cámara.')
            return
        if not self.password.text() or not self.user.text().strip():
            self.status.setText('Ingresa el usuario y la clave de Conexión NVR.')
            return
        self.reconnect_timer.stop()
        self.reconnect_url = QUrl()
        self.reconnect_attempts = 0
        self.source = QUrl()
        self.source.setScheme('rtsp')
        self.source.setHost(host)
        self.source.setPort(port)
        self.source.setUserName(self.user.text().strip())
        self.source.setPassword(self.password.text())
        self.ptz = CameraPTZ(host, self.user.text().strip(), self.password.text())
        self.password.clear()
        self.path = None
        self.playing = False
        self.last_frame_time = None
        self.cat_monitor.reset()
        self.update_capture_buttons()
        self.set_ptz_enabled(False)
        self.button.setEnabled(False)
        self.write_status('connecting')
        self.try_next_path()

    def try_next_path(self):
        self.timeout.stop()
        if self.source is None:
            return
        if self.path == '/onvif2':
            self.source = None
            self.player.stop()
            self.player.setSource(QUrl())
            if not self.reconnect_url.isEmpty():
                self.schedule_reconnect()
                return
            self.status.setText('La cámara no entregó video. Revisa la IP, el usuario y la clave de Conexión NVR.')
            self.button.setEnabled(True)
            self.password.setFocus()
            self.write_status('failed')
            return
        self.path = '/onvif1' if self.path is None else '/onvif2'
        self.source.setPath(self.path)
        self.status.setText(f'Conectando por {self.path}…')
        self.player.setSource(self.source)
        self.player.play()
        self.timeout.start()

    def on_error(self, *_):
        if not self.playing and self.source is not None:
            QTimer.singleShot(0, self.try_next_path)
        elif self.playing:
            self.write_status('interrupted')
            self.schedule_reconnect()

    def schedule_reconnect(self):
        if self.closing or self.reconnect_timer.isActive() or self.reconnect_url.isEmpty():
            return
        self.timeout.stop()
        self.playing = False
        self.source = None
        self.last_frame_time = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.cat_monitor.reset('Se interrumpió el video. Reconectando automáticamente…')
        self.status.setText('Se cortó el video. Intentando reconectar…')
        self.button.setEnabled(True)
        self.set_ptz_enabled(False)
        self.update_capture_buttons()
        delay = min(3000 * 2 ** min(self.reconnect_attempts, 4), 30000)
        self.reconnect_attempts += 1
        self.write_status('reconnecting')
        self.reconnect_timer.start(delay)

    def reconnect(self):
        if self.closing or self.reconnect_url.isEmpty():
            return
        self.source = QUrl(self.reconnect_url)
        self.path = None
        self.write_status('connecting')
        self.try_next_path()

    def check_stream(self):
        if self.playing and self.last_frame_time is not None and monotonic() - self.last_frame_time > 8:
            self.write_status('stalled')
            self.schedule_reconnect()

    def on_frame(self, frame):
        if not frame.isValid():
            return
        self.last_frame_time = monotonic()
        if self.source is not None and not self.playing:
            self.playing = True
            self.timeout.stop()
            self.reconnect_timer.stop()
            self.reconnect_url = QUrl(self.source)
            self.reconnect_attempts = 0
            self.source = None
            self.status.setText('Video en vivo')
            self.button.setEnabled(True)
            self.write_status('playing')
            self.run_ptz_task()
        self.update_capture_buttons()
        if self.playing:
            self.cat_monitor.accept_frame(frame)

    def toggle_camera_size(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, 'connection_panel'):
            expanded = self.isMaximized() or self.isFullScreen()
            self.connection_panel.setVisible(not expanded)
            self.expand_button.setText('Restaurar tamaño' if expanded else 'Ampliar cámara')
        super().changeEvent(event)

    def update_capture_buttons(self):
        fresh = self.playing and self.last_frame_time is not None and monotonic() - self.last_frame_time < 3
        for button in self.capture_buttons:
            button.setEnabled(fresh)

    def save_snapshot(self, name):
        self.update_capture_buttons()
        if name not in self.capture_names:
            return
        if not self.capture_buttons[0].isEnabled():
            self.capture_status.setText('Espera a recibir video en vivo para guardar una foto.')
            return
        image = self.video.videoSink().videoFrame().toImage()
        if image.isNull():
            self.capture_status.setText('No se pudo leer la imagen. Vuelve a intentarlo.')
            return
        folder = self.capture_root / name
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.capture_status.setText(f'No se pudo crear la carpeta {name}. Revisa los permisos del Escritorio.')
            return
        stamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')
        path = folder / f'{stamp}_{uuid4().hex[:8]}.jpg'
        output = QSaveFile(str(path))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            self.capture_status.setText(f'No se pudo guardar en {name}. Revisa los permisos del Escritorio.')
            return
        if not image.save(output, 'JPEG', 95):
            output.cancelWriting()
            self.capture_status.setText('No se pudo generar la foto. Vuelve a intentarlo.')
            return
        if not output.commit():
            self.capture_status.setText(f'No se pudo terminar de guardar la foto en {name}.')
            return
        self.capture_status.setText(f'Foto guardada en {name} · {datetime.now():%H:%M:%S}')
        self.capture_status.setToolTip(str(path))
        return path

    def set_ptz_enabled(self, enabled):
        for button in self.ptz_buttons:
            button.setEnabled(enabled)

    def run_ptz_task(self, direction=None):
        if self.ptz_task and self.ptz_task.isRunning():
            return
        self.set_ptz_enabled(False)
        self.button.setEnabled(False)
        self.ptz_status.setText('Consultando controles…' if direction is None else 'Moviendo cámara…')
        self.ptz_task = PTZTask(self.ptz, direction, self)
        self.ptz_task.completed.connect(self.ptz_status.setText)
        self.ptz_task.failed.connect(self.ptz_status.setText)
        self.ptz_task.finished.connect(self.on_ptz_finished)
        self.ptz_task.start()

    def on_ptz_finished(self):
        task = self.ptz_task
        self.ptz_task = None
        task.deleteLater()
        self.set_ptz_enabled(self.playing and self.ptz is not None and self.ptz.profile is not None)
        self.button.setEnabled(True)
        if self.closing:
            self.close()

    def move_camera(self, direction):
        if self.playing and self.ptz and self.ptz.profile:
            self.cat_monitor.reset()
            self.run_ptz_task(direction)

    def closeEvent(self, event):
        self.reconnect_timer.stop()
        self.timeout.stop()
        if self.ptz_task and self.ptz_task.isRunning():
            self.closing = True
            self.setEnabled(False)
            event.ignore()
            return
        self.cat_monitor.stop()
        if self.playing:
            self.write_status('played_and_closed')
        else:
            self.write_status('closed')
        super().closeEvent(event)


def main():
    folder = Path(__file__).parent
    sys.path.insert(0, str(folder))
    candidates = json.loads((folder / 'yoosee-discovery.json').read_text())['candidates']
    key = sys.stdin.readline().removesuffix('\n') if os.environ.get('YOOSEE_USE_KEY_PIPE') else ''
    app = QApplication([])
    window = CameraWindow(candidates, folder / 'yoosee-status.txt')
    window.show()
    window.raise_()
    window.activateWindow()
    if key and len(candidates) == 1:
        window.password.setText(key)
        QTimer.singleShot(0, window.start)
        del key
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
