"""Generate training images for distillation with FLUX.2 [klein] 4B (Apache-2.0): one object per image, centred,
on a plain background, the input domain of Idol's synthetic mode.

usage:
  python scripts/make_train_images.py [--count 1000] [--first 0] [--out .cache/distill/images]

Image i always gets the same prompt and seed (from configs/train_prompts.yaml and --seed), so a stopped run continues
where it left off (existing files are skipped) and two PCs can split the work with --first/--count.
Files are named gen-<index>-<object>.png, so they never clash with the evaluation set's names.

Memory: this PC has 16 GB of RAM and 16 GB of VRAM, and the text encoder (Qwen3 4B, 7.5 GB) and the image model
(7.3 GB) do not fit on the GPU together. So the work goes in chunks: load the text encoder, encode the chunk's prompts
(about 8 MB each, kept in RAM), free it; load the image model, draw the chunk's images, free it.

Each image gets a simple automatic check (plain background, object not cut off by the border, a sensible size).
Images that fail go to <out>/rejected/, which scripts/make_trajectories.py does not read (it lists only the folder
itself). <out>/prompts.json records the prompt, seed and check result of every file."""
import argparse
import gc
import json
import os
import random
import re
import time

import numpy as np
import torch
import yaml
from PIL import Image

from idol_compress.env import CACHE_DIR, REPO_ROOT

# transformers 5 otherwise fetches and runs compiled kernels from the Hub (kernels-community/*) for Qwen3:
# keep the plain PyTorch layers (no downloaded code; the text encoder is a small part of the time anyway)
os.environ.setdefault('USE_HUB_KERNELS', 'NO')

MODEL = 'black-forest-labs/FLUX.2-klein-4B'
REVISION = 'e7b7dc27f91deacad38e78976d1f2b499d76a294'  # pinned: the same index gives the same image later

# Automatic check, see check(). Change these and run with --recheck to sort the existing images again.
FRAME = 8              # px: the border strip used to estimate the background colour
FG_DIFF = 40           # a pixel is foreground if a channel differs from the background colour by more than this
MAX_BORDER_FG = 0.01   # foreground share of the border strip above this = the object is cut off
MAX_FRAME_STD = 12.0   # colour spread of the border strip above this = the background is not plain
MIN_EXTENT = 0.25      # longer side of the object's box / image side below this = too small. A box, not the pixel
                       # area: Idol crops to the object's box, and a thin object (a street lamp) has little area
MAX_AREA = 0.75        # foreground share of the whole image above this = object too large


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def plan(spec: dict, seed: int, index: int) -> dict:
    """Prompt and generator seed of image `index`. Objects are drawn as shuffled rounds of the whole list, so every
    object appears about equally often; the look, style and viewpoint are drawn per image."""
    objects = spec['objects']
    n = len(objects)
    order = random.Random(f'{seed}-round-{index // n}').sample(range(n), n)
    rng = random.Random(f'{seed}-image-{index}')
    item = {'object': objects[order[index % n]], 'look': rng.choice(spec['looks']), 'style': rng.choice(spec['styles']),
            'view': rng.choice(spec['views'])}
    item['prompt'] = spec['template'].format(**item)
    item['seed'] = seed * 1_000_000 + index
    item['file'] = f'gen-{index:05d}-{slug(item["object"])}.png'
    return item


