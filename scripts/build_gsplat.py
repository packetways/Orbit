"""Build and install gsplat (the CUDA Gaussian rasterizer used for evaluation renders) on Windows, without a
system-wide CUDA Toolkit and without administrator rights.

usage: python scripts/build_gsplat.py [--arch 12.0] [--prepare-only]

Steps (each skipped when already done):
  1. nvcc 12.8: NVIDIA's official per-component zips (nvcc, cudart, cccl, profiler_api) from
     developer.download.nvidia.com, SHA-256 checked, merged into .cache/cuda-12.8. A CUDA_HOME that already has
     bin/nvcc.exe is used instead.
  2. Python headers on an ASCII path: a Python installed under a non-ASCII user folder (C:\\Users\\홍길동) breaks
     the compiler's include path, so include/ and libs/ are copied to .cache/py<ver>.
  3. gsplat source: the PyPI sdist, SHA-256 checked, unpacked into .cache/src.
  4. Build inside the Visual Studio 2022 x64 environment with the workarounds of docs/setup-windows.md.
On Linux none of this is needed: `pip install gsplat` builds it."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GSPLAT_VERSION = '1.5.3'
CUDA_REDIST = 'https://developer.download.nvidia.com/compute/cuda/redist/'
CUDA_MANIFEST = 'redistrib_12.8.1.json'
CUDA_COMPONENTS = ('cuda_nvcc', 'cuda_cudart', 'cuda_cccl', 'cuda_profiler_api')


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def download(url: str, path: str, digest: str):
    if not (os.path.exists(path) and sha256(path) == digest):
        print(f'  downloading {url}')
        urllib.request.urlretrieve(url, path)
    if sha256(path) != digest:
        raise SystemExit(f'SHA-256 mismatch for {path}')


def ensure_cuda(cache: str) -> str:
    home = os.environ.get('CUDA_HOME') or os.environ.get('CUDA_PATH')
    if home and os.path.exists(os.path.join(home, 'bin', 'nvcc.exe')):
        print(f'[1/4] nvcc: using CUDA_HOME={home}')
        return home
    home = os.path.join(cache, 'cuda-12.8')
    if os.path.exists(os.path.join(home, 'bin', 'nvcc.exe')):
        print(f'[1/4] nvcc: {home} (already there)')
        return home
    print(f'[1/4] nvcc: fetching CUDA 12.8 components into {home}')
    downloads = os.path.join(cache, 'cuda-dl')
    os.makedirs(downloads, exist_ok=True)
    with urllib.request.urlopen(CUDA_REDIST + CUDA_MANIFEST) as r:
        manifest = json.load(r)
    for name in CUDA_COMPONENTS:
        entry = manifest[name]['windows-x86_64']
        archive = os.path.join(downloads, os.path.basename(entry['relative_path']))
        download(CUDA_REDIST + entry['relative_path'], archive, entry['sha256'])
        with zipfile.ZipFile(archive) as z:
            top = os.path.splitext(os.path.basename(archive))[0] + '/'
            for member in z.infolist():
                if member.is_dir() or not member.filename.startswith(top):
                    continue
                target = os.path.join(home, member.filename[len(top):])
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(member) as src, open(target, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
    return home


def ensure_python_headers(cache: str):
    base = sys.base_prefix
    if base.isascii():
        print(f'[2/4] Python headers: {base} is an ASCII path, nothing to do')
        return None
    dst = os.path.join(cache, f'py{sys.version_info.major}{sys.version_info.minor}')
    for sub in ('include', 'libs'):
        shutil.copytree(os.path.join(base, sub), os.path.join(dst, sub), dirs_exist_ok=True)
    print(f'[2/4] Python headers: copied include/ and libs/ to {dst} (non-ASCII install path)')
    return dst


def ensure_gsplat_source(cache: str) -> str:
    src_root = os.path.join(cache, 'src')
    src = os.path.join(src_root, f'gsplat-{GSPLAT_VERSION}')
    if os.path.exists(os.path.join(src, 'setup.py')):
        print(f'[3/4] gsplat source: {src} (already there)')
        return src
    os.makedirs(src_root, exist_ok=True)
    with urllib.request.urlopen(f'https://pypi.org/pypi/gsplat/{GSPLAT_VERSION}/json') as r:
        sdist = next(u for u in json.load(r)['urls'] if u['packagetype'] == 'sdist')
    archive = os.path.join(src_root, sdist['filename'])
    download(sdist['url'], archive, sdist['digests']['sha256'])
    with tarfile.open(archive) as t:
        t.extractall(src_root, filter='data')
    print(f'[3/4] gsplat source: {src}')
    return src


def msvc_environment() -> dict:
    vswhere = os.path.join(os.environ['ProgramFiles(x86)'], 'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
    # VS 2022 (17.x): CUDA 12.8 supports its MSVC; newer Visual Studio versions are not supported by nvcc 12.8
    install = subprocess.run([vswhere, '-products', '*', '-version', '[17.0,18.0)', '-latest', '-requires',
                              'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                             capture_output=True, text=True).stdout.strip()
    if not install:
        raise SystemExit('Visual Studio 2022 (Build Tools) with the C++ x64 tools is required')
    vcvars = os.path.join(install, 'VC', 'Auxiliary', 'Build', 'vcvars64.bat')
    # print the environment from Python as ASCII JSON: `set` would print non-ASCII values in the console code page
    dump = f'"{sys.executable}" -c "import json,os;print(json.dumps(dict(os.environ)))"'
    out = subprocess.run(f'"{vcvars}" >nul && {dump}', shell=True, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--arch', default='12.0', help='TORCH_CUDA_ARCH_LIST (12.0 = RTX 50 series)')
    parser.add_argument('--cache', default=os.path.join(ROOT, '.cache'))
    parser.add_argument('--prepare-only', action='store_true', help='steps 1-3 only')
    args = parser.parse_args()
    if os.name != 'nt':
        raise SystemExit('Windows only; on Linux run: pip install gsplat')

    cuda_home = ensure_cuda(args.cache)
    py_headers = ensure_python_headers(args.cache)
    src = ensure_gsplat_source(args.cache)
    if args.prepare_only:
        return

    env = msvc_environment()
    tmp = os.path.join(args.cache, 'tmp')
    os.makedirs(tmp, exist_ok=True)
    env.update({
        'CUDA_HOME': cuda_home, 'CUDA_PATH': cuda_home, 'PATH': os.path.join(cuda_home, 'bin') + ';' + env['PATH'],
        'TORCH_CUDA_ARCH_LIST': args.arch, 'DISTUTILS_USE_SDK': '1', 'MAX_JOBS': env.get('MAX_JOBS', '8'),
        'VSLANG': '1033',                         # English compiler messages where the language pack exists
        'TORCH_DONT_CHECK_COMPILER_ABI': '1',     # torch cannot parse a localised `cl` banner
        'TMP': tmp, 'TEMP': tmp,                  # keep build paths ASCII
    })
    if py_headers:
        env['INCLUDE'] = env.get('INCLUDE', '') + ';' + os.path.join(py_headers, 'include')
        env['LIB'] = env.get('LIB', '') + ';' + os.path.join(py_headers, 'libs')
    log = os.path.join(args.cache, 'gsplat_build.log')
    print(f'[4/4] building gsplat {GSPLAT_VERSION} for sm_{args.arch.replace(".", "")} (10-20 min), log: {log}')
    with open(log, 'w', encoding='utf-8', errors='replace') as f:
        code = subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-build-isolation', '--force-reinstall',
                               '--no-deps', src], env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    if code != 0:
        raise SystemExit(f'build failed, see {log}')
    check = subprocess.run([sys.executable, '-c', 'import gsplat, gsplat.cuda._backend; print(gsplat.__version__)'],
                           capture_output=True, text=True)
    print('installed gsplat', check.stdout.strip() or check.stderr.strip()[-300:])


if __name__ == '__main__':
    main()
