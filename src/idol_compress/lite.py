"""Light Idol: one photo in, a 3D Gaussian .ply and the camera of that photo out. Usage guide: docs/idol-lite.md

    from idol_compress.lite import IdolLite
    idol = IdolLite()                                   # INT8 DiT + 10 steps; loads the models once
    result = idol.generate('frame000001.jpg', 'out/', mask='masks/frame000001.png')
    result.ply_path, result.camera, result.seconds, result.peak_vram_gib
    idol.close()                                        # give the GPU memory back

The SDK crops the photo around the object but does not say where, and its camera belongs to that crop. To record the
crop, this module finds the object's alpha first (the given mask, the photo's own alpha, or the SDK's background
remover), repeats the SDK's box arithmetic on it, and hands the SDK the image with that alpha, which it uses as is.
The model therefore sees exactly the pixels it would see without this module (scripts/check_lite_wrapper.py).

The camera Idol predicts does not fit the photo (too small, and turned at 10 steps), so generate() corrects it against
the photo before writing it (camera_fit.py, needs gsplat). The prediction stays in the file under "idol"."""
import dataclasses
import gc
import importlib.util
import json
import os
import time
from dataclasses import dataclass
from typing import Optional, Union

import numpy as np
import torch
from PIL import Image, ImageFilter, ImageOps

from idol.preprocess import CROP_MARGIN, has_real_alpha

from . import embedding as embedding_file
from .camera_fit import Camera, fit_camera
from .config import load_config
from .env import REPO_ROOT
from .loading import load_pipeline
from .render import load_ply
from .runner import GIB, StagedRunner

DEFAULT_CONFIG = 'configs/int8_steps10.yaml'
CAMERA_FORMAT = 'idol-lite camera v1'
LOOSE_PIECE = 0.05  # drop_loose_pieces
# Gaussian.save_ply turns the object for PLY viewers: (x, y, z) -> (x, -z, y). Rows of p_ply = PLY_FROM_IDOL @ p_idol.
PLY_FROM_IDOL = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)

ImageLike = Union[str, os.PathLike, Image.Image]


@dataclass
class LiteResult:
    ply_path: str         # standard 3DGS PLY
    camera: dict          # the content of <name>_camera.json
    seconds: float        # this photo, without loading the models and without writing the files
    peak_vram_gib: float  # most GPU memory in tensors; nvidia-smi shows more (run.json: peak_reserved_gib)
    camera_path: str
    input_path: str       # the 1024 x 1024 image the model saw
    run_path: str         # settings, seconds per stage, memory
    camera_reliable: Optional[bool]  # does the corrected camera fit the photo (IoU >= 0.85)? None: not corrected
    embedding_path: Optional[str] = None  # <name>_embedding.json, the photo's feature vector (embedding.py)


def load_photo(image: ImageLike) -> Image.Image:
    """RGB or RGBA, turned upright when the file says the camera was held sideways (EXIF, phone photos)."""
    if not isinstance(image, Image.Image):
        image = Image.open(image)
    image = ImageOps.exif_transpose(image)
    if image.mode in ('RGB', 'RGBA'):
        return image
    return image.convert('RGBA' if 'A' in image.mode or 'transparency' in image.info else 'RGB')


def load_mask(mask: ImageLike, size: tuple) -> Image.Image:
    """Object mask -> 0 / 255. Values from half of the range up are object: the crop follows every non-zero alpha
    pixel, so the faint values of a soft mask (CO3D stores probabilities) would make the box far too large."""
    if not isinstance(mask, Image.Image):
        mask = Image.open(mask)
    if mask.size != size:
        raise ValueError(f'mask is {mask.size[0]} x {mask.size[1]} but the photo is {size[0]} x {size[1]}')
    values = np.asarray(mask if mask.mode in ('1', 'L', 'I;16', 'I', 'F') else mask.convert('L')).astype(np.float64)
    top = values.max()
    if top <= 0:
        raise ValueError('the mask is empty (no object pixels)')
    full = 1.0 if top <= 1 else 255.0 if top <= 255 else 65535.0
    object_pixels = values >= full / 2
    if not object_pixels.any():
        raise ValueError(f'the mask has no object pixels (largest value {top:g} of {full:g})')
    return Image.fromarray(object_pixels.astype(np.uint8) * 255)


