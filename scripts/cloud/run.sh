#!/usr/bin/env bash
# (1-5, cloud) The distillation work on the rented server, after setup.sh (docs/setup-cloud.md).
#
#   bash run.sh check    # ~10 min: 3 trajectories + check_distill.py, to measure this GPU before the long run
#   bash run.sh all      # trajectories -> K = 10 training -> K = 5 training, in that order (hours: start detached)
#   bash run.sh start    # `all` in the background, surviving SSH disconnects; log in /workspace/logs/all.log
#   bash run.sh status   # progress, current log lines, GPU and disk
#
# `all` can be run again at any time and continues where it stopped: existing trajectory files are skipped, a
# training run with a train_state.pt is resumed (--resume), and a stage that finished leaves a .done marker in
# /workspace/logs and is skipped. Knobs (environment variables): K10_ITERS (default 5000), K5_ITERS (default 4000),
# SEEDS (default 0), the same values as docs/distillation.md, and KEEP_EVERY (default 1000: a student copy every
# that many iterations, kept for comparing by rendering). SEEDS are indices: each image gets its own seed from its
# name (trajectory.image_seed), so no two trajectories start from the same noise. Before training, check_noise.py
# checks exactly that and stops the run if it fails; after the trajectories the DINOv3 copy is deleted.
set -euo pipefail
source "$(dirname "$(readlink -f "$0")")/env.sh"
cd "$REPO"
mkdir -p "$LOGS"
export HF_HUB_OFFLINE=1   # everything was downloaded and checked by setup.sh; nothing may change mid-run

TRAJ=.cache/distill/trajectories
RUNS=.cache/distill/runs
K10_ITERS=${K10_ITERS:-5000}
K5_ITERS=${K5_ITERS:-4000}
SEEDS=${SEEDS:-0}
KEEP_EVERY=${KEEP_EVERY:-1000}
DINOV3=.cache/dinov3-vith16plus   # personal licence copy (pod.py pack): needed only for the trajectories

stamp() { echo "[$(date '+%m-%d %H:%M:%S')] $*"; }

train() {  # train <K> <iterations> [extra distill.py arguments]
  local k=$1 iters=$2; shift 2
  local out=$RUNS/k$k marker=$LOGS/k$k.done
  if [ -f "$marker" ]; then stamp "K=$k already done ($out)"; return; fi
  local resume=()
  if [ -f "$out/train_state.pt" ]; then
    resume=(--resume)
  elif [ -f "$out/log.csv" ]; then  # stopped before its first save: nothing to resume, start over
    mv "$out" "$out.failed-$(date +%m%d-%H%M%S)"
  fi
  stamp "K=$k training, $iters iterations ${resume[*]}"
  "$PY" scripts/distill.py --data "$TRAJ" --steps "$k" --iters "$iters" --keep-every "$KEEP_EVERY" "${resume[@]}" "$@"
  touch "$marker"
  stamp "K=$k done: $out/student.safetensors"
}

case "${1:-}" in
  check)
    stamp "3 trajectories (the first includes torch.compile warm-up; the RTX 5060 Ti takes 61 s each)"
    "$PY" scripts/make_trajectories.py --images .cache/distill/images --seeds 0 --limit 3
    first=$(ls "$TRAJ"/*.safetensors | head -1)
    stamp "check_distill on $first (the RTX 5060 Ti: 2.8 s per training step)"
    "$PY" scripts/check_distill.py --trajectory "$first" --steps 10
    stamp "check done"
    ;;
  all)
    exec 9>"$LOGS/run.lock"
    flock -n 9 || { echo "another run.sh all is running (see bash run.sh status)" >&2; exit 1; }
    stamp "start: trajectories (seeds $SEEDS), K=10 ($K10_ITERS it), K=5 ($K5_ITERS it)"
    if [ ! -f "$LOGS/trajectories.done" ]; then
      "$PY" scripts/make_trajectories.py --images .cache/distill/images third_party/idol-sdk/demo/examples \
        --seeds "$SEEDS"
      touch "$LOGS/trajectories.done"
    fi
    if [ -d "$DINOV3" ]; then rm -rf "$DINOV3"; stamp "DINOv3 removed from the pod"; fi
    stamp "trajectories: $(ls "$TRAJ" | wc -l) files, $(du -sh "$TRAJ" | cut -f1)"
    stamp "noise check (a shared starting noise stops the run here, before any training)"
    "$PY" scripts/check_noise.py "$TRAJ"
    train 10 "$K10_ITERS"
    train 5 "$K5_ITERS" --init "$RUNS/k10/student.safetensors"
    stamp "ALL DONE"
    ;;
  start)
    if flock -n "$LOGS/run.lock" true; then
      nohup setsid bash "$(readlink -f "$0")" all >>"$LOGS/all.log" 2>&1 </dev/null &
      sleep 2
      echo "started (pid $!). Log: $LOGS/all.log  Progress: bash $(readlink -f "$0") status"
    else
      echo "already running: bash $(readlink -f "$0") status" >&2
    fi
    ;;
  status)
    flock -n "$LOGS/run.lock" true && state="not running" || state="running"
    echo "run.sh all: $state"
    echo "trajectories: $(ls "$TRAJ" 2>/dev/null | wc -l) files (about 1,053 when complete)"
    for k in 10 5; do
      if [ -f "$LOGS/k$k.done" ]; then echo "K=$k: done"
      elif [ -f "$RUNS/k$k/log.csv" ]; then echo "K=$k: iteration $(tail -1 "$RUNS/k$k/log.csv" | cut -d, -f1)"
      fi
      [ -f "$RUNS/k$k/val.csv" ] && { echo "  val.csv:"; sed 's/^/    /' "$RUNS/k$k/val.csv" | tail -4; }
    done
    echo "--- last log lines"
    tail -5 "$LOGS/all.log" 2>/dev/null || true
    echo "---"
    nvidia-smi --query-gpu=utilization.gpu,memory.used,temperature.gpu,power.draw --format=csv,noheader
    df -h "$WORK" | tail -1
    ;;
  *)
    sed -n '2,13p' "$0"; exit 1 ;;
esac