def check(image: np.ndarray) -> dict:
    """Cheap tests that the image is one whole object on a plain background (thresholds at the top of the file)."""
    a = image.astype(np.int16)
    frame = np.concatenate([a[:FRAME].reshape(-1, 3), a[-FRAME:].reshape(-1, 3),
                            a[:, :FRAME].reshape(-1, 3), a[:, -FRAME:].reshape(-1, 3)])
    background = np.median(frame, axis=0)
    fg = np.abs(a - background).max(axis=2) > FG_DIFF
    border = np.concatenate([fg[:FRAME].ravel(), fg[-FRAME:].ravel(), fg[:, :FRAME].ravel(), fg[:, -FRAME:].ravel()])
    rows, cols = np.flatnonzero(fg.any(axis=1)), np.flatnonzero(fg.any(axis=0))
    extent = max(rows[-1] - rows[0] + 1, cols[-1] - cols[0] + 1) / max(fg.shape) if rows.size else 0.0
    out = {'background': [int(v) for v in background], 'frame_std': round(float(frame.std(axis=0).max()), 1),
           'border_fg': round(float(border.mean()), 4), 'area': round(float(fg.mean()), 3),
           'extent': round(float(extent), 3)}
    reasons = []
    if out['border_fg'] > MAX_BORDER_FG:
        reasons.append('object cut off by the border')
    if out['frame_std'] > MAX_FRAME_STD:
        reasons.append('background not plain')
    if out['extent'] < MIN_EXTENT:
        reasons.append('object too small')
    if out['area'] > MAX_AREA:
        reasons.append('object too large')
    out['ok'] = not reasons
    out['reasons'] = reasons
    return out


def encode(path: str, prompts: list, batch: int = 4) -> list:
    from diffusers.pipelines.flux2.pipeline_flux2_klein import Flux2KleinPipeline
    from transformers import AutoTokenizer, Qwen3ForCausalLM

    tokenizer = AutoTokenizer.from_pretrained(path, subfolder='tokenizer')
    encoder = Qwen3ForCausalLM.from_pretrained(path, subfolder='text_encoder', torch_dtype=torch.bfloat16,
                                               device_map='cuda', use_kernels=False).eval()
    out = []
    with torch.inference_mode():
        for i in range(0, len(prompts), batch):
            # the pipeline's own encoder function, so the result equals pipe(prompt=...)
            embeds = Flux2KleinPipeline._get_qwen3_prompt_embeds(encoder, tokenizer, prompts[i:i + batch],
                                                                  device=torch.device('cpu'))
            out += list(embeds.split(1))
    del encoder
    gc.collect()
    torch.cuda.empty_cache()
    return out


def load_generator(path: str):
    from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel

    transformer = Flux2Transformer2DModel.from_pretrained(path, subfolder='transformer', torch_dtype=torch.bfloat16,
                                                          device_map='cuda')
    pipe = Flux2KleinPipeline.from_pretrained(path, transformer=transformer, text_encoder=None, tokenizer=None,
                                              torch_dtype=torch.bfloat16)
    pipe.vae.to('cuda')
    pipe.set_progress_bar_config(disable=True)
    return pipe


def save_json(path: str, data: dict) -> None:
    with open(path + '.part', 'w', encoding='utf-8') as f:
        json.dump(dict(sorted(data.items())), f, ensure_ascii=False, indent=1)
    os.replace(path + '.part', path)


