# Model training

The repository does not establish that any custom model has been trained. Supply a licensed, annotated dataset with independent train, validation and test splits, preferably separated by source video or location. Check class definitions, labels, consent, license and leakage before training. Include positive and explicitly annotated missing-PPE classes where those classes can be reliably observed; absent detections are not proof of missing equipment.

Install `backend/requirements-model.txt` in a suitable environment, then run for example:

```
python training/scripts/train_model.py --data datasets/construction/data.yaml --model yolov8n.pt --name construction-v1 --epochs 80 --imgsz 640
```

Record the checkpoint checksum, dataset versions and licenses, class catalog, training parameters and hardware. Evaluate on held-out data and report per-class precision, recall, F1, mAP and latency before deployment. Never present a demo checkpoint as a custom-trained model. Datasets, weights and results are not supplied by this repository.
