"""Run the existing YOLOv5s model on a CPU without installing PyTorch."""

from hashlib import file_digest
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from PIL import Image, ImageOps

from .inspection_image import annotate_inspection


MODEL_URL = 'https://github.com/ultralytics/yolov5/releases/download/v7.0/yolov5s.onnx'
MODEL_SIZE = 14698981
MODEL_SHA256 = '8bc25a47abdbe2fd23e30eb948746bf856b031ea3cc815166687f52db9f8c659'
COCO_EQUIPMENT = {63: 'laptop', 64: 'mouse', 66: 'keyboard'}
IMAGE_SIZE = 640
MIN_CONFIDENCE = 0.25
CANDIDATE_CONFIDENCE = 0.01
NMS_IOU = 0.45


def valid_model(path):
    if not path.is_file() or path.stat().st_size != MODEL_SIZE:
        return False
    with path.open('rb') as model:
        return file_digest(model, 'sha256').hexdigest() == MODEL_SHA256


def prepare_model(path):
    path = Path(path)
    if valid_model(path):
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        pending = Path(output.name)
        try:
            with urlopen(MODEL_URL, timeout=15) as response:
                remaining = MODEL_SIZE + 1
                while remaining and (chunk := response.read(min(remaining, 65536))):
                    output.write(chunk)
                    remaining -= len(chunk)
            output.close()
            if not valid_model(pending):
                raise ValueError('The downloaded YOLOv5s model did not match its expected size and SHA-256.')
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    return path


def suppress_duplicates(boxes, cv2):
    if not len(boxes):
        return boxes
    rectangles = boxes[:, :4].copy()
    rectangles[:, 2:] -= rectangles[:, :2]
    selected = cv2.dnn.NMSBoxesBatched(
        rectangles.tolist(), boxes[:, 4].tolist(), boxes[:, 5].astype(int).tolist(),
        CANDIDATE_CONFIDENCE, NMS_IOU,
    )
    return boxes[list(selected)]


def detect_view(frame, model, cv2, np):
    scale = IMAGE_SIZE / max(frame.size)
    width, height = (round(dimension * scale) for dimension in frame.size)
    width, height = max(1, width), max(1, height)
    left, top = (IMAGE_SIZE - width) // 2, (IMAGE_SIZE - height) // 2
    resized = cv2.resize(np.asarray(frame), (width, height))
    padded = np.full((IMAGE_SIZE, IMAGE_SIZE, 3), 114, dtype=np.uint8)
    padded[top:top + height, left:left + width] = resized
    model.setInput(cv2.dnn.blobFromImage(padded, scalefactor=1 / 255))
    prediction = model.forward()[0]
    class_scores = prediction[:, 5:]
    classes = class_scores.argmax(axis=1)
    scores = prediction[:, 4] * class_scores.max(axis=1)
    eligible = (
        np.isin(classes, tuple(COCO_EQUIPMENT)) &
        ((scores > MIN_CONFIDENCE) | ((classes == 63) & (scores > CANDIDATE_CONFIDENCE)))
    )
    coordinates = prediction[eligible, :4].copy()
    centers = coordinates[:, :2].copy()
    halves = coordinates[:, 2:] / 2
    coordinates[:, :2] = centers - halves
    coordinates[:, 2:] = centers + halves
    boxes = suppress_duplicates(np.column_stack((coordinates, scores[eligible], classes[eligible])), cv2)
    boxes[:, :4] = np.rint((boxes[:, :4] - (left, top, left, top)) / scale)
    boxes[:, :4] = boxes[:, :4].clip(0, (*frame.size, *frame.size))
    return boxes


def analyze(photo, model_path, registry_path):
    import cv2
    import numpy as np

    from .vr_tags import find_vr_tags, read_registry

    model = cv2.dnn.readNetFromONNX(str(prepare_model(model_path)))
    with Image.open(BytesIO(photo)) as source:
        image = ImageOps.exif_transpose(source).convert('RGB')
    original = detect_view(image, model, cv2, np)
    rotated = detect_view(image.transpose(Image.Transpose.ROTATE_90), model, cv2, np)
    left, top, right, bottom = rotated[:, :4].T
    rotated[:, :4] = np.column_stack((image.width - bottom, left, image.width - top, right))
    boxes = np.concatenate((original, rotated))
    positions = boxes[:, :4] / (*image.size, *image.size)
    left, top, right, bottom = positions.T
    width, height = right - left, bottom - top
    near_edge = (left <= 0.01) | (top <= 0.01) | (right >= 0.99) | (bottom >= 0.99)
    keep = (width > 0) & (height > 0) & ~(near_edge & (width * height <= 0.0025))

    detections, candidates = [], []
    for left, top, right, bottom, score, class_id in suppress_duplicates(boxes[keep], cv2).tolist():
        box = {
            'label': COCO_EQUIPMENT[int(class_id)],
            'confidence': round(score, 4 if score > MIN_CONFIDENCE else 6),
            'bbox': [left / image.width, top / image.height, right / image.width, bottom / image.height],
        }
        if score > MIN_CONFIDENCE:
            detections.append(box)
        elif len(candidates) < 10:
            candidates.append(box)

    vr_tags = find_vr_tags(photo, read_registry(registry_path))
    return detections, candidates, vr_tags, annotate_inspection(image, detections, candidates, vr_tags)
