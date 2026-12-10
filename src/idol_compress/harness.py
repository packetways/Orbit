"""The measurement harness: one run config x the fixed evaluation set -> timing, memory and quality, as CSV rows.

Two phases, so measuring never disturbs timing:
  1. generate  every image with the run config (StagedRunner: per-stage time and peak memory), save .ply files
  2. quality   render each .ply from fixed orbit cameras and from its own predicted input camera (gsplat), then
               compare with the reference config's renders (LPIPS, PSNR, CLIP, IoU) and with the input image

Files (results/):
  csv/runs.csv      one row per image and timed repeat (raw numbers; every statistic is computed from these)
  csv/run_info.csv  one row per evaluation run: GPU state, software versions, model sizes, the full config
  csv/summary.csv   one row per (config, subset), from the latest run of each: medians, means, speedup
  grids/<config>.png  reference vs this config for the first images
  outputs/<config>/   .ply, model input, predicted camera, per-image timing JSON"""
import csv
import gc
import json
import os
import statistics
import subprocess
import time
from dataclasses import replace

import numpy as np
import torch
import yaml
from PIL import Image

from . import samplers
from .config import RunConfig
from .env import REPO_ROOT
from .grid import make_grid
from .loading import load_pipeline
from .metrics import Metrics, iou, psnr
from .render import input_camera, load_ply, orbit_cameras, render
from .runner import STAGES, StagedRunner

RESULTS = os.environ.get('IDOL_RESULTS_DIR', os.path.join(REPO_ROOT, 'results'))  # override for test runs
CSV_DIR = os.path.join(RESULTS, 'csv')
QUALITY_KEYS = ('psnr_ref', 'lpips_ref', 'clip_ref', 'iou_ref', 'psnr_in', 'lpips_in', 'clip_in', 'iou_in',
                'clip_views_in')


# -- protocol ----------------------------------------------------------------------------------------------------

