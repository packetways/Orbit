"""Run the teacher (the original sampler) on training images and save each whole sampling path for distillation.

usage:
  python scripts/make_trajectories.py --images <folder or files> [--seeds 0,1] [--out .cache/distill/trajectories]

One file per (image, seed), about 38 MB, named <image>_s<seed>.safetensors (format: idol_compress/distill/
trajectory.py). Existing files are skipped, so a stopped run continues where it left off, and several PCs can each
fill a folder that is merged later. One trajectory costs what one original generation costs (50 steps x 2 forwards:
about 65 s on the RTX 5060 Ti).

Seeds: --seeds gives indices, and every image gets seeds of its own from its name (trajectory.image_seed), so every
trajectory starts from a different noise. One seed for all images gives them all the same starting noise (the
2026-12-09 bug: the student learned that one noise only), so the run checks it as it goes: before the teacher is
loaded, the files already in --out must start from different noises, and every new trajectory must start from a
noise no other file has; otherwise it stops at once, without saving the duplicate. --same-seed uses the --seeds
values themselves for every image, as evaluate.py does (diagnosis: the noise of an evaluation run); it skips the check.

Images of the evaluation set (configs/eval_set.yaml) are skipped: the student is measured on them. The one exception
is --include-eval-set, for diagnosis only (scripts/check_rollout.py on the images the evaluation uses, usually with
--same-seed --seeds 42 to start from the noise evaluate.py uses): it needs an --out other than the training folder,
so those files never reach distill.py.
The teacher is --config's generation settings (default configs/baseline.yaml: Euler 50, guidance 3.0, rescale_t 3.0)
and must be the original model, so a config with compression methods is refused unless --allow-compressed-teacher."""
import argparse
import os
import shutil
import sys
import time

import yaml

import idol_compress  # noqa: F401  (torch.compile cache paths)
from idol_compress import load_config
from idol_compress.distill import trajectory
from idol_compress.env import CACHE_DIR, REPO_ROOT
from idol_compress.loading import load_pipeline

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
MB_PER_FILE = 38


def eval_names() -> set:
    with open(os.path.join(REPO_ROOT, 'configs', 'eval_set.yaml'), encoding='utf-8') as f:
        spec = yaml.safe_load(f)
    return {os.path.splitext(n)[0] for n in spec['images']}


def list_images(paths: list) -> list:
    out = []
    for path in paths:
        if os.path.isdir(path):
            out += sorted(os.path.join(path, n) for n in os.listdir(path) if n.lower().endswith(IMAGE_EXTENSIONS))
        else:
            out.append(path)
    return out


