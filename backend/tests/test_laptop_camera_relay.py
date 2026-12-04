import importlib.util
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from http.server import ThreadingHTTPServer

spec = importlib.util.spec_from_file_location('laptop_camera_relay', Path(__file__).resolve().parents[2] / 'tools' / 'laptop_camera_relay.py')
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)


class FakeCamera:
    def __init__(self): self.stop = threading.Event()
    def latest(self): return b'fake-jpeg'


class RelayTest(unittest.TestCase):
    def test_stream_and_access_control(self):
        cam = FakeCamera()
        server = ThreadingHTTPServer(('127.0.0.1', 0), relay.make_handler(cam, {'127.0.0.1'}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urlopen(f'http://127.0.0.1:{server.server_port}/video', timeout=3) as response:
                self.assertIn('multipart/x-mixed-replace', response.headers['Content-Type'])
                self.assertIn(b'fake-jpeg', response.read(80))
            with self.assertRaises(HTTPError) as error:
                urlopen(f'http://127.0.0.1:{server.server_port}/unknown', timeout=3)
            self.assertEqual(error.exception.code, 404)
        finally:
            cam.stop.set(); server.shutdown(); server.server_close()

        server = ThreadingHTTPServer(('127.0.0.1', 0), relay.make_handler(cam, {'192.168.1.99'}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(HTTPError) as error:
                urlopen(f'http://127.0.0.1:{server.server_port}/video', timeout=3)
            self.assertEqual(error.exception.code, 403)
        finally:
            server.shutdown(); server.server_close()
