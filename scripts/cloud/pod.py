"""(1-5, cloud) This PC's side of the rented-GPU run (docs/setup-cloud.md): pack the upload, reach the pod over SSH,
fetch the trained students.

usage (repo root, .venv python):
  python scripts/cloud/pod.py pack            # .cache/cloud/upload.tar: code + training images + DINOv3 (~4 GB)
  python scripts/cloud/pod.py connect "ssh root@1.2.3.4 -p 12345 -i ~/.ssh/id_ed25519"
                                              # paste the pod's "SSH over exposed TCP" line; saved for the others
  python scripts/cloud/pod.py upload          # send the tar and unpack it in /workspace
  python scripts/cloud/pod.py run "<command>" # run a shell command on the pod, e.g. "bash .../setup.sh"
  python scripts/cloud/pod.py status          # run.sh status on the pod
  python scripts/cloud/pod.py fetch k10       # student files + losses -> .cache/distill/runs/k10/ (also k5)
  python scripts/cloud/pod.py wipe-dinov3     # delete the pod's DINOv3 copy (needed only for the trajectories)

The pod must have a public IP (SCP does not work through RunPod's basic SSH proxy). The key is
~/.ssh/runpod_idol_ed25519 (its .pub goes into RunPod's settings); pods' host keys go to .cache/cloud/known_hosts,
not ~/.ssh/known_hosts, because pods reuse addresses."""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLOUD = os.path.join(REPO_ROOT, '.cache', 'cloud')
POD_FILE = os.path.join(CLOUD, 'pod.json')
TAR = os.path.join(CLOUD, 'upload.tar')
KEY = os.path.join(os.path.expanduser('~'), '.ssh', 'runpod_idol_ed25519')
REMOTE_REPO = '/workspace/idol-compress'

CODE = ['README.md', 'pyproject.toml', 'requirements.txt', 'configs', 'docs', 'scripts', 'src',
        'third_party/idol-sdk']
SKIP = {'.git', '__pycache__', '.venv', '.cache', 'build'}
IMAGES = '.cache/distill/images'           # only the folder itself: rejected/ is not training data
DINOV3 = '.cache/dinov3-vith16plus'        # personal licence copy: kept off anything shared, wiped after use
FETCH = ['student.safetensors', 'student_best.safetensors', 'log.csv', 'val.csv']


def tool(name: str) -> str:
    """Windows' own OpenSSH when present (its key-permission check matches how ssh-keygen.exe wrote the key)."""
    system = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'OpenSSH', name + '.exe')
    return system if os.path.isfile(system) else name


def options(port: str, flag: str) -> list:
    os.makedirs(CLOUD, exist_ok=True)
    return [flag, port, '-i', KEY, '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=accept-new',
            '-o', f'UserKnownHostsFile={os.path.join(CLOUD, "known_hosts")}', '-o', 'ServerAliveInterval=30',
            '-o', 'ServerAliveCountMax=6']


def pod() -> dict:
    if not os.path.isfile(POD_FILE):
        sys.exit('no pod yet: python scripts/cloud/pod.py connect "<SSH over exposed TCP line>"')
    with open(POD_FILE, encoding='utf-8') as f:
        return json.load(f)


def ssh(command: str, check: bool = True) -> int:
    p = pod()
    code = subprocess.call([tool('ssh'), *options(p['port'], '-p'), f'root@{p["host"]}', command])
    if check and code:
        sys.exit(f'remote command failed (exit {code}): {command}')
    return code


def files_under(rel: str):
    path = os.path.join(REPO_ROOT, rel)
    if os.path.isfile(path):
        yield rel
        return
    for root, dirs, names in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.endswith('.egg-info'))
        for name in sorted(names):
            if not name.endswith('.pyc'):
                yield os.path.relpath(os.path.join(root, name), REPO_ROOT).replace(os.sep, '/')


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 24), b''):
            h.update(block)
    return h.hexdigest()