def recheck(out_dir: str) -> None:
    manifest_path = os.path.join(out_dir, 'prompts.json')
    with open(manifest_path, encoding='utf-8') as f:
        manifest = json.load(f)
    moved = 0
    for name, entry in manifest.items():
        src = os.path.join(out_dir, 'rejected', name) if entry['rejected'] else os.path.join(out_dir, name)
        if not os.path.isfile(src):
            continue
        with Image.open(src) as image:
            result = check(np.asarray(image.convert('RGB')))
        if result['ok'] == entry['rejected']:  # its folder changes
            os.replace(src, os.path.join(out_dir, name) if result['ok'] else os.path.join(out_dir, 'rejected', name))
            moved += 1
            print(f'  {name}: {"kept" if result["ok"] else "rejected: " + ", ".join(result["reasons"])}')
        entry['check'] = result
        entry['rejected'] = not result['ok']
    save_json(manifest_path, manifest)
    print(f'rechecked {len(manifest)}: {moved} moved, {sum(not e["rejected"] for e in manifest.values())} kept')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--count', type=int, default=1000)
    parser.add_argument('--first', type=int, default=0, help='first image index (split work between PCs)')
    parser.add_argument('--out', default=os.path.join(CACHE_DIR, 'distill', 'images'))
    parser.add_argument('--prompts', default=os.path.join(REPO_ROOT, 'configs', 'train_prompts.yaml'))
    parser.add_argument('--seed', type=int, default=0, help='master seed: changes every prompt and image')
    parser.add_argument('--steps', type=int, default=4, help='klein is distilled for 4 steps')
    parser.add_argument('--size', type=int, default=1024)
    parser.add_argument('--chunk', type=int, default=200, help='images per text-encoder/image-model swap '
                        '(about 8 MB of RAM per prompt)')
    parser.add_argument('--keep-all', action='store_true', help='do not move images that fail the check')
    parser.add_argument('--recheck', action='store_true', help='draw nothing: check the existing images in --out '
                        'and rejected/ again with the current thresholds and move them accordingly')
    args = parser.parse_args()
    if args.recheck:
        return recheck(args.out)

    from huggingface_hub import snapshot_download
    path = snapshot_download(MODEL, revision=REVISION, allow_patterns=[
        'model_index.json', 'scheduler/*', 'text_encoder/*', 'tokenizer/*', 'transformer/*', 'vae/*'])

    with open(args.prompts, encoding='utf-8') as f:
        spec = yaml.safe_load(f)
    rejected_dir = os.path.join(args.out, 'rejected')
    os.makedirs(rejected_dir, exist_ok=True)
    manifest_path = os.path.join(args.out, 'prompts.json')
    manifest = {}
    if os.path.isfile(manifest_path):
        with open(manifest_path, encoding='utf-8') as f:
            manifest = json.load(f)

    items = [plan(spec, args.seed, i) for i in range(args.first, args.first + args.count)]
    todo = [it for it in items if not os.path.exists(os.path.join(args.out, it['file']))
            and not os.path.exists(os.path.join(rejected_dir, it['file']))]
    print(f'{len(items)} images in range, {len(items) - len(todo)} already done, {len(todo)} to draw -> {args.out}')

    done = kept = 0
    start = time.time()
    for c in range(0, len(todo), args.chunk):
        chunk = todo[c:c + args.chunk]
        t = time.time()
        embeds = encode(path, [it['prompt'] for it in chunk])
        print(f'  encoded {len(chunk)} prompts in {time.time() - t:.0f} s')
        t = time.time()
        pipe = load_generator(path)
        print(f'  loaded the image model in {time.time() - t:.0f} s')
        for it, embed in zip(chunk, embeds):
            with torch.inference_mode():
                image = pipe(prompt_embeds=embed.cuda(), height=args.size, width=args.size,
                             num_inference_steps=args.steps, guidance_scale=1.0,
                             generator=torch.Generator('cpu').manual_seed(it['seed'])).images[0]
            result = check(np.asarray(image.convert('RGB')))
            ok = result['ok'] or args.keep_all
            image.save(os.path.join(args.out if ok else rejected_dir, it['file']))
            manifest[it['file']] = {k: it[k] for k in ('prompt', 'object', 'look', 'style', 'view', 'seed')} | {
                'model': f'{MODEL}@{REVISION[:8]}', 'steps': args.steps, 'size': args.size, 'check': result,
                'rejected': not ok}
            done += 1
            kept += ok
            if done % 20 == 0 or done == len(todo):
                rate = (time.time() - start) / done
                print(f'  {done}/{len(todo)}  kept {kept}  {rate:.1f} s/image  '
                      f'eta {(len(todo) - done) * rate / 60:.0f} min', flush=True)
        save_json(manifest_path, manifest)
        del pipe, embeds
        gc.collect()
        torch.cuda.empty_cache()
    save_json(manifest_path, manifest)
    print(f'done: {kept}/{done} kept, {(time.time() - start) / 60:.1f} min')


if __name__ == '__main__':
    main()
