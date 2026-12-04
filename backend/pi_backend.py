"""Run the full OctaVision API on the Pi with mandatory laptop-only storage."""
import os
import sys

# Set before importing app: a missing laptop must never fall back to Pi files.
os.environ['OCTAVISION_STORAGE_MODE'] = 'remote'
# This process performs its own inference, not a call to the old Pi worker.
os.environ.pop('OCTAVISION_PI_WORKER_URL', None)

import remote_storage

if __name__ == '__main__':
    try:
        remote_storage.config()
        remote_storage.request('GET','/v1/health')
        import app
        app.init_db()
    except remote_storage.StorageUnavailable as exc:
        raise SystemExit(f'Cannot start Pi backend: {exc}')
    print('OctaVision Pi backend ready. Database and evidence are on the laptop.', flush=True)
    app.app.run(host=os.environ.get('OCTAVISION_PI_BACKEND_HOST','127.0.0.1'),
                port=int(os.environ.get('OCTAVISION_PI_BACKEND_PORT','5000')),
                debug=False, threaded=True)
