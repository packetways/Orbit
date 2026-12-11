"""Light Idol from the command line: photos in, 3D Gaussians and cameras out. Guide: docs/idol-lite.md

usage: python scripts/idol_lite.py --image <photo or folder> --out <folder>
                                   [--mask <mask or folder>] [--mode real|synthetic] [--seed 42] [--config YAML]
                                   [--no-fit-camera] [--drop-loose] [--no-embedding]

For each photo writes <name>.ply, <name>_camera.json, <name>_input.png, <name>_run.json and <name>_embedding.json
(the photo's feature vector for similar objects). Masks in a folder are
matched by file name without the extension (images/frame000001.jpg <-> masks/frame000001.png, the CO3D layout).
The models load once, so give a folder instead of starting the script for every photo."""
import argparse
import os
import time

import idol_compress  # noqa: F401  (sets the torch.compile cache paths before torch is used)
from idol_compress.lite import DEFAULT_CONFIG, IdolLite, require_gsplat

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')


def stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def list_images(path: str) -> list:
    if os.path.isdir(path):
        return sorted(os.path.join(path, n) for n in os.listdir(path) if n.lower().endswith(IMAGE_EXTENSIONS))
    if not os.path.isfile(path):
        raise SystemExit(f'error: {path} not found')
    return [path]


def pair_masks(images: list, mask: str) -> list:
    """One mask per photo, or stop before the models load."""
    if mask is None:
        return [None] * len(images)
    masks = list_images(mask)
    if not os.path.isdir(mask) and len(images) == 1:
        return masks
    by_stem = {stem(m): m for m in masks}
    missing = [os.path.basename(p) for p in images if stem(p) not in by_stem]
    if missing:
        raise SystemExit(f'error: no mask in {mask} for {len(missing)} photo(s): {", ".join(missing[:5])}')
    return [by_stem[stem(p)] for p in images]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--image', required=True, help='a photo or a folder of photos')
    parser.add_argument('--out', required=True, help='output folder')
    parser.add_argument('--mask', default=None, help='object mask, or a folder of masks with the photos\' names')
    parser.add_argument('--mode', default='real', choices=['real', 'synthetic'])
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--config', default=DEFAULT_CONFIG, help=f'default: {DEFAULT_CONFIG}')
    parser.add_argument('--drop-loose', action='store_true',
                        help='drop bits of background that the automatic background removal left next to the object')
    parser.add_argument('--no-embedding', action='store_true', help='do not write <name>_embedding.json')
    parser.add_argument('--no-fit-camera', action='store_true',
                        help='keep the camera as Idol predicts it (does not fit the photo); works without gsplat')
    args = parser.parse_args()

    if not args.no_fit_camera:
        try:
            require_gsplat()
        except RuntimeError as error:
            raise SystemExit(f'error: {error}')
    images = list_images(args.image)
    if not images:
        raise SystemExit(f'error: no photos in {args.image}')
    stems = [stem(p) for p in images]
    twice = sorted({s for s in stems if stems.count(s) > 1})
    if twice:
        raise SystemExit(f'error: photos with the same name would overwrite each other: {", ".join(twice[:5])}')
    masks = pair_masks(images, args.mask)

    start = time.perf_counter()
    failed = []
    with IdolLite(args.config) as idol:
        print(f'models ready in {time.perf_counter() - start:.0f}s; the first photo also compiles (a few minutes)')
        for i, (image, mask) in enumerate(zip(images, masks), 1):
            try:
                result = idol.generate(image, args.out, mask=mask, mode=args.mode, seed=args.seed,
                                       fit_camera=not args.no_fit_camera, drop_loose=args.drop_loose,
                                       embedding=not args.no_embedding)
            except (ValueError, OSError) as error:  # a bad photo or mask: report it and go on with the others
                failed.append(image)
                print(f'[{i}/{len(images)}] {os.path.basename(image)}: FAILED, {error}', flush=True)
                continue
            fit = result.camera['fit']
            camera = '' if fit is None else f'  camera IoU {fit["iou_before"]:.2f} -> {fit["iou_after"]:.2f}' + \
                ('' if fit['reliable'] else ' NOT RELIABLE, look at it with scripts/check_lite.py')
            print(f'[{i}/{len(images)}] {result.ply_path}  {result.seconds:.1f}s  '
                  f'peak {result.peak_vram_gib:.2f} GiB{camera}', flush=True)
    if failed:
        raise SystemExit(f'{len(failed)} of {len(images)} photos failed')


if __name__ == '__main__':
    main()
