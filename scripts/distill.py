"""Train a step-distilled student from teacher trajectories (scripts/make_trajectories.py).

usage:
  python scripts/distill.py --data .cache/distill/trajectories --steps 10 --iters 4000 [--hours 10]
  python scripts/distill.py --data ... --steps 5 --init .cache/distill/runs/k10/student.safetensors   # 10 -> 5
  python scripts/distill.py --data ... --steps 10 --resume        # continue a stopped run (same --out)

The student starts from the original DiT (or --init) and learns, for each of its K steps, the teacher's average
velocity over that step's interval, with the guidance baked in (idol_compress/distill/student.py). A few
trajectories are held out: their loss over all K steps is the validation number (val.csv), and at the start the same
number is printed for the training-free K-step Euler with guidance, the method the student has to beat.

Writes to --out (default .cache/distill/runs/k<K>):
  student.safetensors       latest weights, the file compress method `distilled` loads (about 0.74 GB)
  student_best.safetensors  weights with the lowest validation loss so far
  student_<iteration>.safetensors   with --keep-every N: a copy every N iterations, never overwritten. With only a
                            few validation trajectories the lowest loss is noisy, so compare several of these by
                            rendering (scripts/evaluate.py) instead of trusting student_best alone
  train_state.pt            fp32 weights + optimizer + position, for --resume (about 4.5 GB)
  log.csv, val.csv          training and validation losses
Stops after --iters optimizer steps or --hours, whichever comes first, and on Ctrl+C, saving first."""
import argparse
import csv
import datetime
import math
import os
import random
import sys
import time

import torch

import idol_compress  # noqa: F401  (torch.compile cache paths)
from idol_compress.distill import student as S
from idol_compress.distill.trajectory import Trajectory
from idol_compress.env import CACHE_DIR

GIB = 2 ** 30


def list_trajectories(folders: list) -> list:
    paths = []
    for folder in folders:
        paths += sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.endswith('.safetensors'))
    return paths