def parse_seeds(text: str) -> list:
    seeds = []
    for part in text.split(','):
        lo, _, hi = part.partition('-')
        seeds += list(range(int(lo), int(hi) + 1)) if hi else [int(lo)]
    return seeds


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--images', nargs='+', required=True, help='folders and/or image files')
    parser.add_argument('--seeds', default='0',
                        help='e.g. 0 or 0,1 or 0-3: one trajectory per image and seed index (seed: image_seed)')
    parser.add_argument('--same-seed', action='store_true',
                        help='diagnosis only: the --seeds values for every image (all start from the same noise)')
    training_out = os.path.join(CACHE_DIR, 'distill', 'trajectories')
    parser.add_argument('--out', default=training_out)
    parser.add_argument('--config', default=os.path.join(REPO_ROOT, 'configs', 'baseline.yaml'))
    parser.add_argument('--limit', type=int, default=0, help='first N images only')
    parser.add_argument('--allow-compressed-teacher', action='store_true',
                        help='accept a config with compress methods (faster teacher, but the student then copies it)')
    parser.add_argument('--include-eval-set', action='store_true',
                        help='diagnosis only: also evaluation-set images, into an --out that is not the training folder')
    args = parser.parse_args()
    if args.include_eval_set and os.path.normcase(os.path.abspath(args.out)) == os.path.normcase(
            os.path.abspath(training_out)):
        sys.exit('--include-eval-set writes evaluation images: give an --out other than the training folder')

    config = load_config(args.config)
    if config.compress and not args.allow_compressed_teacher:
        sys.exit(f'{args.config} has compress methods; the teacher should be the original '
                 f'(or pass --allow-compressed-teacher)')
    gen = config.generation
    if gen.sampler != 'euler':
        sys.exit(f'the teacher must use the Euler sampler (the config has {gen.sampler})')

    images = list_images(args.images)
    held_out = eval_names()
    skipped = [] if args.include_eval_set else [p for p in images
                                                if os.path.splitext(os.path.basename(p))[0] in held_out]
    images = [p for p in images if p not in skipped]
    if args.limit:
        images = images[:args.limit]
    seeds = parse_seeds(args.seeds)
    seed_of = (lambda image, index: index) if args.same_seed else trajectory.image_seed
    jobs = [(p, i, seed_of(p, i)) for p in images for i in seeds]
    jobs = [j for j in jobs if not os.path.exists(os.path.join(args.out, trajectory.file_name(j[0], j[2])))]
    print(f'{len(images)} images x {len(seeds)} seeds ({"one seed for all images" if args.same_seed else "a seed per image"}); '
          f'{len(skipped)} evaluation-set images skipped; {len(images) * len(seeds) - len(jobs)} already done; '
          f'{len(jobs)} to make')
    if not jobs:
        return
    os.makedirs(args.out, exist_ok=True)
    free_mb = shutil.disk_usage(args.out).free / 2 ** 20
    if free_mb < len(jobs) * MB_PER_FILE * 1.1:
        sys.exit(f'{args.out}: {free_mb / 1024:.0f} GiB free, about {len(jobs) * MB_PER_FILE / 1024:.0f} GiB needed')

    seen = {}  # starting-noise key -> file name, of every trajectory in --out
    if not args.same_seed:
        existing = sorted(n for n in os.listdir(args.out) if n.endswith('.safetensors'))
        groups = trajectory.start_noises([os.path.join(args.out, n) for n in existing])
        shared = [g for g in groups.values() if len(g) > 1]
        if shared:
            sys.exit(f'{args.out}: {sum(map(len, shared))} of its {len(existing)} trajectories share '
                     f'{len(shared)} starting noise(s), e.g. {", ".join(os.path.basename(p) for p in shared[0][:3])}. '
                     f'Use another --out, or remove those files (scripts/check_noise.py lists them)')
        seen = {key: os.path.basename(g[0]) for key, g in groups.items()}
        print(f'starting noises: {len(existing)} existing trajectories, all different')

    print(f'teacher: {config.name} (Euler {gen.steps} steps, guidance {gen.cfg_strength}, rescale_t {gen.rescale_t})')
    pipe = load_pipeline(config)
    start = time.perf_counter()
    for k, (image, index, seed) in enumerate(jobs, 1):
        tensors, meta = trajectory.record(pipe, image, seed, steps=gen.steps, cfg_strength=gen.cfg_strength,
                                          rescale_t=gen.rescale_t, mode=gen.mode, crop_margin=gen.crop_margin)
        name = trajectory.file_name(image, seed)
        if not args.same_seed:
            key = trajectory.start_noise_key(tensors['latent'][0:1], tensors['camera'][0:1])
            if key in seen:
                sys.exit(f'{name} starts from the same noise as {seen[key]}: the seed does not reach the noise. '
                         f'Stopped without saving it ({k - 1} new trajectories saved)')
            seen[key] = name
        meta.update(teacher_config=config.name, seed_index=index,
                    seed_rule='same for all images' if args.same_seed else 'trajectory.image_seed')
        trajectory.save(os.path.join(args.out, name), tensors, meta)
        elapsed = time.perf_counter() - start
        eta = elapsed / k * (len(jobs) - k)
        print(f'[{k}/{len(jobs)}] {name}  {meta["seconds"]:.0f}s  '
              f'(elapsed {elapsed / 60:.0f} min, about {eta / 60:.0f} min left)', flush=True)


if __name__ == '__main__':
    main()
