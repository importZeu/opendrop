"""Run the Laplace analysis on every image of an OpenDrop session.

The drop region drawn in the app is used as the crop, so the segmentation only has
to separate the drop from the few pixels of background inside that box — which is
what the boxes are for.

    python ift_from_session.py <session.json> [--downscale 0.5]
"""

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ift_laplace as il


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('session')
    parser.add_argument('--downscale', type=float, default=0.5)
    parser.add_argument('--margin', type=float, default=0.04,
                        help='fraction of the box added around the drop region')
    args = parser.parse_args(argv)

    with open(args.session, encoding='utf-8') as fp:
        state = json.load(fp)

    physical = state.get('physical') or {}
    px_per_mm = float(physical.get('pixel_scale') or 0) / 1000.0
    needle_mm = float(physical.get('needle_diameter') or 0) * 1000.0
    drop_rho = float(physical.get('drop_density') or 0)
    medium_rho = float(physical.get('continuous_density') or 0)

    if px_per_mm <= 0:
        raise SystemExit('sessão sem pixel scale')

    images = state.get('images') or []
    regions = (state.get('features') or {}).get('regions') or {}

    print('px/mm {:.2f} · agulha {:.3f} mm · rho {:.1f}/{:.1f} · {} imagens'.format(
        px_per_mm, needle_mm, drop_rho, medium_rho, len(images)))

    print('{:<16} {:>7} {:>7} {:>7} {:>7} {:>9}'.format(
        'image', 'altura', 'De', 'R0', 'bond', 'IFT mN/m'))

    results = []

    for index, path in enumerate(images):
        entry = regions.get(str(index)) or {}
        box = entry.get('drop')

        if not box:
            print('{:<16} sem caixa de gota'.format(os.path.basename(path)))
            continue

        if not os.path.isfile(path):
            print('{:<16} arquivo não encontrado'.format(os.path.basename(path)))
            continue

        x0, y0, x1, y1 = box
        margin_x = args.margin * (x1 - x0)
        margin_y = args.margin * (y1 - y0)
        crop = (max(0, int(x0 - margin_x)), max(0, int(y0 - margin_y)),
                int(x1 + margin_x), int(y1 + margin_y))

        try:
            result = il.analyse(path, px_per_mm * args.downscale, drop_rho, medium_rho,
                                crop=crop, downscale=args.downscale)
        except Exception as error:
            print('{:<16} {}'.format(os.path.basename(path), error))
            continue

        results.append(result)
        print('{:<16} {:>7.0f} {:>7.0f} {:>7.1f} {:>7.3f} {:>9.2f}'.format(
            result['image'], result['height_px'], result['max_diameter_px'],
            result['r0_px'], result['bond'], result['ift_mN_m']))

    return 0


if __name__ == '__main__':
    sys.exit(main())