def append(path: str, row: dict):
    new = not os.path.exists(path)
    with open(path, 'a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(row))
        if new:
            writer.writeheader()
        writer.writerow(row)


@torch.no_grad()
def validate(model, trajectories: list, k: int, device, cfg_strength: float = 0.0) -> dict:
    """Mean loss over every student step of the held-out trajectories. cfg_strength > 0: the model's guided
    velocity instead (the training-free K-step Euler, for reference). The model stays in train mode (its blocks have
    no dropout; switching modes would only make torch.compile build more graphs)."""
    latent = camera = 0.0
    count = 0
    for traj in trajectories:
        for j in range(k):
            x, t, target, cond = S.batch(traj, [S.interval(traj.steps, k, j)], device)
            if cfg_strength > 0:
                pred = S.guided(model, x, t, cond, cfg_strength)
            else:
                pred = S.forward(model, x, t, cond, recompute=False)
            lat, cam = S.loss_terms(pred, target)
            latent, camera, count = latent + lat.item(), camera + cam.item(), count + 1
    return {'latent': latent / count, 'camera': camera / count}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', nargs='+', default=[os.path.join(CACHE_DIR, 'distill', 'trajectories')])
    parser.add_argument('--steps', type=int, default=10, help='student steps K; must divide the teacher\'s 50')
    parser.add_argument('--out', default=None, help='default .cache/distill/runs/k<K>')
    parser.add_argument('--init', default='speridlabs/idol', help='original weights (repo/folder) or a student file')
    parser.add_argument('--iters', type=int, default=4000, help='optimizer steps')
    parser.add_argument('--accum', type=int, default=4, help='student steps (intervals) per optimizer step')
    parser.add_argument('--lr', type=float, default=1e-5)
    parser.add_argument('--warmup', type=int, default=100, help='optimizer steps of linear learning-rate warm-up')
    parser.add_argument('--weight-decay', type=float, default=0.0)
    parser.add_argument('--clip', type=float, default=1.0, help='gradient norm clipping')
    parser.add_argument('--camera-weight', type=float, default=1.0, help='weight of the camera token\'s loss')
    parser.add_argument('--val-files', type=int, default=4, help='trajectories held out for validation')
    parser.add_argument('--val-every', type=int, default=250)
    parser.add_argument('--save-every', type=int, default=500)
    parser.add_argument('--keep-every', type=int, default=0,
                        help='also keep student_<iteration>.safetensors every N iterations (0 = off; 0.74 GB each)')
    parser.add_argument('--log-every', type=int, default=10)
    parser.add_argument('--hours', type=float, default=0, help='time budget; 0 = no limit')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--no-compile', action='store_true',
                        help='eager PyTorch attention and no torch.compile (2x slower; for debugging)')
    args = parser.parse_args()

    device = torch.device('cuda')
    out = args.out or os.path.join(CACHE_DIR, 'distill', 'runs', f'k{args.steps}')
    os.makedirs(out, exist_ok=True)
    state_path = os.path.join(out, 'train_state.pt')
    if args.resume and not os.path.exists(state_path):
        sys.exit(f'--resume: {state_path} not found')
    if not args.resume and os.path.exists(os.path.join(out, 'log.csv')):
        sys.exit(f'{out} already holds a run: --resume it, or choose another --out')

    trajectories = [Trajectory(p) for p in list_trajectories(args.data)]
    if len(trajectories) < 2:
        sys.exit(f'need at least 2 trajectories in {args.data}, found {len(trajectories)}')
    teacher = {(t.steps, t.meta['cfg_strength'], t.meta['rescale_t']) for t in trajectories}
    if len(teacher) > 1:
        sys.exit(f'trajectories from different teacher settings (steps, guidance, rescale_t): {sorted(teacher)}')
    teacher_steps, cfg_strength, rescale_t = teacher.pop()
    S.interval(teacher_steps, args.steps, 0)  # K must divide the teacher's steps

    rng = random.Random(args.seed)
    order = list(range(len(trajectories)))
    rng.shuffle(order)
    n_val = min(args.val_files, len(trajectories) - 1)

    torch.backends.cuda.matmul.allow_tf32 = True  # what the SDK sets while sampling
    torch.backends.cudnn.allow_tf32 = True
    model, dtypes = S.load_denoiser('speridlabs/idol' if args.init.endswith('.safetensors') else args.init)
    if args.init.endswith('.safetensors'):
        state, meta = S.read_student(args.init)
        model.load_state_dict(state, strict=True)
        print(f'init: {args.init} (student for {meta["student_steps"]} steps, {meta["iterations"]} iterations)')
    model = S.for_training(model).to(device)
    if not args.no_compile:
        S.speed_up(model)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay, fused=True)
    schedule = torch.optim.lr_scheduler.LambdaLR(optimizer, lambda i: min(1.0, (i + 1) / max(1, args.warmup)))
    scaler = torch.amp.GradScaler('cuda')
    iteration, best, saved_at = 0, math.inf, None
    val_paths = [trajectories[i].path for i in order[:n_val]]
    if args.resume:
        saved = torch.load(state_path, map_location='cpu', weights_only=False)
        model.load_state_dict(saved['model'])
        optimizer.load_state_dict(saved['optimizer'])
        schedule.load_state_dict(saved['schedule'])
        scaler.load_state_dict(saved['scaler'])
        iteration, best, val_paths = saved['iteration'], saved['best'], saved['val_paths']
        rng.setstate(saved['rng'])
        print(f'resumed at iteration {iteration}')
    val = [t for t in trajectories if t.path in val_paths]
    train = [t for t in trajectories if t.path not in val_paths]
    print(f'student: {args.steps} steps, guidance {cfg_strength} baked in; teacher Euler {teacher_steps} steps '
          f'(rescale_t {rescale_t}); {len(train)} training / {len(val)} validation trajectories')

    def meta(final_iteration):
        return {'student_steps': args.steps, 'teacher_steps': teacher_steps, 'cfg_strength': cfg_strength,
                'rescale_t': rescale_t, 'iterations': final_iteration, 'init': args.init,
                'trajectories_train': len(train), 'trajectories_val': len(val), 'lr': args.lr,
                'accum': args.accum, 'camera_weight': args.camera_weight,
                'saved': datetime.datetime.now().isoformat(timespec='seconds')}

    def save(final_iteration):
        nonlocal saved_at
        if saved_at == final_iteration:
            return
        saved_at = final_iteration
        S.save_student(model, dtypes, os.path.join(out, 'student.safetensors'), meta(final_iteration))
        tmp = state_path + '.part'
        torch.save({'model': model.state_dict(), 'optimizer': optimizer.state_dict(),
                    'schedule': schedule.state_dict(), 'scaler': scaler.state_dict(), 'iteration': final_iteration,
                    'best': best, 'val_paths': val_paths, 'rng': rng.getstate(), 'args': vars(args)}, tmp)
        os.replace(tmp, state_path)
        print(f'  saved {out} at iteration {final_iteration}', flush=True)

    def run_validation(at):
        nonlocal best
        start = time.perf_counter()
        v = validate(model, val, args.steps, device)
        total = v['latent'] + args.camera_weight * v['camera']
        append(os.path.join(out, 'val.csv'), {'iteration': at, 'latent': f'{v["latent"]:.6f}',
                                              'camera': f'{v["camera"]:.6f}', 'total': f'{total:.6f}'})
        print(f'  validation @ {at}: latent {v["latent"]:.5f}  camera {v["camera"]:.5f}  '
              f'({time.perf_counter() - start:.0f}s)', flush=True)
        if total < best and at > 0:
            best = total
            S.save_student(model, dtypes, os.path.join(out, 'student_best.safetensors'), meta(at))

    if iteration == 0:
        ref = validate(model, val, args.steps, device, cfg_strength=cfg_strength)
        print(f'reference, training-free Euler {args.steps} steps with guidance: latent {ref["latent"]:.5f}  '
              f'camera {ref["camera"]:.5f}')
        append(os.path.join(out, 'val.csv'), {'iteration': 'euler_guided', 'latent': f'{ref["latent"]:.6f}',
                                              'camera': f'{ref["camera"]:.6f}',
                                              'total': f'{ref["latent"] + args.camera_weight * ref["camera"]:.6f}'})
        run_validation(0)

    torch.cuda.reset_peak_memory_stats(device)
    start, window = time.perf_counter(), time.perf_counter()
    stopped = False
    try:
        while iteration < args.iters:
            terms = [0.0, 0.0]
            for _ in range(args.accum):
                traj = rng.choice(train)
                j = rng.randrange(args.steps)
                x, t, target, cond = S.batch(traj, [S.interval(teacher_steps, args.steps, j)], device)
                lat, cam = S.loss_terms(S.forward(model, x, t, cond), target)
                loss = lat + args.camera_weight * cam
                scaler.scale(loss / args.accum).backward()
                terms[0] += lat.item() / args.accum
                terms[1] += cam.item() / args.accum
            scaler.unscale_(optimizer)
            grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), args.clip).item()
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)
            schedule.step()
            iteration += 1

            if iteration % args.log_every == 0 or iteration == 1:
                now = time.perf_counter()
                per = (now - window) / (args.log_every if iteration > 1 else 1)
                window = now
                row = {'iteration': iteration, 'latent': f'{terms[0]:.6f}', 'camera': f'{terms[1]:.6f}',
                       'lr': f'{schedule.get_last_lr()[0]:.2e}', 'grad_norm': f'{grad_norm:.4f}',
                       'scale': scaler.get_scale(), 'sec_per_iter': f'{per:.2f}',
                       'peak_gib': f'{torch.cuda.max_memory_allocated(device) / GIB:.2f}'}
                append(os.path.join(out, 'log.csv'), row)
                left = per * (args.iters - iteration) / 3600
                print(f'[{iteration}/{args.iters}] latent {terms[0]:.5f} camera {terms[1]:.5f} '
                      f'grad {grad_norm:.3f} {per:.2f}s/it peak {row["peak_gib"]} GiB (~{left:.1f} h left)',
                      flush=True)
            if iteration % args.val_every == 0:
                run_validation(iteration)
            if iteration % args.save_every == 0:
                save(iteration)
            if args.keep_every and iteration % args.keep_every == 0:
                S.save_student(model, dtypes, os.path.join(out, f'student_{iteration:05d}.safetensors'),
                               meta(iteration))
            if args.hours and time.perf_counter() - start > args.hours * 3600:
                print(f'time budget of {args.hours} h reached')
                stopped = True
                break
    except KeyboardInterrupt:
        print('stopped by Ctrl+C')
        stopped = True
    if iteration % args.val_every:
        run_validation(iteration)
    save(iteration)
    print(f'{"stopped" if stopped else "done"} at iteration {iteration}; weights: {os.path.join(out, "student.safetensors")}')


if __name__ == '__main__':
    main()
