"""Private-LAN inference worker. It does not open the application database or save frames."""
import base64
import hmac
import os

import cv2
import numpy as np
from flask import Flask, jsonify, request

# Importing the inference functions does not initialize the database.
from app import _get_model, _resolve_site_type, _run_inference
from site_profiles import SITE_PPE, supported

server = Flask(__name__)
server.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024

@server.before_request
def authorize():
    token = os.environ.get('OCTAVISION_PI_TOKEN', '')
    supplied = request.headers.get('Authorization', '')
    if not token:
        return jsonify(error='Pi worker token is not configured.'), 503
    if not hmac.compare_digest(supplied, 'Bearer ' + token):
        return jsonify(error='Unauthorized.'), 401

@server.get('/status')
def status():
    site_type = _resolve_site_type(request.args.get('site_type', 'construction'))
    if not site_type:
        return jsonify(error='Invalid site type.'), 400
    model, path, error = _get_model(site_type)
    if error:
        return jsonify(ready=False, site_type=site_type, error=error)
    return jsonify(ready=True, site_type=site_type, model_name='BuildVision v0.3 (construction PPE)',
                   weights_path=path, required_ppe=list(SITE_PPE[site_type]),
                   capabilities=supported(model.names, site_type))

@server.post('/infer')
def infer():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='Invalid request.'), 400
    try:
        site_type = _resolve_site_type(payload.get('site_type'))
        conf = float(payload.get('confidence', .25))
        iou = float(payload.get('iou', .45))
        if not site_type or not 0 <= conf <= 1 or not 0 <= iou <= 1:
            raise ValueError('Invalid inference settings.')
        raw = base64.b64decode(payload['image'], validate=True)
        image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError('Invalid image.')
        result, error = _run_inference(image, site_type, conf, iou, payload.get('config'))
        if error:
            return jsonify(error=error), 503
        return jsonify(result)
    except (ValueError, TypeError, KeyError):
        return jsonify(error='Invalid inference request.'), 400
    except Exception:
        server.logger.exception('Pi inference failed')
        return jsonify(error='Pi inference failed.'), 503

if __name__ == '__main__':
    if not os.environ.get('OCTAVISION_PI_TOKEN'):
        raise SystemExit('Set OCTAVISION_PI_TOKEN before starting the worker.')
    server.run(host=os.environ.get('OCTAVISION_PI_WORKER_HOST', '127.0.0.1'),
               port=int(os.environ.get('OCTAVISION_PI_WORKER_PORT', '5010')), threaded=True)