def crop_box(alpha: Image.Image, margin: float) -> list:
    """The square idol.preprocess.preprocess_image cuts out, in pixels of its resized image (same arithmetic)."""
    ys, xs = np.nonzero(np.array(alpha.filter(ImageFilter.MinFilter(3))))
    if len(xs) == 0:
        raise ValueError('no object found in the photo; give a mask')
    left, top, right, bottom = xs.min(), ys.min(), xs.max(), ys.max()
    center_x, center_y = (left + right) / 2, (top + bottom) / 2
    half = max(right - left, bottom - top) / 2 * margin
    if half < 1:
        raise ValueError('the object is only a pixel or two wide; check the mask')
    return [int(center_x - half), int(center_y - half), int(center_x + half), int(center_y + half)]


def drop_loose_pieces(alpha: Image.Image) -> tuple:
    """-> the alpha without its small separate pieces, and how many were dropped. Background removal leaves bits of a
    cluttered background behind (a cable next to a cup), and the model turns them into 3D. A piece stays if it has at
    least LOOSE_PIECE of the largest piece's area, so a pair of shoes stays a pair."""
    from scipy import ndimage

    values = np.asarray(alpha)
    labels, count = ndimage.label(values >= 32, structure=np.ones((3, 3)))  # 32: faint haze must not join two pieces
    if count < 2:
        return alpha, 0
    areas = np.bincount(labels.ravel())
    areas[0] = 0  # the background
    keep = areas >= LOOSE_PIECE * areas.max()
    near = ndimage.binary_dilation(keep[labels], iterations=3)  # the soft edge of what stays
    return Image.fromarray(np.where(near, values, 0).astype(np.uint8)), int(count - keep.sum())


def require_gsplat() -> None:
    if importlib.util.find_spec('gsplat') is None:
        raise RuntimeError('correcting the camera needs gsplat: run "python scripts/build_gsplat.py", or switch the '
                           'correction off (fit_camera=False, --no-fit-camera) and do not rely on the camera')


def camera_record(idol: dict, image_size: int, source_size: tuple, box: list, fitted: Optional[Camera] = None,
                  fit_report: Optional[dict] = None) -> dict:
    """The content of <name>_camera.json. idol: the model's prediction, fitted: the corrected camera, if there is one."""
    camera = fitted or Camera.from_idol(idol)
    w2c, K = camera.w2c(), camera.K(image_size)

    def inverse(m):  # of a rotation and a translation
        out = np.eye(4)
        out[:3, :3], out[:3, 3] = m[:3, :3].T, -m[:3, :3].T @ m[:3, 3]
        return out

    ply_w2c = w2c @ PLY_FROM_IDOL.T
    return {
        'format': CAMERA_FORMAT,
        'camera_axes': 'OpenCV: x right, y down, z forward; matrices are row-major and multiply column vectors',
        'world': 'Idol object frame: z up, object centre at the origin, object inside [-0.5, 0.5]^3',
        'source': 'corrected to fit the photo' if fitted else 'predicted by Idol, not corrected',
        'fit': fit_report,
        'idol': {'yaw': idol['yaw'], 'pitch': idol['pitch'], 'radius': idol['radius'], 'fov_deg': idol['fov']},
        'w2c': w2c.tolist(),
        'c2w': inverse(w2c).tolist(),
        'ply': {
            'world': 'coordinates as stored in the .ply: (x, y, z)_ply = (x, -z, y)_idol. '
                     'Use these matrices with the .ply file',
            'w2c': ply_w2c.tolist(),
            'c2w': inverse(ply_w2c).tolist(),
        },
        'intrinsics': {'width': image_size, 'height': image_size, 'fx': K[0, 0], 'fy': K[1, 1],
                       'cx': K[0, 2], 'cy': K[1, 2]},
        'crop': {'source_size': list(source_size), 'box': box},
    }