def pack(_args):
    images = sorted(n for n in os.listdir(os.path.join(REPO_ROOT, IMAGES)) if n.endswith('.png'))
    dinov3 = sorted(os.listdir(os.path.join(REPO_ROOT, DINOV3)))
    entries = [f for rel in CODE for f in files_under(rel)]
    entries += [f'{IMAGES}/{n}' for n in images] + [f'{IMAGES}/prompts.json']
    entries += [f'{DINOV3}/{n}' for n in dinov3]
    t = time.time()
    manifest = {'created': time.strftime('%Y-%m-%d %H:%M'), 'images': len(images),
                'sha256': {f'{DINOV3}/model.safetensors': sha256(os.path.join(REPO_ROOT, DINOV3, 'model.safetensors'))}}
    print(f'hashed DINOv3 in {time.time() - t:.0f} s')
    os.makedirs(CLOUD, exist_ok=True)
    with tarfile.open(TAR + '.part', 'w', format=tarfile.PAX_FORMAT) as tar:
        for rel in entries:
            path = os.path.join(REPO_ROOT, rel)
            info = tar.gettarinfo(path, arcname=f'idol-compress/{rel}')
            info.uid = info.gid = 0
            info.uname = info.gname = 'root'
            if rel.endswith('.sh'):  # shell scripts must reach Linux with LF endings and run as programs
                data = open(path, 'rb').read().replace(b'\r\n', b'\n')
                info.size, info.mode = len(data), 0o755
                tar.addfile(info, io.BytesIO(data))
            else:
                with open(path, 'rb') as f:
                    tar.addfile(info, f)
        data = json.dumps(manifest, indent=1).encode()
        info = tarfile.TarInfo('idol-compress/cloud_manifest.json')
        info.size, info.mtime = len(data), int(time.time())
        tar.addfile(info, io.BytesIO(data))
    os.replace(TAR + '.part', TAR)
    code = sum(1 for e in entries if not e.startswith('.cache/'))
    print(f'{TAR}: {os.path.getsize(TAR) / 2**30:.2f} GiB '
          f'({code} code files, {len(images)} training images, DINOv3 {len(dinov3)} files)')


def connect(args):
    line = ' '.join(args.line)
    if 'ssh.runpod.io' in line:
        sys.exit('that is the basic SSH proxy line, which cannot copy files. The pod needs a public IP: use the '
                 '"SSH over exposed TCP" line (docs/setup-cloud.md)')
    host = re.search(r'root@([\w.\-]+)', line)
    port = re.search(r'-p\s*(\d+)', line)
    if not host or not port:
        sys.exit('expected something like: ssh root@1.2.3.4 -p 12345 -i ~/.ssh/id_ed25519')
    os.makedirs(CLOUD, exist_ok=True)
    with open(POD_FILE, 'w', encoding='utf-8') as f:
        json.dump({'host': host.group(1), 'port': port.group(1)}, f)
    print(f'pod: root@{host.group(1)} port {port.group(1)}')
    ssh('nvidia-smi -L && df -h /workspace | tail -1 && free -g | head -2')


def upload(_args):
    if not os.path.isfile(TAR):
        sys.exit('pack first: python scripts/cloud/pod.py pack')
    p = pod()
    t = time.time()
    code = subprocess.call([tool('scp'), *options(p['port'], '-P'), TAR, f'root@{p["host"]}:/workspace/upload.tar'])
    if code:
        sys.exit(f'scp failed (exit {code}); run upload again')
    print(f'sent {os.path.getsize(TAR) / 2**30:.2f} GiB in {(time.time() - t) / 60:.1f} min')
    ssh('cd /workspace && tar xf upload.tar && rm upload.tar && ls idol-compress')


def fetch(args):
    out = os.path.join(REPO_ROOT, '.cache', 'distill', 'runs', args.run)
    os.makedirs(out, exist_ok=True)
    p = pod()
    remote = [f'root@{p["host"]}:{REMOTE_REPO}/.cache/distill/runs/{args.run}/{n}' for n in FETCH]
    code = subprocess.call([tool('scp'), *options(p['port'], '-P'), *remote, out])
    if code:
        sys.exit(f'scp failed (exit {code})')
    for name in FETCH:
        path = os.path.join(out, name)
        print(f'  {path}: {os.path.getsize(path) / 2**20:.1f} MiB')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('pack').set_defaults(func=pack)
    c = sub.add_parser('connect')
    c.add_argument('line', nargs='+')
    c.set_defaults(func=connect)
    sub.add_parser('upload').set_defaults(func=upload)
    r = sub.add_parser('run')
    r.add_argument('remote', nargs='+')
    r.set_defaults(func=lambda a: sys.exit(ssh(' '.join(a.remote), check=False)))
    sub.add_parser('status').set_defaults(func=lambda a: ssh(f'bash {REMOTE_REPO}/scripts/cloud/run.sh status'))
    f = sub.add_parser('fetch')
    f.add_argument('run', choices=['k10', 'k5'])
    f.set_defaults(func=fetch)
    sub.add_parser('wipe-dinov3').set_defaults(
        func=lambda a: ssh(f'rm -rf {REMOTE_REPO}/{DINOV3} && echo "DINOv3 removed from the pod"'))
    args = parser.parse_args()
    if args.command != 'pack' and not os.path.isfile(KEY):
        sys.exit(f'{KEY} not found: create it first (docs/setup-cloud.md)')
    args.func(args)


if __name__ == '__main__':
    main()
