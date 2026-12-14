import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, str(Path(__file__).parent))
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QImage
from PyQt6.QtMultimedia import QVideoFrame
from PyQt6.QtWidgets import QApplication
from yoosee_player import CameraWindow


def require(condition, detail='Check failed'):
    if not condition:
        raise AssertionError(detail)


def main():
    folder = Path(__file__).parent
    root = Path.home() / 'Desktop/Proyecto camaras/fotos originales'
    app = QApplication([])
    window = CameraWindow([{'address': '192.168.1.50', 'port': 554}], folder / 'cat-ui-test-status.txt')
    window.auto_capture.enabled = False
    window.show()
    cases = [
        ('empty', next((root/'patio sin gatos').glob('*.jpg')), 0, None),
        ('known', root/'Pheobe/2026-12-13_14-50-03_856626_346dc8d9.jpg', 1, 'Phoebe'),
        ('multiple', root/'varios/2026-12-13_15-12-14_284246_20b1f0d4.jpg', 2, None),
    ]
    # Resolve the original suffixes without relying on manual transcription.
    cases[1] = ('known', next((root/'Pheobe').glob('2026-12-13_14-50-03*')), 1, 'Phoebe')
    cases[2] = ('multiple', next((root/'varios').glob('2026-12-13_15-12-14*')), 2, None)
    outcome = []
    index = 0
    started = monotonic()
    frame = None
    sent = False
    waiting_stale = False
    failed = False

    def finish(error=None):
        nonlocal failed
        failed = bool(error)
        timer.stop()
        (folder/'cat-ui-check.json').write_text(json.dumps({'passed': not failed, 'error': error, 'cases': outcome}, ensure_ascii=False, indent=2))
        window.close()
        app.quit()

    def advance():
        nonlocal index, sent, frame, waiting_stale
        try:
            if monotonic() - started > 35:
                raise AssertionError('UI integration timed out: ' + window.cat_monitor.text())
            if waiting_stale:
                if not window.video.detections and window.cat_monitor.stale:
                    outcome.append({'case': 'stale', 'message': window.cat_monitor.text(), 'boxes': 0})
                    finish()
                return
            name, path, minimum, expected_name = cases[index]
            if not sent:
                window.cat_monitor.reset()
                window.playing = True
                frame = QVideoFrame(QImage(str(path)))
                require(frame.isValid(), str(path))
                window.video.videoSink().setVideoFrame(frame)
                sent = True
                return
            # Keep this test scene fresh, as a real streaming camera would.
            window.video.videoSink().setVideoFrame(QVideoFrame(QImage(str(path))))
            if window.cat_monitor.last_result is None:
                return
            boxes = window.video.detections
            if minimum == 0:
                require(not boxes, boxes)
                require(window.cat_monitor.text() == 'No se ven gatos.')
            else:
                require(len(boxes) >= minimum, boxes)
                if expected_name:
                    require(any(b['name'] == expected_name for b in boxes), boxes)
                if minimum > 1:
                    require(window.cat_monitor.text() == 'Se ven gatos.')
            outcome.append({'case': name, 'message': window.cat_monitor.text(), 'boxes': boxes})
            window.grab().save(str(folder/f'cat-ui-{name}.png'))
            if name == 'known':
                with TemporaryDirectory(dir=folder, prefix='cat-capture-check-') as temporary:
                    prior_root = window.capture_root
                    window.capture_root = Path(temporary)
                    photo = window.save_snapshot('fotos no verificadas')
                    require(photo.parent == Path(temporary) / 'fotos no verificadas')
                    saved = QImage(str(photo))
                    original = QImage(str(path))
                    require(saved.size() == original.size())
                    window.capture_root = prior_root
                window.expand_button.click()
                app.processEvents()
                require(window.isMaximized())
                require(window.cat_monitor.isVisible())
                require(all(b.isVisible() for b in window.capture_buttons + window.ptz_buttons))
                window.expand_button.click()
            index += 1
            sent = False
            if index == len(cases):
                waiting_stale = True
        except Exception as error:
            finish(repr(error))

    timer = QTimer(interval=100)
    timer.timeout.connect(advance)
    timer.start()
    app.exec()
    return int(failed)

if __name__ == '__main__':
    raise SystemExit(main())