class IdolLite:
    """config: a run config (configs/*.yaml), looked up from the current folder, then from the repository.
    Creating it loads the models (minutes) and the first generate() compiles (minutes), so keep one object and call
    generate() for every photo."""

    def __init__(self, config: str = DEFAULT_CONFIG, device: str = 'cuda', log=print):
        path = config if os.path.exists(config) else os.path.join(REPO_ROOT, config)
        self.config = load_config(path)
        self.config.runtime.device = device
        self.pipe = load_pipeline(self.config, log=log)
        self.runner = StagedRunner(self.pipe)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        """Free the GPU memory. The object cannot generate afterwards."""
        self.pipe = self.runner = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _find_object(self, image: ImageLike, mask: Optional[ImageLike], margin: float, drop_loose: bool) -> tuple:
        """-> the photo at the SDK's working size with the object's alpha, the photo's size, the crop box in photo
        pixels, the object's mask in the image the model sees, where the alpha came from, and the pieces dropped."""
        photo = load_photo(image)
        width, height = photo.size
        if mask is not None:
            photo = photo.convert('RGB')
            photo.putalpha(load_mask(mask, photo.size))
            source = 'mask'
        else:
            source = 'alpha' if has_real_alpha(photo) else 'background removal'
        scale = self.pipe.config['image_size'] / min(width, height)
        size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
        photo = photo.resize(size, Image.LANCZOS)
        if source == 'background removal':
            photo = self.pipe.background_remover.remove_background(photo.convert('RGB'))
        alpha, dropped = photo.getchannel(3), 0
        if drop_loose and source == 'background removal':
            alpha, dropped = drop_loose_pieces(alpha)
            if dropped:
                photo.putalpha(alpha)
        x0, y0, x1, y1 = crop_box(alpha, margin)
        seen = alpha.filter(ImageFilter.MinFilter(3)).crop([x0, y0, x1, y1])
        seen = np.asarray(seen.resize((self.pipe.config['image_size'],) * 2, Image.LANCZOS)) >= 128
        sx, sy = width / size[0], height / size[1]
        return photo, (width, height), [x0 * sx, y0 * sy, x1 * sx, y1 * sy], seen, source, dropped

    def _prefix_tokens(self) -> int:
        config = getattr(self.pipe.image_encoder.dinov3, 'config', None)
        return 1 + getattr(config, 'num_register_tokens', embedding_file.PREFIX_TOKENS - 1)

    @torch.no_grad()
    def embed(self, image: ImageLike, mask: Optional[ImageLike] = None, mode: str = 'real',
              drop_loose: bool = False) -> tuple:
        """Only the feature vectors of a photo, without generating: the same object finding, crop and DINOv3 tokens
        as generate(), skipping the FLUX.2 VAE and the DiT. -> ({kind: vector}, the 1024 x 1024 image encoded)."""
        if self.pipe is None:
            raise RuntimeError('this IdolLite is closed; create a new one')
        photo = self._find_object(image, mask, CROP_MARGIN[mode], drop_loose)[0]
        prepared = self.pipe.preprocess(photo, mode=mode, crop_margin=None)  # as StagedRunner, crop_margin=None
        pixels = torch.from_numpy(np.array(prepared)).permute(2, 0, 1).float().div(255.0)[None].to(self.pipe.device)
        tokens = self.pipe.image_encoder._dinov3_tokens(pixels)  # SDK helper: what ImageEncoder puts in feature1
        prefix = self._prefix_tokens()
        return {kind: embedding_file.from_tokens(tokens, kind, prefix) for kind in embedding_file.KINDS}, prepared

    def generate(self, image: ImageLike, out_dir: str, mask: Optional[ImageLike] = None, mode: str = 'real',
                 seed: int = 42, name: Optional[str] = None, fit_camera: bool = True,
                 drop_loose: bool = False, embedding: bool = True) -> LiteResult:
        """image: photo of one object (path or PIL image). Its alpha channel, if it has one, marks the object.
        mask: object mask of the same size (path or PIL image), used instead of the automatic background removal.
        mode: 'real' (photos: the crop is 1.7 x the object) or 'synthetic' (renders, generated images: 1.2 x).
        name: start of the output file names, default the photo's file name.
        fit_camera: correct the predicted camera so that the object renders onto the photo (3 to 4 s, needs gsplat).
        drop_loose: after the automatic background removal, drop small pieces that do not touch the object (bits of a
        cluttered background). Off by default: the model then sees exactly what the original Idol would see.
        embedding: also write <name>_embedding.json, the photo's feature vector for similar objects (embedding.py),
        taken from the DINOv3 tokens the generation computes anyway."""
        if self.pipe is None:
            raise RuntimeError('this IdolLite is closed; create a new one')
        if mode not in CROP_MARGIN:
            raise ValueError(f'mode {mode!r}, expected one of {sorted(CROP_MARGIN)}')
        if fit_camera:
            require_gsplat()
        if name is None:
            if isinstance(image, Image.Image):
                raise ValueError('give a name when the image is not a file')
            name = os.path.splitext(os.path.basename(image))[0]
        cuda = self.pipe.device.type == 'cuda'
        gen = dataclasses.replace(self.config.generation, mode=mode, crop_margin=None, seed=seed)

        if cuda:
            torch.cuda.reset_peak_memory_stats(self.pipe.device)
        start = time.perf_counter()
        photo, source_size, box, seen, alpha_source, dropped = self._find_object(image, mask, CROP_MARGIN[mode],
                                                                                 drop_loose)
        object_seconds = time.perf_counter() - start
        peak = torch.cuda.max_memory_allocated(self.pipe.device) / GIB if cuda else 0.0
        kept = {}

        def keep_vector(cond):  # the class token of the DINOv3 tokens, before the DiT runs
            start = time.perf_counter()
            kept['vector'] = embedding_file.from_tokens(cond['feature1'], 'cls', self._prefix_tokens())
            kept['seconds'] = time.perf_counter() - start

        output, report = self.runner(photo, gen, on_encoded=keep_vector if embedding else None)
        seconds, peak = object_seconds + report.total_seconds, max(peak, report.peak_allocated_gib)

        os.makedirs(out_dir, exist_ok=True)
        paths = {k: os.path.join(out_dir, name + end) for k, end in
                 (('ply', '.ply'), ('camera', '_camera.json'), ('input', '_input.png'), ('run', '_run.json'))}
        output.gaussian.save_ply(paths['ply'])
        output.preprocessed_image.save(paths['input'])
        embedding_path, embedding_seconds = None, 0.0
        if embedding:
            start = time.perf_counter()
            embedding_path = os.path.join(out_dir, name + '_embedding.json')
            embedding_file.save(embedding_path, kept['vector'], 'cls', mode)
            embedding_seconds = kept['seconds'] + time.perf_counter() - start
        fitted = fit_report = None
        fit_seconds = 0.0
        if fit_camera:
            start = time.perf_counter()
            fitted, fit_report = self._fit_camera(paths['ply'], output, seen)
            fit_seconds = time.perf_counter() - start
            seconds += fit_seconds
        camera = camera_record(output.camera, self.pipe.config['image_size'], source_size, box, fitted, fit_report)
        run = {
            'format': 'idol-lite run v1', 'image': name if isinstance(image, Image.Image) else os.path.basename(image),
            'object_from': alpha_source, 'loose_pieces_dropped': dropped,
            'config': self.config.name, 'compress': self.config.compress,
            'generation': dataclasses.asdict(gen), 'seconds': round(seconds, 3),
            'peak_vram_gib': round(peak, 3), 'find_object_s': round(object_seconds, 4),
            'fit_camera_s': round(fit_seconds, 4), 'embedding_s': round(embedding_seconds, 5), **report.row(),
            'gpu': torch.cuda.get_device_name(self.pipe.device) if cuda else 'cpu', 'torch': torch.__version__,
        }
        for key, record in (('camera', camera), ('run', run)):
            with open(paths[key], 'w', encoding='utf-8') as f:
                json.dump(record, f, indent=2, ensure_ascii=False)
        return LiteResult(ply_path=paths['ply'], camera=camera, seconds=seconds, peak_vram_gib=peak,
                          camera_path=paths['camera'], input_path=paths['input'], run_path=paths['run'],
                          camera_reliable=fit_report['reliable'] if fit_report else None,
                          embedding_path=embedding_path)

    def _fit_camera(self, ply_path: str, output, seen: np.ndarray) -> tuple:
        device = self.pipe.device
        photo = torch.from_numpy(np.asarray(output.preprocessed_image, dtype=np.float32) / 255.0).to(device)
        return fit_camera(load_ply(ply_path, device), photo, torch.from_numpy(seen).to(device),
                          Camera.from_idol(output.camera))
