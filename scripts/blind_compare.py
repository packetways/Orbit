"""Pictures for a blind side-by-side: which of three configurations looks best, without knowing which is which.

usage:
  python scripts/blind_compare.py            # 20 pictures, an answer key and an empty score sheet in results/blind
  python scripts/blind_compare.py --force    # make new pictures and a new answer key (after scoring: don't)

Needs the .ply files of evaluate.py for the reference and the three configurations (results/outputs/<config>).

Fixed on 2026-12-11 before any picture was made:
  - Which images: the full evaluation set sorted by file name, every second one (2nd, 4th, ..., 40th).
  - A, B and C: a random order of the three configurations per image, from the operating system's random source, no
    seed. The draw is written only to answer_key.csv, which stays closed until both people have scored.
  - Every picture shows the input photo, then the reference, A, B and C from the same four cameras.
The first version (the same morning) compared two configurations, A and B; int8 + 20 steps was added as a third
(지시 9), and the pictures and the answer key were made again. Scores given to the A/B pictures do not carry over.

The answer key and the score sheets are not committed (.gitignore): the repository is public."""
import argparse
import csv
import os
import random

import yaml
from PIL import Image, ImageDraw, ImageFont

from idol_compress.env import REPO_ROOT
from idol_compress.grid import to_uint8
from idol_compress.render import load_ply, orbit_cameras, render

REFERENCE = 'baseline'
COMPARED = ('int8_steps10', 'distill2_k10', 'int8_steps20')
LABELS = 'ABC'
AZIMUTHS, ELEVATION, DISTANCE, FOV = (60, 150, 240, 330), 15, 2.2, 36
BACKGROUND = (0.5, 0.5, 0.5)   # grey: a black dumbbell and a white chair both stay visible
CELL, LABEL, TITLE = 240, 120, 40


def chosen_images():
    with open(os.path.join(REPO_ROOT, 'configs', 'eval_set.yaml'), encoding='utf-8') as f:
        names = sorted(os.path.splitext(n)[0] for n in yaml.safe_load(f)['images'])
    return names[1::2]


def views(config, name, cameras):
    splats = load_ply(os.path.join(REPO_ROOT, 'results', 'outputs', config, f'{name}.ply'))
    rgb, _ = render(splats, cameras, FOV, 2 * CELL, background=BACKGROUND)
    return [Image.fromarray(to_uint8(v)).resize((CELL, CELL), Image.LANCZOS) for v in rgb]


def picture(number, total, name, rows, cameras):
    """rows: [(label, config)], drawn under the input photo."""
    figure = Image.new('RGB', (LABEL + CELL * len(AZIMUTHS), TITLE + CELL * (len(rows) + 1)), 'white')
    draw = ImageDraw.Draw(figure)
    draw.text((10, TITLE // 2), f'{number:02d} / {total}   {name}', fill='black', font=ImageFont.load_default(20),
              anchor='lm')
    photo = Image.open(os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples', f'{name}.webp'))
    photo = photo.convert('RGBA')
    photo.thumbnail((CELL, CELL), Image.LANCZOS)
    cell = Image.new('RGB', (CELL, CELL), tuple(round(255 * c) for c in BACKGROUND))
    cell.paste(photo, ((CELL - photo.width) // 2, (CELL - photo.height) // 2), photo)
    figure.paste(cell, (LABEL, TITLE))
    draw.text((LABEL // 2, TITLE + CELL // 2), 'input photo', fill='black', font=ImageFont.load_default(16),
              anchor='mm')
    for r, (label, config) in enumerate(rows, start=1):
        y = TITLE + CELL * r
        draw.text((LABEL // 2, y + CELL // 2), label, fill='black', font=ImageFont.load_default(24 if len(label) == 1
                                                                                               else 16), anchor='mm')
        for c, image in enumerate(views(config, name, cameras)):
            figure.paste(image, (LABEL + CELL * c, y))
        draw.line([(0, y), (figure.width, y)], fill=(200, 200, 200))
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--force', action='store_true', help='replace an existing answer key')
    args = parser.parse_args()
    out = os.path.join(REPO_ROOT, 'results', 'blind')
    key_path = os.path.join(out, 'answer_key.csv')
    if os.path.exists(key_path) and not args.force:
        raise SystemExit(f'{key_path} exists: the pictures were already made. --force draws a new order for every '
                         'image, so scores given to the old pictures would no longer match.')
    os.makedirs(out, exist_ok=True)

    coin = random.SystemRandom()
    names = chosen_images()
    cameras = orbit_cameras(AZIMUTHS, ELEVATION, DISTANCE)
    key = []
    for number, name in enumerate(names, start=1):
        order = dict(zip(LABELS, coin.sample(COMPARED, len(COMPARED))))
        file = f'{number:02d}_{name}.png'
        picture(number, len(names), name, [('original\n50 steps', REFERENCE), *order.items()], cameras).save(
            os.path.join(out, file), optimize=True)
        key.append({'image': name, 'file': file, **order})
        print(f'{file} written', flush=True)

    with open(key_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['image', 'file', *LABELS])
        writer.writeheader()
        writer.writerows(key)
    with open(os.path.join(out, 'scores_template.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['이미지', *(f'{label} 점수(1~5)' for label in LABELS), '메모'])
        writer.writerows([[k['file'], *([''] * len(LABELS)), ''] for k in key])
    print(f'{len(key)} pictures, the answer key and an empty score sheet in {out}')


if __name__ == '__main__':
    main()
