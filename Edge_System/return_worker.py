"""Analyze one inspection with YOLOv5 and registered VR asset tags."""

import argparse
import json
import os
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from time import perf_counter

import requests

from vr_tags import find_vr_tags, read_registry, register_asset


ROOT = Path(__file__).resolve().parent
YOLO_DIR = ROOT / 'YOLOv5'
EQUIPMENT = ('laptop', 'keyboard', 'mouse')
MIN_CONFIDENCE = 0.25
LAPTOP_CANDIDATE_CONFIDENCE = 0.01
MAX_LAPTOP_CANDIDATES = 10
NMS_IOU = 0.45
EDGE_FRACTION = 0.01
SMALL_BOX_FRACTION = 0.0025


def log(message):
    print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {message}', flush=True)


def detect_equipment(photo, weights, device, vr_tags=(), *, laptop_candidates=None):
    runtime = ROOT / '.edge-runtime'
    runtime.mkdir(exist_ok=True)
    os.environ.setdefault('YOLOv5_AUTOINSTALL', 'false')
    os.environ.setdefault('YOLOV5_CONFIG_DIR', str(runtime))
    os.environ.setdefault('YOLO_CONFIG_DIR', str(runtime))
    os.environ.setdefault('MPLCONFIGDIR', str(runtime))
    sys.path.insert(0, str(YOLO_DIR))

    import numpy as np
    import torch
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    from torchvision.ops import batched_nms

    from models.common import DetectMultiBackend
    from utils.augmentations import letterbox
    from utils.general import non_max_suppression, scale_boxes
    from utils.torch_utils import select_device

    with Image.open(BytesIO(photo)) as original:
        image = ImageOps.exif_transpose(original).convert('RGB')
    started = perf_counter()
    with torch.inference_mode():
        model = DetectMultiBackend(str(weights), device=select_device(device), data=str(YOLO_DIR / 'data/coco.yaml'))
        classes = {name: class_id for class_id, name in model.names.items()}
        if not all(label in classes for label in EQUIPMENT):
            raise ValueError('Weights are missing one or more required equipment classes.')
        equipment_ids = [classes[label] for label in EQUIPMENT]
        threshold = MIN_CONFIDENCE if laptop_candidates is None else LAPTOP_CANDIDATE_CONFIDENCE
        views = []
        for rotate in (False, True):
            frame = image.transpose(Image.Transpose.ROTATE_90) if rotate else image
            pixels = np.asarray(frame)
            resized = letterbox(pixels, 640, stride=model.stride, auto=True)[0]
            tensor = torch.from_numpy(np.ascontiguousarray(resized.transpose(2, 0, 1))).to(model.device)
            tensor = tensor.float().unsqueeze(0) / 255.0
            frame_boxes = non_max_suppression(
                model(tensor), threshold, NMS_IOU, classes=equipment_ids,
            )[0]
            frame_boxes = frame_boxes[
                (frame_boxes[:, 4] > MIN_CONFIDENCE) | (frame_boxes[:, 5] == classes['laptop'])
            ]
            coordinates = scale_boxes(tensor.shape[2:], frame_boxes[:, :4], pixels.shape).round()
            if rotate:
                left, top, right, bottom = coordinates.unbind(dim=1)
                # Undo the counterclockwise rotation before comparing boxes.
                coordinates = torch.stack((image.width - bottom, left, image.width - top, right), dim=1)
            frame_boxes[:, :4] = coordinates
            views.append(frame_boxes)

        boxes = torch.cat(views)
        left, top, right, bottom = boxes[:, :4].unbind(dim=1)
        width = (right - left) / image.width
        height = (bottom - top) / image.height
        near_edge = (
            (left <= image.width * EDGE_FRACTION) | (top <= image.height * EDGE_FRACTION)
            | (right >= image.width * (1 - EDGE_FRACTION)) | (bottom >= image.height * (1 - EDGE_FRACTION))
        )
        small_at_edge = near_edge & (width * height <= SMALL_BOX_FRACTION)
        boxes = boxes[(width > 0) & (height > 0) & ~small_at_edge]
        keep = batched_nms(boxes[:, :4], boxes[:, 4], boxes[:, 5].long(), NMS_IOU)
        boxes = boxes[keep]

    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(16, image.width // 60))
    stroke = max(2, image.width // 240)
    detections = []
    for left, top, right, bottom, confidence, class_id in boxes.tolist():
        label = model.names[int(class_id)]
        detection = {
            'label': label, 'confidence': round(confidence, 6),
            'bbox': [left / image.width, top / image.height, right / image.width, bottom / image.height],
        }
        if confidence <= MIN_CONFIDENCE:
            if laptop_candidates is not None and len(laptop_candidates) < MAX_LAPTOP_CANDIDATES:
                laptop_candidates.append(detection)
                draw.rectangle((left, top, right, bottom), outline='#e8870c', width=stroke)
                draw.text((left + stroke, top + stroke), f'laptop? {confidence:.1%}', font=font,
                          fill='white', stroke_width=stroke, stroke_fill='#8a4100')
            continue
        draw.rectangle((left, top, right, bottom), outline='#2d5cdf', width=stroke)
        draw.text((left + stroke, top + stroke), f'{label} {confidence:.2f}', font=font,
                  fill='white', stroke_width=stroke, stroke_fill='#234097')
        detection['confidence'] = round(confidence, 4)
        detections.append(detection)
    for tag in vr_tags:
        left, top, right, bottom = (
            value * dimension for value, dimension in zip(tag['bbox'], (image.width, image.height) * 2)
        )
        draw.rectangle((left, top, right, bottom), outline='#149049', width=stroke)
        draw.text((left + stroke, top + stroke), f"VR TAG {tag['asset_id']}", font=font,
                  fill='white', stroke_width=stroke, stroke_fill='#115d33')
    output = BytesIO()
    image.save(output, format='JPEG', quality=90)
    log(f'YOLOv5 {weights.name} | COCO {len(model.names)} classes | views=0,90 | '
        f'conf={MIN_CONFIDENCE:.2f} | elapsed={perf_counter() - started:.2f}s')
    return detections, output.getvalue()


def analyze_photo(photo, weights, device, assets):
    tags = find_vr_tags(photo, assets)
    candidates = []
    detections, result_image = detect_equipment(photo, weights, device, tags, laptop_candidates=candidates)
    counts = {label: sum(box['label'] == label for box in detections) for label in EQUIPMENT}
    log('Detected: ' + ', '.join(f'{label}={count}' for label, count in counts.items()))
    scores = ', '.join(f'{box["confidence"]:.1%}' for box in candidates)
    log(f'Laptop candidates: {len(candidates)}' + (f' ({scores})' if scores else ''))
    if tags:
        log(f"VR tags: {len(tags)} ({', '.join(tag['asset_id'] for tag in tags)})")
    else:
        log('VR tags: 0 (manual inspection)')
    return detections, result_image, tags, counts, candidates


def request(session, method, url, **kwargs):
    response = session.request(method, url, timeout=(5, 30), allow_redirects=False, **kwargs)
    log(f'{method} {url} -> HTTP {response.status_code}')
    return response


def describe_count_change(loan, inspection_id, previous, counts):
    context = f'Count change: loan={loan} inspection={inspection_id}'
    if previous is None:
        return f'{context} | first analyzed photo'

    previous_counts = previous['detection_counts']
    changes = [
        f'{label} {previous_counts[label]} -> {counts[label]}'
        for label in EQUIPMENT if previous_counts[label] != counts[label]
    ]
    comparison = ', '.join(changes) or 'no quantity change'
    return f'{context} previous_inspection={previous["id"]} | {comparison}'


def process_one(base_url, token, weights, device, verify_auth=False, assets=None, *, inspection_id=None):
    endpoint = f'{base_url.rstrip("/")}/api_root/return-inspections/'
    claim_url = endpoint + (f'{inspection_id}/claim/' if inspection_id is not None else 'claim/')
    with requests.Session() as session:
        if verify_auth:
            rejected = request(session, 'POST', claim_url)
            if rejected.status_code != 401:
                raise RuntimeError('An unauthenticated Edge claim must return HTTP 401.')
        session.headers['Authorization'] = f'Token {token}'
        claimed = request(session, 'POST', claim_url)
        claimed.raise_for_status()
        if claimed.status_code == 204:
            log('No pending inspections.')
            return
        task = claimed.json()
        inspection_id = task['id']
        detail_url = f'{endpoint}{inspection_id}/'
        log(f'loan={task["loan"]} inspection_id={inspection_id} status={task["status"]}')
        try:
            if 'previous_inspection' not in task:
                raise RuntimeError('Restart Django with the updated inspection claim code.')
            photo = request(session, 'GET', detail_url + 'original/')
            photo.raise_for_status()
            detections, result_image, tags, counts, candidates = analyze_photo(photo.content, weights, device, assets)
            change = describe_count_change(task['loan'], inspection_id, task['previous_inspection'], counts)
            result = request(session, 'POST', detail_url + 'result/',
                             data={
                                 'detections': json.dumps(detections), 'vr_tags': json.dumps(tags),
                                 'laptop_candidates': json.dumps(candidates),
                             },
                             files={'result_image': (f'inspection-{inspection_id}.jpg', result_image, 'image/jpeg')})
            result.raise_for_status()
            log(change)
            published = result.json()
            if tags and 'vr_tags' not in published:
                log('This service version does not store VR asset tags.')
            if candidates and 'laptop_candidates' not in published:
                log('This service version does not store laptop candidates.')
            log(f'loan={task["loan"]} inspection_id={inspection_id} status={published["status"]}')
        except Exception:
            try:
                released = request(session, 'POST', detail_url + 'release/')
                if released.status_code not in (204, 409):
                    log('Could not release the inspection; inspect the service log.')
            except requests.RequestException as error:
                log(f'Could not release the inspection: {error}')
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', default='http://127.0.0.1:8000')
    parser.add_argument('--weights', type=Path, default=YOLO_DIR / 'yolov5s.pt')
    parser.add_argument('--device', default='cpu', help='cpu or CUDA device index, for example 0')
    parser.add_argument('--verify-auth', action='store_true', help='Verify that an anonymous claim is rejected.')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--photo', type=Path, help='Analyze a local photo without connecting to Django.')
    source.add_argument('--inspection-id', type=int, help='Claim this pending inspection instead of the next in the queue.')
    parser.add_argument('--register-vr', metavar='ASSET_ID', help='Register the single QR in --photo.')
    options = parser.parse_args()
    if options.register_vr and not options.photo:
        parser.error('--register-vr requires --photo.')
    if options.inspection_id is not None and not 0 < options.inspection_id <= 9223372036854775807:
        parser.error('--inspection-id must be a positive database ID.')
    try:
        photo = options.photo.read_bytes() if options.photo else None
        if options.register_vr:
            register_asset(photo, options.register_vr)
            log(f'Registered VR asset {options.register_vr} in the local registry.')
            return
        assets = read_registry()
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if not options.weights.is_file():
        parser.error(f'Weights file not found: {options.weights}')
    log(f'workspace={ROOT} device={options.device}')
    if photo is not None:
        analyze_photo(photo, options.weights.resolve(), options.device, assets)
        return
    token = os.environ.get('EDGE_TOKEN')
    if not token:
        parser.error('Set EDGE_TOKEN to the Django token of an Edge staff account.')
    process_one(options.server, token, options.weights.resolve(), options.device, options.verify_auth, assets,
                inspection_id=options.inspection_id)


if __name__ == '__main__':
    main()
