"""Read registered VR asset tags without following or exposing QR payloads."""

import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import numpy as np
from PIL import Image, ImageOps


REGISTRY = Path(__file__).resolve().with_name('vr_assets.local.json')
ASSET_ID = re.compile(r'VR-[0-9]{2,8}')
FINGERPRINT = re.compile(r'[0-9a-f]{64}')


def read_registry(path=REGISTRY):
    if not path.is_file():
        return {}
    assets = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(assets, dict) or any(
        not ASSET_ID.fullmatch(asset_id) or not isinstance(digest, str) or not FINGERPRINT.fullmatch(digest)
        for asset_id, digest in assets.items()
    ):
        raise ValueError('The VR registry must map asset IDs such as VR-01 to SHA-256 fingerprints.')
    if len(set(assets.values())) != len(assets):
        raise ValueError('A QR code must belong to only one VR asset.')
    return assets


def decode(image):
    detector = cv2.QRCodeDetector()
    try:
        ok, values, corners, _ = detector.detectAndDecodeMulti(image)
        if ok and corners is not None and any(values):
            return zip(values, corners)
    except (cv2.error, UnicodeDecodeError):
        pass
    try:
        value, corners, _ = detector.detectAndDecode(image)
    except (cv2.error, UnicodeDecodeError):
        return ()
    return ((value, corners),) if value and corners is not None else ()


def photo_codes(photo):
    with Image.open(BytesIO(photo)) as original:
        image = ImageOps.exif_transpose(original).convert('L')
        image.thumbnail((3200, 3200), Image.Resampling.LANCZOS)
    pixels = np.asarray(image)
    enlarged = cv2.resize(pixels, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    codes = {}
    for frame in (pixels, enlarged):
        height, width = frame.shape
        for value, corners in decode(frame):
            if not value:
                continue
            points = np.asarray(corners).reshape(-1, 2)
            left, top = np.clip(points.min(axis=0) / (width, height), 0, 1)
            right, bottom = np.clip(points.max(axis=0) / (width, height), 0, 1)
            if left < right and top < bottom:
                digest = hashlib.sha256(value.encode('utf-8')).hexdigest()
                codes.setdefault(digest, [float(left), float(top), float(right), float(bottom)])
    return codes


def find_vr_tags(photo, assets):
    if not assets:
        return []
    codes = photo_codes(photo)
    return [
        {'asset_id': asset_id, 'bbox': codes[digest]}
        for asset_id, digest in sorted(assets.items()) if digest in codes
    ]


def register_asset(photo, asset_id, path=REGISTRY):
    if not ASSET_ID.fullmatch(asset_id):
        raise ValueError('Enter a VR asset ID such as VR-01.')
    codes = photo_codes(photo)
    if len(codes) != 1:
        raise ValueError('Registration requires a photo with exactly one readable QR code.')
    digest = next(iter(codes))
    assets = read_registry(path)
    if assets.get(asset_id) == digest:
        return
    if asset_id in assets or digest in assets.values():
        raise ValueError('That asset ID or QR code is already registered to a different asset.')
    assets[asset_id] = digest
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as output:
        pending = Path(output.name)
    try:
        with pending.open('w', encoding='utf-8') as output:
            json.dump(assets, output, indent=2, sort_keys=True)
            output.write('\n')
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
