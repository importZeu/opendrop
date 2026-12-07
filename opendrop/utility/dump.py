# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Machine-readable dump of every analysis, so the numbers and the outline behind
# them can be inspected without touching the interface.

import json
import os


def dump_dir() -> str:
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    path = os.path.join(base, 'opendrop-analysis')
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def _safe(name: str) -> str:
    return ''.join(c if c.isalnum() or c in '._-' else '_' for c in name)


def write(name: str, payload: dict) -> None:
    """Write one JSON file, replacing any previous run of the same image."""
    try:
        with open(os.path.join(dump_dir(), _safe(name) + '.json'), 'w', encoding='utf-8') as fp:
            json.dump(payload, fp, indent=1, ensure_ascii=False, default=str)
    except Exception:
        pass


def _subsample(points, limit: int = 3000):
    """Contour as [[x, y], ...] with at most ``limit`` points."""
    try:
        x = list(points[0])
        y = list(points[1])
    except Exception:
        return []

    if len(x) <= limit:
        pairs = list(zip(x, y))
    else:
        step = max(1, len(x) // limit)
        pairs = list(zip(x[::step], y[::step]))

    return [[int(a), int(b)] for a, b in pairs]


def _box(region):
    if region is None:
        return None
    try:
        return [int(region.x0), int(region.y0), int(region.x1), int(region.y1)]
    except Exception:
        return None


def analysis_payload(*, index, image_name, drop_points, features, features_params,
                     physical, extra=None) -> dict:
    """Everything needed to redo the calculation offline."""
    payload = {
        'index': index,
        'image': image_name,
        'drop_region': _box(getattr(features_params, 'drop_region', None)),
        'needle_region': _box(getattr(features_params, 'needle_region', None)),
        'exclude_region': _box(getattr(features_params, 'exclude_region', None)),
        'thresh1': getattr(features_params, 'thresh1', None),
        'thresh2': getattr(features_params, 'thresh2', None),
        'drop_density': getattr(physical, 'drop_density', None),
        'continuous_density': getattr(physical, 'continuous_density', None),
        'needle_diameter_m': getattr(physical, 'needle_diameter', None),
        'pixel_scale_px_per_m': getattr(physical, 'pixel_scale', None),
        'gravity': getattr(physical, 'gravity', None),
        'needle_diameter_px': getattr(features, 'needle_diameter', None),
        'apex': [float(v) for v in getattr(features, 'drop_apex', [0, 0])]
                if getattr(features, 'drop_apex', None) is not None else None,
        'apex_radius_px': getattr(features, 'drop_radius', None),
        'contour_points': _subsample(drop_points) if drop_points is not None else [],
    }

    if extra:
        payload.update(extra)

    return payload
