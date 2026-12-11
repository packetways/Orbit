"""Similar objects v1 (지시 10, 3번): a database of photo feature vectors and the 5 closest by cosine similarity.

usage:
  python scripts/similar.py build  --images <folder> --db <file.npz> [--mode real] [--config YAML]
  python scripts/similar.py query  --db <file.npz> (--embedding <name>_embedding.json | --name <name in the db>) [--k 5]
  python scripts/similar.py figure --db <file.npz> --images <folder> --out <prefix> [--kind cls] [--rows 12]

build   encodes every photo in the folder the way generation does (object found, cropped, DINOv3 class token and patch
        mean; src/idol_compress/embedding.py) and saves both vectors with the names. Loads the models (about 2 min),
        then about 2 s per photo. The demo examples: third_party/idol-sdk/demo/examples (94 pictures, Apache-2.0).
query   prints the k closest entries of the database for a photo's <name>_embedding.json (written by generation),
        or for an entry of the database itself (that entry left out).
figure  for every entry: its picture and the k closest others, with their similarity; <prefix>_1.jpg, _2.jpg, ...
        A picture to look at, not a score.

The database holds vectors computed with DINOv3, whose weights each user gets from Meta: keep it on the computer that
made it (results/outputs/ is not committed) and rebuild it with build elsewhere."""
import argparse
import json
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from idol_compress import embedding  # noqa: E402

PHOTOS = ('.jpg', '.jpeg', '.png', '.webp')


def photos_in(folder: str) -> list:
    return sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(PHOTOS))


def build(idol, folder: str, mode: str = 'real', log=print) -> dict:
    """-> {'names', 'cls' [N, D], 'patch_mean' [N, D], 'seconds' [N]} for the photos in folder."""
    names, vectors, seconds = [], {kind: [] for kind in embedding.KINDS}, []
    paths = photos_in(folder)
    for i, path in enumerate(paths, 1):
        start = time.perf_counter()
        found, _ = idol.embed(path, mode=mode)
        seconds.append(time.perf_counter() - start)
        names.append(os.path.splitext(os.path.basename(path))[0])
        for kind, vector in found.items():
            vectors[kind].append(vector)
        log(f'[{i}/{len(paths)}] {names[-1]}  {seconds[-1]:.2f}s')
    return {'names': np.array(names), **{k: np.stack(v) for k, v in vectors.items()}, 'seconds': np.array(seconds)}


def save_db(path: str, db: dict, mode: str, source: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    meta = {'format': 'idol-lite embedding db v1', 'model': embedding.MODEL, 'kinds': embedding.KINDS,
            'input': embedding.INPUT, 'mode': mode, 'source': source, 'dim': int(db['cls'].shape[1]),
            'dtype': 'float32', 'normalized': True}
    np.savez(path, meta=json.dumps(meta, ensure_ascii=False), **db)


def load_db(path: str) -> dict:
    data = np.load(path)
    return {'meta': json.loads(str(data['meta'])), **{k: data[k] for k in data.files if k != 'meta'}}


def thumbnail(path: str, size: int) -> Image.Image:
    image = Image.open(path)
    background = Image.new('RGB', image.size, 'white')
    if 'A' in image.getbands():
        background.paste(image.convert('RGBA'), mask=image.convert('RGBA').getchannel('A'))
    else:
        background.paste(image.convert('RGB'))
    background.thumbnail((size, size), Image.LANCZOS)
    tile = Image.new('RGB', (size, size), 'white')
    tile.paste(background, ((size - background.width) // 2, (size - background.height) // 2))
    return tile


def font(size: int):
    for name in ('malgun.ttf', 'DejaVuSans.ttf', 'Arial.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def figures(db: dict, folder: str, prefix: str, kind: str = 'cls', k: int = 5, rows: int = 12, size: int = 150) -> list:
    """One row per database entry: its picture, then the k closest other entries with the cosine similarity."""
    names, vectors = list(db['names']), db[kind]
    paths = {os.path.splitext(os.path.basename(p))[0]: p for p in photos_in(folder)}
    label, gap = 34, 12
    small, bold = font(13), font(15)
    written = []
    for page, first in enumerate(range(0, len(names), rows), 1):
        chunk = range(first, min(first + rows, len(names)))
        width = (k + 1) * size + gap * (k + 1)
        out = Image.new('RGB', (width, 40 + len(chunk) * (size + label + 8)), 'white')
        draw = ImageDraw.Draw(out)
        draw.text((8, 10), f'similar objects v1 — {kind}, cosine; left: query, then the {k} closest '
                           f'(page {page})', fill='black', font=bold)
        for row, i in enumerate(chunk):
            y = 40 + row * (size + label + 8)
            cells = [(i, None)] + embedding.top_k(vectors[i], vectors, k, exclude=i)
            for col, (j, score) in enumerate(cells):
                x = col * size + (gap if col else 0) + gap * max(0, col - 1)
                out.paste(thumbnail(paths[names[j]], size), (x, y))
                if col == 0:
                    draw.rectangle([x, y, x + size - 1, y + size - 1], outline=(220, 60, 60), width=3)
                text = names[j] if score is None else f'{score:.3f}  {names[j]}'
                draw.text((x + 2, y + size + 2), text[:24], fill='black', font=small)
        path = f'{prefix}_{page}.jpg'
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        out.save(path, quality=88)
        written.append(path)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['build', 'query', 'figure'])
    parser.add_argument('--images', help='folder of photos')
    parser.add_argument('--db', required=True, help='database file (.npz)')
    parser.add_argument('--mode', default='real', choices=['real', 'synthetic'],
                        help='crop as for photos (real) or renders (synthetic); use what generation uses')
    parser.add_argument('--config', default='configs/distill2_k10_g131072.yaml',
                        help='any light Idol config: only its DINOv3 and background remover are used')
    parser.add_argument('--embedding', help='a <name>_embedding.json to search with')
    parser.add_argument('--name', help='an entry of the database to search with')
    parser.add_argument('--kind', default='cls', choices=sorted(embedding.KINDS))
    parser.add_argument('--k', type=int, default=5)
    parser.add_argument('--rows', type=int, default=12)
    parser.add_argument('--out', help='figure: path prefix')
    args = parser.parse_args()

    if args.command == 'build':
        from idol_compress.lite import IdolLite
        start = time.perf_counter()
        with IdolLite(args.config) as idol:
            print(f'models ready in {time.perf_counter() - start:.0f}s', flush=True)
            db = build(idol, args.images, args.mode)
        save_db(args.db, db, args.mode, os.path.relpath(args.images))
        print(f'{len(db["names"])} photos, {db["cls"].shape[1]} values each; {np.median(db["seconds"]):.2f}s per '
              f'photo (median) -> {args.db}')
    elif args.command == 'query':
        db = load_db(args.db)
        names = list(db['names'])
        if args.embedding:
            query, exclude = embedding.load(args.embedding), None
            if args.kind != 'cls':
                parser.error('a generation writes the class token only (--kind cls)')
        elif args.name:
            exclude = names.index(args.name)
            query = db[args.kind][exclude]
        else:
            parser.error('give --embedding or --name')
        for rank, (j, score) in enumerate(embedding.top_k(query, db[args.kind], args.k, exclude), 1):
            print(f'{rank}. {names[j]:28s} {score:.3f}')
    else:
        if not (args.images and args.out):
            parser.error('figure needs --images and --out')
        for path in figures(load_db(args.db), args.images, args.out, args.kind, args.k, args.rows):
            print(path)


if __name__ == '__main__':
    main()