def load_harness(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        harness = yaml.safe_load(f)
    harness['_dir'] = os.path.dirname(os.path.abspath(path))
    return harness


def load_eval_set(harness: dict, subset: str = 'full', limit: int = 0) -> tuple:
    """-> (mode, [(name, path)])"""
    path = os.path.join(harness['_dir'], harness['eval_set'])
    with open(path, encoding='utf-8') as f:
        spec = yaml.safe_load(f)
    names = spec['images'] if subset == 'full' else spec[subset]
    root = os.path.normpath(os.path.join(os.path.dirname(path), spec['root']))
    images = [(os.path.splitext(n)[0], os.path.join(root, n)) for n in names]
    return spec['mode'], images[:limit] if limit else images


def output_dir(config_name: str) -> str:
    return os.path.join(RESULTS, 'outputs', config_name)


# -- environment record ------------------------------------------------------------------------------------------

def gpu_state() -> dict:
    """GPU load just before a run: other programs on the GPU make timings meaningless, so it is recorded."""
    query = 'name,driver_version,utilization.gpu,memory.used,temperature.gpu,clocks.sm,clocks.max.sm,power.limit'
    samples = []
    for _ in range(5):
        out = subprocess.run(['nvidia-smi', f'--query-gpu={query}', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True).stdout.strip().splitlines()[0]
        samples.append([s.strip() for s in out.split(',')])
        time.sleep(0.4)
    name, driver = samples[0][0], samples[0][1]
    util = statistics.mean(float(s[2]) for s in samples)
    return {'gpu': name, 'driver': driver, 'gpu_util_before_pct': round(util, 1),
            'gpu_mem_used_before_mib': int(samples[-1][3]), 'gpu_temp_before_c': int(samples[-1][4]),
            'sm_clock_mhz': int(samples[-1][5]), 'sm_clock_max_mhz': int(samples[-1][6]),
            'power_limit_w': float(samples[-1][7]),
            'warning': 'GPU busy before the run: timings unreliable' if util > 10 else ''}


def git_commit(path: str) -> str:
    out = subprocess.run(['git', '-C', path, 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True)
    dirty = subprocess.run(['git', '-C', path, 'status', '--porcelain', '--untracked-files=no'],
                           capture_output=True, text=True).stdout.strip()
    return (out.stdout.strip() or 'none') + ('+dirty' if dirty else '')


def module_mib(module) -> float:
    tensors = list(module.parameters()) + list(module.buffers())
    return sum(t.numel() * t.element_size() for t in tensors) / 2 ** 20


# -- phase 1: generation -----------------------------------------------------------------------------------------

def generate(config: RunConfig, harness: dict, mode: str, images: list, run_id: str, log=print) -> tuple:
    out_dir = output_dir(config.name)
    os.makedirs(out_dir, exist_ok=True)
    gen = replace(config.generation, mode=mode)
    state = gpu_state()
    if state['warning']:
        log(f'WARNING: GPU utilisation {state["gpu_util_before_pct"]}% before start - close other GPU programs')

    torch.cuda.empty_cache()
    base = torch.cuda.memory_allocated()
    t = time.perf_counter()
    pipe = load_pipeline(config, log=log)
    torch.cuda.synchronize()
    info = {
        'run_id': run_id, 'config': config.name, **state, 'load_s': round(time.perf_counter() - t, 1),
        'weights_gib': round((torch.cuda.memory_allocated() - base) / 2 ** 30, 3),
        'dit_mib': round(module_mib(pipe.denoiser), 1),
        'decoders_mib': round(module_mib(pipe.decoder) + module_mib(pipe.decoder_gs), 1),
        'encoders_mib': round(module_mib(pipe.image_encoder.dinov3) + module_mib(pipe.image_encoder.flux2_vae), 1),
        'birefnet_mib': round(module_mib(pipe.background_remover), 1),
        'torch': torch.__version__, 'cuda': torch.version.cuda,
        'repo_commit': git_commit(REPO_ROOT), 'sdk_commit': git_commit(os.path.join(REPO_ROOT, 'third_party', 'idol-sdk')),
        'compress': '; '.join(pipe.compress_applied) or 'none',
        'config_source': config.source, 'config_json': json.dumps(config.to_dict(), separators=(',', ':')),
    }

    runner = StagedRunner(pipe)
    warmup, repeats = harness['timing']['warmup'], harness['timing']['repeats']
    for i in range(warmup):
        _, report = runner(images[0][1], gen)
        log(f'  warm-up {i + 1}/{warmup}: {report.total_seconds:.1f}s')

    rows = []
    for index, (name, path) in enumerate(images):
        for repeat in range(repeats):
            output, report = runner(path, gen)
            if repeat == 0:
                output.gaussian.save_ply(os.path.join(out_dir, f'{name}.ply'))
                output.preprocessed_image.save(os.path.join(out_dir, f'{name}_input.png'))
                with open(os.path.join(out_dir, f'{name}_camera.json'), 'w') as f:
                    json.dump(output.camera, f, indent=2)
            rows.append({'run_id': run_id, 'config': config.name, 'image': name, 'repeat': repeat,
                         'seed': gen.seed, 'sampler': gen.sampler, 'steps': gen.steps,
                         'nfe': samplers.nfe(gen.sampler, gen.steps), 'cfg_strength': gen.cfg_strength,
                         'num_gaussians': gen.num_gaussians, **report.row()})
        log(f'  [{index + 1:2d}/{len(images)}] {name:28s} total {report.total_seconds:6.2f}s  '
            f'denoise {report.seconds["denoise"]:6.2f}s  peak {report.peak_allocated_gib:.2f} GiB')

    del runner, pipe
    gc.collect()
    torch.cuda.empty_cache()
    return rows, info


# -- phase 2: quality --------------------------------------------------------------------------------------------

def _load_input(path: str, resolution: int) -> tuple:
    image = Image.open(path).convert('RGB').resize((resolution, resolution), Image.BOX)
    tensor = torch.from_numpy(np.asarray(image, dtype=np.float32) / 255.0)[None].cuda()
    return tensor, tensor.amax(-1) > 0.01  # the input is composited on black: non-black = object (approximate)


def evaluate_quality(config_name: str, reference: str, harness: dict, images: list, log=print) -> tuple:
    """-> ({image: metrics}, grid rows for the first images)"""
    r = harness['render']
    res, bg = r['resolution'], tuple(r['background'])
    cams = orbit_cameras(r['azimuths'], r['elevation'], r['distance'])
    grid_views = [r['azimuths'].index(a) for a in harness['grid']['azimuths']]
    metrics = Metrics(harness['metrics']['lpips_net'], harness['metrics']['clip_model'])
    cand_dir, ref_dir = output_dir(config_name), output_dir(reference)
    compare = config_name != reference

    results, grid_rows = {}, []
    for index, (name, _) in enumerate(images):
        ply = os.path.join(cand_dir, f'{name}.ply')
        if not os.path.exists(ply):
            log(f'  skip {name}: no {ply}')
            continue
        splats = load_ply(ply)
        rgb, alpha = render(splats, cams, r['fov'], res, bg)
        with open(os.path.join(cand_dir, f'{name}_camera.json')) as f:
            w2c, fov = input_camera(json.load(f))
        rgb_in, alpha_in = render(splats, w2c, fov, res, bg)
        inp, inp_mask = _load_input(os.path.join(cand_dir, f'{name}_input.png'), res)

        q = {'psnr_in': psnr(rgb_in, inp), 'lpips_in': metrics.lpips(rgb_in, inp), 'clip_in': metrics.clip(rgb_in, inp),
             'iou_in': iou(alpha_in > 0.5, inp_mask), 'clip_views_in': metrics.clip(rgb, inp)}
        ref_rgb = None
        ref_ply = os.path.join(ref_dir, f'{name}.ply')
        if compare and os.path.exists(ref_ply):
            ref_rgb, ref_alpha = render(load_ply(ref_ply), cams, r['fov'], res, bg)
            q.update(psnr_ref=psnr(rgb, ref_rgb), lpips_ref=metrics.lpips(rgb, ref_rgb),
                     clip_ref=metrics.clip(rgb, ref_rgb), iou_ref=iou(alpha > 0.5, ref_alpha > 0.5))
        results[name] = {k: round(v, 4) for k, v in q.items()}

        if index < harness['grid']['images']:
            views = [rgb[i] for i in grid_views]
            if ref_rgb is not None:
                with open(os.path.join(ref_dir, f'{name}_camera.json')) as f:
                    rw2c, rfov = input_camera(json.load(f))
                ref_in, _ = render(load_ply(ref_ply), rw2c, rfov, res, bg)
                grid_rows.append((f'{name}\n{reference}', [inp[0], ref_in[0]] + [ref_rgb[i] for i in grid_views]))
            grid_rows.append((f'{name}\n{config_name}', [inp[0], rgb_in[0]] + views))
        log(f'  [{index + 1:2d}/{len(images)}] {name:28s} ' + ' '.join(f'{k}={v:.3f}' for k, v in results[name].items()))
    del metrics
    torch.cuda.empty_cache()
    return results, grid_rows


def save_grid(config_name: str, harness: dict, grid_rows: list) -> str:
    os.makedirs(os.path.join(RESULTS, 'grids'), exist_ok=True)
    header = ['input', 'input view'] + [f'az {a}' for a in harness['grid']['azimuths']]
    path = os.path.join(RESULTS, 'grids', f'{config_name}.png')
    make_grid(grid_rows, header).save(path)
    return path


# -- CSV ---------------------------------------------------------------------------------------------------------

def append_csv(path: str, rows: list):
    """Append rows; the header grows when new columns appear (old rows get empty cells)."""
    if not rows:
        return
    old, columns = [], []
    if os.path.exists(path):
        with open(path, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            old, columns = list(reader), list(reader.fieldnames or [])
    for row in rows:
        columns += [k for k in row if k not in columns]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(old + rows)


def read_csv(path: str) -> list:
    if not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _floats(rows, key):
    return [float(r[key]) for r in rows if r.get(key) not in (None, '', 'nan')]


def latest_run(config: str, subset: str):
    runs = [r['run_id'] for r in read_csv(os.path.join(CSV_DIR, 'run_info.csv'))
            if r['config'] == config and r.get('subset', 'full') == subset]
    return max(runs) if runs else None


def update_quality(run_id: str, quality: dict) -> int:
    """Write recomputed quality metrics into an existing run's rows (repeat 0). -> rows updated"""
    path = os.path.join(CSV_DIR, 'runs.csv')
    rows, updated = read_csv(path), 0
    for row in rows:
        if row['run_id'] == run_id and row.get('repeat', '0') == '0' and row['image'] in quality:
            row.update(quality[row['image']])
            updated += 1
    os.remove(path)
    append_csv(path, rows)
    return updated


def summarize(reference: str = 'baseline') -> list:
    """Rebuild csv/summary.csv from runs.csv: the latest run of every (config, subset)."""
    runs = read_csv(os.path.join(CSV_DIR, 'runs.csv'))
    info = {r['run_id']: r for r in read_csv(os.path.join(CSV_DIR, 'run_info.csv'))}
    latest = {}
    for run_id, i in info.items():
        key = (i['config'], i.get('subset', 'full'))
        if key not in latest or run_id > latest[key]:
            latest[key] = run_id

    summary = []
    for (config, subset), run_id in sorted(latest.items()):
        rows, i = [r for r in runs if r['run_id'] == run_id], info[run_id]
        if not rows:
            continue
        totals = _floats(rows, 'total_s')
        s = {'config': config, 'subset': subset, 'run_id': run_id, 'images': len({r['image'] for r in rows}),
             'samples': len(totals), 'nfe': rows[0].get('nfe') or rows[0].get('steps', ''),
             'compress': i.get('compress', '')}
        if totals:
            s.update(total_s_median=statistics.median(totals), total_s_mean=statistics.mean(totals),
                     total_s_std=statistics.pstdev(totals))
            for stage in STAGES:
                s[f'{stage}_s_mean'] = statistics.mean(_floats(rows, f'{stage}_s'))
            s['denoise_share'] = s['denoise_s_mean'] / s['total_s_mean']
            s['peak_allocated_gib'] = max(_floats(rows, 'peak_allocated_gib'))
            s['peak_reserved_gib'] = max(_floats(rows, 'peak_reserved_gib'))
        else:
            s.update({k: '' for k in ('total_s_median', 'total_s_mean', 'total_s_std', 'denoise_share',
                                      'peak_allocated_gib', 'peak_reserved_gib')})
            s.update({f'{stage}_s_mean': '' for stage in STAGES})
        for k in ('weights_gib', 'dit_mib', 'gpu_util_before_pct', 'warning'):
            s[k] = i.get(k, '')
        first = [r for r in rows if r.get('repeat', '0') == '0']
        for k in QUALITY_KEYS:
            values = _floats(first, k)
            s[k] = statistics.mean(values) if values else ''
        summary.append(s)

    by_key = {(s['config'], s['subset']): s for s in summary}
    for s in summary:
        ref = by_key.get((reference, s['subset']))
        timed = ref and ref['total_s_median'] != '' and s['total_s_median'] != ''
        s['speedup_vs_ref'] = ref['total_s_median'] / s['total_s_median'] if timed else ''
        s['denoise_speedup_vs_ref'] = ref['denoise_s_mean'] / s['denoise_s_mean'] if timed else ''
    for s in summary:
        for k, v in s.items():
            if isinstance(v, float):
                s[k] = round(v, 4)
    path = os.path.join(CSV_DIR, 'summary.csv')
    if os.path.exists(path):
        os.remove(path)
    append_csv(path, summary)
    return summary
