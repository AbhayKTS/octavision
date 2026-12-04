"""Local MJPEG relay for a Windows webcam; no frames are stored."""
import argparse
import ipaddress
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2


class Camera:
    def __init__(self, index):
        self.lock = threading.Lock()
        self.frame = None
        self.stop = threading.Event()
        self.capture = cv2.VideoCapture(index, cv2.CAP_DSHOW) if __import__('os').name == 'nt' else cv2.VideoCapture(index)
        if not self.capture.isOpened():
            self.capture.release()
            raise RuntimeError('Cannot open webcam. Close other camera apps and check the index.')
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            while not self.stop.is_set():
                ok, frame = self.capture.read()
                if not ok:
                    with self.lock: self.frame = None
                    break
                ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                with self.lock: self.frame = encoded.tobytes() if ok else None
                self.stop.wait(.15)
        finally:
            self.capture.release()

    def latest(self):
        with self.lock: return self.frame


def make_handler(camera, allowed):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.client_address[0] not in allowed:
                self.send_error(403); return
            if self.path != '/video':
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                while not camera.stop.is_set():
                    frame = camera.latest()
                    if frame:
                        self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
                        self.wfile.flush()
                    time.sleep(.15)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-ip', required=True, help='Pi private IPv4 address')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8085)
    parser.add_argument('--camera', type=int, default=0)
    args = parser.parse_args()
    ip = ipaddress.ip_address(args.allow_ip)
    if ip.version != 4 or not ip.is_private or ip.is_loopback:
        parser.error('--allow-ip must be the Pi private IPv4 address')
    camera = Camera(args.camera)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(camera, {str(ip), '127.0.0.1'}))
    server.daemon_threads = True
    print(f'Webcam relay: http://LAPTOP_IP:{args.port}/video (allowed Pi: {ip})', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        camera.stop.set()
        server.server_close()


if __name__ == '__main__': main()
