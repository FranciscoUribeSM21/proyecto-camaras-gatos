from pathlib import Path
from tempfile import TemporaryDirectory
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtWidgets import QApplication
from auto_capture import AutoCapture


def require(value, message):
    if not value:
        raise RuntimeError(message)


def scene(changed=False, background='white'):
    image = QImage(1280, 720, QImage.Format.Format_RGB32)
    image.fill(QColor(background))
    painter = QPainter(image)
    for x in range(128, 384, 16):
        for y in range(144, 432, 16):
            color = 'black' if ((x // 16 + y // 16) % 2 == 0) != changed else 'gray'
            painter.fillRect(x, y, 16, 16, QColor(color))
    painter.end()
    return image


def main():
    app = QApplication([])
    box = {'x': .1, 'y': .4, 'w': .2, 'h': .4}
    second = {'x': .6, 'y': .4, 'w': .2, 'h': .4}
    with TemporaryDirectory() as temporary:
        capture = AutoCapture(Path(temporary) / 'captures')
        capture.observe(scene(), [], now=0)
        require(capture.saved_count == 0, 'Empty scene must not save')
        capture.observe(scene(), [box], now=5)
        require(capture.saved_count == 1, 'First cat must save')
        image = QImage(str(next(capture.folder.glob('*.jpg'))))
        require(image.size() == scene().size(), 'Save must retain full frame resolution')
        capture.observe(scene(True), [box], now=10)
        require(capture.saved_count == 1, 'Minimum 10 second cooldown')
        capture.observe(scene(), [box], now=15)
        capture.observe(scene(background='red'), [box], now=20)
        require(capture.saved_count == 1, 'Identical cat and background motion must not save')
        capture.observe(scene(True), [box], now=25)
        require(capture.saved_count == 2, 'New pose must save')
        capture.observe(scene(True), [box, second], now=35)
        require(capture.saved_count == 2, 'Additional cat needs confirmation')
        capture.observe(scene(True), [box, second], now=40)
        require(capture.saved_count == 3, 'Confirmed additional cat must save')
        for now in range(45, 76, 5):
            capture.observe(scene(), [], now=now)
        capture.observe(scene(True), [box], now=80)
        require(capture.saved_count == 4, 'New visit after 30 seconds empty must save')
        capture.interrupted()
        capture.observe(scene(True), [box], now=100)
        require(capture.saved_count == 4, 'Reconnect must retain duplicate suppression')
        capture.toggle()
        capture.observe(scene(), [box], now=110)
        require(capture.saved_count == 4, 'Paused mode must not save')
        capture.toggle()
        original_writer = capture.write_image
        def fail(image):
            raise OSError('Simulated disk error')
        capture.write_image = fail
        capture.observe(scene(), [box], now=120)
        require(capture.saved_count == 4, 'Failed write must not advance state')
        capture.write_image = original_writer
        capture.observe(scene(), [box], now=125)
        require(capture.saved_count == 5, 'Failed write must remain retryable')
        require(len(list(capture.folder.glob('*.jpg'))) == 5, 'Every count must correspond to a saved file')
    print('PASS auto capture: empty, first cat, full frame, cooldown, duplicate/background suppression, pose, additional cat, new visit, reconnect, pause and disk retry')

if __name__ == '__main__':
    main()
