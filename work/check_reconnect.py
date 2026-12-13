from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
sys.path.insert(0, str(Path(__file__).parent))
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QImage
from PyQt6.QtMultimedia import QMediaPlayer, QVideoFrame
from PyQt6.QtWidgets import QApplication
from yoosee_player import CameraWindow


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


class Player:
    def __init__(self):
        self.url = QUrl()
        self.play_count = 0
    def stop(self): pass
    def setSource(self, url): self.url = QUrl(url)
    def play(self): self.play_count += 1
    def error(self): return QMediaPlayer.Error.ResourceError


def main():
    app = QApplication([])
    with TemporaryDirectory(prefix='camera-reconnect-') as temp:
        window = CameraWindow([{'address':'192.168.1.50','port':554}],Path(temp)/'status.txt')
        window.player = Player()
        window.run_ptz_task = lambda: None
        window.password.setText('test-key')
        window.start()
        frame = QVideoFrame(QImage(640,360,QImage.Format.Format_RGB32))
        window.on_frame(frame)
        require(window.playing, 'Initial frame must establish connection')
        window.video.set_detections([{'x':0.1,'y':0.1,'w':0.1,'h':0.1,'name':'Phoebe'}])
        window.on_error()
        require(window.reconnect_timer.isActive(), 'Disconnect must schedule retry')
        require(not window.playing and not window.video.detections, 'Disconnect must clear detections')
        require(all(not b.isEnabled() for b in window.capture_buttons+window.ptz_buttons), 'Controls must be disabled without video')
        require(window.reconnect_url.password() == 'test-key', 'Retry must retain the existing key in memory')
        window.reconnect_timer.stop()
        window.reconnect()
        require(window.player.play_count == 2, 'Retry must start player')
        require(window.player.url.password() == 'test-key', 'Retry must authenticate')
        window.on_frame(frame)
        require(window.playing and not window.reconnect_timer.isActive(), 'New frame must restore live state')
        window.last_frame_time = monotonic()-9
        window.check_stream()
        require(window.reconnect_timer.isActive(), 'Silent video stall must schedule retry')
        window.reconnect_timer.stop()
        window.reconnect()
        window.try_next_path()
        window.try_next_path()
        require(window.reconnect_timer.isActive(), 'Exhausted stream paths must schedule another retry')
        require(window.reconnect_timer.interval() == 6000, 'Repeated failure must back off')
        window.close()
        require(not window.reconnect_timer.isActive(), 'Close must stop retrying')
        require('test-key' not in (Path(temp)/'status.events.jsonl').read_text(), 'Key must never be logged')
        print('PASS: disconnect, key reuse, recovery, stale video, backoff, controls, close, sanitized events')
    return 0

if __name__=='__main__':raise SystemExit(main())
