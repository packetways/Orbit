"""Before a distillation run: check that the training code computes what the teacher computed, and measure one
training step (memory, time) on this GPU.

usage: python scripts/check_distill.py --trajectory .cache/distill/trajectories/<file>.safetensors [--steps 10]

1. teacher velocity: at a few points of the saved path, the guided velocity of the original DiT, computed with
   the training forward (fp32 weights, fp16 autocast in the blocks, recomputation) and with the SDK's own forward,
   against the velocity the teacher actually used there ((x_i - x_i+1) / (t_i - t_i+1), from the file).
   Both should agree to fp16 precision (relative error ~1e-3); a large error means a wrong time scale, a wrong
   guidance formula or wrong image tokens, and training would learn the wrong target.
2. one optimizer step of the student for --steps K (forward + backward with recomputation + AdamW): peak memory
   and seconds, the numbers that size a run (docs/distillation.md)."""
import argparse
import copy
import time

import torch

import idol_compress  # noqa: F401
from idol_compress.distill import student as S
from idol_compress.distill.trajectory import Trajectory
from idol.models import layers

GIB = 2 ** 30


def rel(a, b) -> float:
    return ((a - b).norm() / b.norm()).item()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--trajectory', required=True)
    parser.add_argument('--steps', type=int, default=10)
    parser.add_argument('--points', default='0,10,25,49', help='teacher grid indices to check')
    args = parser.parse_args()
    device = torch.device('cuda')
    torch.backends.cuda.matmul.allow_tf32 = True
    traj = Trajectory(args.trajectory)
    w = traj.meta['cfg_strength']
    print(f'{args.trajectory}: {traj.meta["image"]}, seed {traj.meta["seed"]}, Euler {traj.steps} steps, guidance {w}')

    sdk, dtypes = S.load_denoiser()
    sdk = sdk.eval().requires_grad_(False).to(device)
    train = S.for_training(copy.deepcopy(sdk).cpu()).to(device)
    print('\n1. teacher velocity at saved points: relative error against the path in the file')
    print(f'   {"index":>5} {"t":>6}  {"training forward":>16} {"SDK forward":>12}   (latent / camera)')
    worst = 0.0
    for i in [int(p) for p in args.points.split(',')]:
        x, t, target, cond = S.batch(traj, [(i, i + 1)], device)
        with torch.no_grad():
            ours = S.guided(train, x, t, cond, w)
            backend = layers.ATTN_BACKEND
            layers.ATTN_BACKEND = 'sdpa_cudnn'  # as IdolPipeline samples
            both = sdk(torch.cat([x, x]), torch.cat([t, t]), torch.cat([cond, cond.apply(torch.zeros_like)]))
            layers.ATTN_BACKEND = backend
            theirs = (1 + w) * both[:1] - w * both[1:]
        e = [rel(ours['latent'], target['latent']), rel(ours['camera'], target['camera']),
             rel(theirs['latent'], target['latent']), rel(theirs['camera'], target['camera'])]
        worst = max(worst, e[0])
        print(f'   {i:5d} {t.item() / 1000:6.3f}  {e[0]:8.1e} / {e[1]:.1e} {e[2]:8.1e} / {e[3]:.1e}')
    print(f'   -> {"OK" if worst < 2e-2 else "MISMATCH: do not train with this setup"} (largest latent error {worst:.1e})')

    del sdk
    torch.cuda.empty_cache()
    S.speed_up(train)  # as scripts/distill.py trains: torch.compile + cuDNN attention
    print(f'\n2. one optimizer step for a {args.steps}-step student (batch 1, recomputation on, compiled; '
          f'the first steps include compilation)')
    optimizer = torch.optim.AdamW(train.parameters(), lr=1e-6, fused=True)
    scaler = torch.amp.GradScaler('cuda')
    timings = []
    for k in range(5):
        x, t, target, cond = S.batch(traj, [S.interval(traj.steps, args.steps, k % args.steps)], device)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats(device)
        start = time.perf_counter()
        lat, cam = S.loss_terms(S.forward(train, x, t, cond), target)
        scaler.scale(lat + cam).backward()
        scaler.step(optimizer)
        scaler.update()
        optimizer.zero_grad(set_to_none=True)
        torch.cuda.synchronize()
        timings.append(time.perf_counter() - start)
        print(f'   step {k + 1}: {timings[-1]:.2f}s, peak {torch.cuda.max_memory_allocated(device) / GIB:.2f} GiB '
              f'(loss latent {lat.item():.5f})')
    print(f'   -> about {sum(timings[2:]) / len(timings[2:]):.2f}s per student step after compilation')


if __name__ == '__main__':
    main()
