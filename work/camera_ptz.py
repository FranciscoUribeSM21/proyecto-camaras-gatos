import base64
from datetime import datetime, timezone
import hashlib
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
import os
from time import sleep
from uuid import uuid4
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from PyQt6.QtCore import QThread, pyqtSignal


MEDIA = 'http://www.onvif.org/ver10/media/wsdl'
PTZ = 'http://www.onvif.org/ver20/ptz/wsdl'


class CameraPTZ:
    def __init__(self, host, user, password):
        self.host = host
        self.user = user
        self.password = password
        self.profile = None

    def request(self, namespace, action, body):
        nonce = os.urandom(16)
        created = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + self.password.encode()).digest()).decode()
        nonce_text = base64.b64encode(nonce).decode()
        security = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd'
        utility = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd'
        password_type = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest'
        nonce_type = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary'
        path = '/onvif/media_service' if namespace == MEDIA else '/onvif/ptz_service'
        envelope = f'''<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
            xmlns:m="{namespace}" xmlns:tt="http://www.onvif.org/ver10/schema"
            xmlns:wsa="http://www.w3.org/2005/08/addressing">
          <s:Header>
            <wsa:Action>{namespace}/{action}</wsa:Action>
            <wsa:MessageID>urn:uuid:{uuid4()}</wsa:MessageID>
            <wsa:To>http://{self.host}:5000{path}</wsa:To>
            <wsse:Security xmlns:wsse="{security}" xmlns:wsu="{utility}">
              <wsse:UsernameToken>
                <wsse:Username>{escape(self.user)}</wsse:Username>
                <wsse:Password Type="{password_type}">{digest}</wsse:Password>
                <wsse:Nonce EncodingType="{nonce_type}">{nonce_text}</wsse:Nonce>
                <wsu:Created>{created}</wsu:Created>
              </wsse:UsernameToken>
            </wsse:Security>
          </s:Header><s:Body>{body}</s:Body>
        </s:Envelope>'''
        connection = HTTPConnection(self.host, 5000, timeout=2)
        try:
            connection.request('POST', path, envelope.encode(), {
                'Content-Type': f'application/soap+xml; charset=utf-8; action="{namespace}/{action}"',
            })
            response = connection.getresponse()
            data = response.read(65_537)
            if len(data) > 65_536 or not 200 <= response.status < 300:
                raise RuntimeError(f'La cámara rechazó el control (HTTP {response.status}).')
            if not data:
                raise RuntimeError('La cámara no confirmó la orden de movimiento.')
            root = ET.fromstring(data)
            if root.find('.//{*}Fault') is not None:
                raise RuntimeError('La cámara rechazó la orden ONVIF. Revisa el acceso NVR.')
            if root.find(f'.//{{*}}{action}Response') is None:
                raise RuntimeError('La cámara devolvió una respuesta de control inesperada.')
            return root
        finally:
            connection.close()

    def discover(self):
        root = self.request(MEDIA, 'GetProfiles', '<m:GetProfiles/>')
        self.profile = next((profile.get('token') for profile in root.findall('.//{*}Profiles')
                             if profile.find('{*}PTZConfiguration') is not None and profile.get('token')), None)
        if not self.profile:
            raise RuntimeError('La cámara no anuncia controles de movimiento.')

    def stop(self):
        token = escape(self.profile)
        try:
            return self.request(PTZ, 'Stop', f'<m:Stop><m:ProfileToken>{token}</m:ProfileToken>'
                                '<m:PanTilt>true</m:PanTilt><m:Zoom>false</m:Zoom></m:Stop>')
        except RemoteDisconnected:
            # This Yoosee firmware closes Stop requests. Zero velocity also stops PTZ.
            return self.request(PTZ, 'ContinuousMove', f'<m:ContinuousMove><m:ProfileToken>{token}</m:ProfileToken>'
                                '<m:Velocity><tt:PanTilt x="0" y="0"/><tt:Zoom x="0"/></m:Velocity>'
                                '<m:Timeout>PT0.5S</m:Timeout></m:ContinuousMove>')

    def move(self, x, y):
        token = escape(self.profile)
        try:
            self.request(PTZ, 'ContinuousMove', f'<m:ContinuousMove><m:ProfileToken>{token}</m:ProfileToken>'
                         f'<m:Velocity><tt:PanTilt x="{x}" y="{y}"/></m:Velocity>'
                         '<m:Timeout>PT0.5S</m:Timeout></m:ContinuousMove>')
            sleep(0.25)
        finally:
            # Stop is sent even when the move response is lost.
            self.stop()


class PTZTask(QThread):
    completed = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, client, direction=None, parent=None):
        super().__init__(parent)
        self.client = client
        self.direction = direction

    def run(self):
        try:
            if self.direction is None:
                self.client.discover()
                self.completed.emit('Usa las flechas para mover la cámara por pasos.')
            else:
                self.client.move(*self.direction)
                self.completed.emit('Usa las flechas para mover la cámara por pasos.')
        except (OSError, HTTPException, ET.ParseError, RuntimeError) as error:
            message = str(error) if isinstance(error, RuntimeError) else 'No se pudo comunicar con el control de la cámara.'
            self.failed.emit(message)
