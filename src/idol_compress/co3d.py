"""CO3D cameras next to light Idol's: the conversion to OpenCV, and the place of a generated object in a CO3D scene.

CO3D stores cameras the PyTorch3D way: row vectors (X_cam = X_world @ R + T), x to the left and y up, focal length and
principal point in normalised units. Light Idol writes OpenCV matrices: column vectors, x right, y down, pixels.
Background and limits: docs/co3d-cameras.md. Test: scripts/check_co3d_cameras.py"""
import math

import numpy as np

FLIP = np.diag([-1.0, -1.0, 1.0])  # PyTorch3D camera axes (left, up, forward) <-> OpenCV (right, down, forward)


def opencv_camera(viewpoint: dict, image_size: tuple) -> tuple:
    """viewpoint: the "viewpoint" entry of a frame in frame_annotations.jgz. image_size: (height, width), the order of
    the frame's "image" -> "size". -> w2c [4, 4], K [3, 3] in pixels of that frame."""
    height, width = image_size
    w2c = np.eye(4)
    w2c[:3, :3] = FLIP @ np.array(viewpoint['R'], dtype=np.float64).T
    w2c[:3, 3] = FLIP @ np.array(viewpoint['T'], dtype=np.float64)
    units = viewpoint.get('intrinsics_format', 'ndc_norm_image_bounds')
    if units == 'ndc_isotropic':            # CO3Dv2: the shorter side is [-1, 1]
        scale = np.full(2, min(width, height) / 2)
    elif units == 'ndc_norm_image_bounds':  # the first CO3D: each side is [-1, 1]
        scale = np.array([width, height]) / 2
    else:
        raise ValueError(f'unknown intrinsics_format {units!r}')
    fx, fy = np.array(viewpoint['focal_length']) * scale
    cx, cy = np.array([width, height]) / 2 - np.array(viewpoint['principal_point']) * scale
    return w2c, np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]])


def _turn_z_to(d: np.ndarray) -> np.ndarray:
    """The smallest rotation that takes the z axis to the unit vector d."""
    x, y, z = d
    k = 1 / (1 + z)
    return np.array([[1 - x * x * k, -x * y * k, x], [-x * y * k, 1 - y * y * k, y], [-x, -y, z]])


def place_object(camera: dict, w2c: np.ndarray, K: np.ndarray, distance: float) -> np.ndarray:
    """Where the object of <name>.ply belongs in the CO3D scene of its photo.

    camera: the content of <name>_camera.json (corrected camera). w2c, K: opencv_camera() of the same frame.
    distance: from the camera to the object's centre, in the units of that CO3D sequence. One photo cannot tell it: an
    object twice as large and twice as far away looks the same.
    -> M [4, 4], X_co3d = M @ X_ply: one scale for all axes, a rotation and a shift."""
    inner, (x0, y0, x1, y1) = camera['intrinsics'], camera['crop']['box']
    idol_w2c = np.array(camera['ply']['w2c'])
    # Light Idol's camera looks straight at the object, CO3D's usually past it. So turn the object by the angle between
    # the two lines of sight; leaving this out makes an object at the edge of the picture face the wrong way.
    u = x0 + inner['cx'] / inner['width'] * (x1 - x0)
    v = y0 + inner['cy'] / inner['height'] * (y1 - y0)
    ray = np.linalg.solve(K, [u, v, 1.0])
    cosine = 1 / np.linalg.norm(ray)
    ray = ray * cosine
    half_width = idol_w2c[2, 3] * inner['width'] / 2 / inner['fx']  # of the crop at the object, in .ply units
    focal = math.sqrt(K[0, 0] * K[1, 1]) / cosine ** 1.5            # pixels per unit at distance 1 along that ray
    scale = (x1 - x0) / 2 * distance / focal / half_width
    in_camera = np.eye(4)
    in_camera[:3, :3] = scale * _turn_z_to(ray) @ idol_w2c[:3, :3]
    in_camera[:3, 3] = distance * ray
    return np.linalg.inv(w2c) @ in_camera
