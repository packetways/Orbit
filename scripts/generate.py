"""Generate 3D Gaussians for one image or a folder of images with a run config, and print per-stage timings.

usage: python scripts/generate.py --config configs/baseline.yaml --image <file or folder> [--out DIR] [--warmup N]

For each image writes <out>/<name>.ply, <name>_input.png, <name>_camera.json and <name>_timing.json.
The first request in a process includes torch.compile (about 2 minutes on the RTX 5060 Ti), so --warmup runs
untimed generations on the first image before anything is recorded."""
import argparse
import json
import os

import idol_compress  # noqa: F401  (sets the torch.compile cache paths before torch is used)
from idol_compress import load_config
from idol_compress.env import REPO_ROOT
from idol_compress.loading import load_pipeline
from idol_compress.runner import STAGES, StagedRunner

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')


def list_images(path: str) -> list:
    if os.path.isdir(path):
        return sorted(os.path.join(path, n) for n in os.listdir(path) if n.lower().endswith(IMAGE_EXTENSIONS))
    return [path]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', required=True)
    parser.add_argument('--image', required=True, help='an image or a folder of images')
    parser.add_argument('--out', default=None, help='default: results/outputs/<config name>')
    parser.add_argument('--warmup', type=int, default=1, help='untimed runs on the first image (compilation)')
    args = parser.parse_args()

    config = load_config(args.config)
    out_dir = args.out or os.path.join(REPO_ROOT, 'results', 'outputs', config.name)
    os.makedirs(out_dir, exist_ok=True)
    images = list_images(args.image)
    runner = StagedRunner(load_pipeline(config))
    for i in range(args.warmup):
        _, report = runner(images[0], config.generation)
        print(f'warm-up {i + 1}/{args.warmup}: {report.total_seconds:.1f}s')

    print(f'{"image":24s} ' + ' '.join(f'{s:>10s}' for s in STAGES) + f' {"total":>8s} {"peak GiB":>9s}')
    for path in images:
        name = os.path.splitext(os.path.basename(path))[0]
        output, report = runner(path, config.generation)
        output.gaussian.save_ply(os.path.join(out_dir, f'{name}.ply'))
        output.preprocessed_image.save(os.path.join(out_dir, f'{name}_input.png'))
        with open(os.path.join(out_dir, f'{name}_camera.json'), 'w') as f:
            json.dump(output.camera, f, indent=2)
        with open(os.path.join(out_dir, f'{name}_timing.json'), 'w') as f:
            json.dump({'config': config.to_dict(), 'image': path, **report.row()}, f, indent=2)
        print(f'{name[:24]:24s} ' + ' '.join(f'{report.seconds[s]:9.2f}s' for s in STAGES)
              + f' {report.total_seconds:7.2f}s {report.peak_allocated_gib:9.2f}')
    print(f'outputs: {out_dir}')


if __name__ == '__main__':
    main()
