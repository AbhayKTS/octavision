#!/usr/bin/env python3
"""Run a reproducible Ultralytics training job using a user-supplied dataset."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True, help='Path to a verified Ultralytics dataset YAML')
    parser.add_argument('--model', required=True, help='Pretrained checkpoint path or model name')
    parser.add_argument('--name', required=True, help='Unique run name')
    parser.add_argument('--epochs', type=int, default=80)
    parser.add_argument('--imgsz', type=int, default=640)
    parser.add_argument('--device', default=None)
    args = parser.parse_args()
    data = Path(args.data).expanduser().resolve()
    if not data.is_file():
        parser.error('dataset YAML does not exist')
    if args.epochs <= 0 or args.imgsz <= 0:
        parser.error('epochs and image size must be positive')
    try:
        from ultralytics import YOLO
    except ImportError:
        parser.error('install the project model dependencies before training')
    YOLO(args.model).train(data=str(data), epochs=args.epochs, imgsz=args.imgsz, device=args.device, project='runs/octavision', name=args.name, exist_ok=False)


if __name__ == '__main__':
    main()
