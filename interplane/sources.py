"""NOMAD source files: download, verify and read NeXus arrays at native resolution.

TEM fields are checked against the manifest (array SHA-256 and the NeXus axis
calibration in nm). SBF-SEM planes are checked by file SHA-256 and their 7 nm axes.
"""
import hashlib
import json
import os
import subprocess
import urllib.parse
import uuid
from functools import lru_cache
from pathlib import Path

import h5py
import numpy as np

from .paths import DATA, MANIFEST

RAW = 'https://nomad.physik.hu-berlin.de/backend/api/v1/uploads/NE1mfyAZTMGXYMzBg_bhCQ/raw/'
SBF_PREFIX = 'SEM_nxs_files/03_Image_sequence_sorted_Hackathon'
SBF_SHAPE, SBF_PITCH_NM = (4068, 4638), 7.0
SBF_DRAWING_PIXELS = 136179
SBF_FILES = {
    '0025': '761e1a605bf9f959c0ef7da6820da1129df5cfc1e711adbf0c96cbed28f5911d',
    '0026': 'ba89657b671ad43338df9cc437f9544cbd1e4897317923a8e344b29e6b286850',
    '0027': 'b4fd92e5ed84ffc0c9db99a9527630a1f084b1196670b0a7a5890427db4b5040',
    '0028': 'edb49cdee8159a679a41c067742a1db590646cd359d175f1e8e51483d6d95b29',
    '0029': 'ed6b01152b6679fd3bcb5fdd44640d750c351abad813a667806fe99c18a51a24',
    '0030': 'd81473e7e6977257cfc864eda48142cc7c48e7b5c2107c71cab3379f14e46f03',
    '0031': '07b71890386c32e76ed9606636001b2f8f8da8aa14d94c270c777c842a9428c0',
    '0031_Basalamina': '668a35e629d4fd59121138a5f8439ceeda5359c3922d8642294fcafb7ec0d329',
}
SBF_PLANES = tuple(k for k in SBF_FILES if k.isdigit())


@lru_cache(maxsize=1)
def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding='utf-8'))


def marked() -> dict:
    return {k: v for k, v in manifest()['fields'].items() if v['role'] == 'marked'}


def groups() -> tuple:
    return tuple(manifest()['exclusion_groups'])


def array_sha256(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def download(relative: str, root: Path = DATA) -> Path:
    """Fetch one raw upload file to root/relative unless present. Returns the local path."""
    target = root / relative
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f'{target.name}.{uuid.uuid4().hex}.part')
    curl = 'curl.exe' if os.name == 'nt' else 'curl'
    subprocess.run([curl, '-fsSL', '--retry', '3', '--proto', '=https', '--max-time', '600',
                    '-o', str(temporary), RAW + urllib.parse.quote(relative)], check=True)
    temporary.replace(target)
    return target


def _axes_nm(group, shape) -> tuple[float, float]:
    steps = []
    for axis, size in zip(('axis_i', 'axis_j'), shape[::-1]):
        dataset = group[axis]
        unit = dataset.attrs.get('units', '')
        unit = unit.decode() if isinstance(unit, bytes) else unit
        scale = {'nm': 1.0, 'um': 1000.0, 'µm': 1000.0}.get(unit)
        values = np.asarray(dataset, dtype=np.float64)
        if scale is None or values.shape != (size,):
            raise ValueError(f'Unexpected {axis} axis ({unit}, {values.shape})')
        diffs = np.diff(values) * scale
        if not np.allclose(diffs, diffs[0], rtol=1e-5, atol=1e-5):
            raise ValueError(f'Non-uniform {axis} calibration')
        steps.append(float(diffs[0]))
    return steps[0], steps[1]


def _read(path: Path, dataset: str, axes: bool):
    with h5py.File(path, 'r') as handle:
        data = np.asarray(handle[dataset])
        steps = _axes_nm(handle[dataset.rsplit('/', 1)[0]], data.shape) if axes else None
    return data, steps


def tem_field(field: str, root: Path = DATA, fetch: bool = False):
    """Return (image uint8 HxW, drawing bool HxW or None, pitch_nm) for one manifest field."""
    entry = manifest()['fields'][field]
    shape = tuple(manifest()['shape_yx'])
    out = []
    for role in ('image', 'drawing'):
        spec = entry.get(role)
        if spec is None:
            out.append(None)
            continue
        path = download(spec['path'], root) if fetch else root / spec['path']
        data, steps = _read(path, spec['dataset'], role == 'image')
        if data.shape != shape or data.dtype != np.uint8:
            raise ValueError(f'{path}: expected uint8 {shape}, got {data.dtype} {data.shape}')
        if array_sha256(data) != spec['sha256_uint8_c_order']:
            raise ValueError(f'{path}: array SHA-256 mismatch')
        if role == 'image':
            expected = (spec['axis_i_step_nm'], spec['axis_j_step_nm'])
            if steps is None or not np.allclose(steps, expected, rtol=1e-5, atol=1e-5):
                raise ValueError(f'{path}: calibration {steps} differs from manifest {expected}')
            out.append(data)
        else:
            mask = data > 0
            if int(mask.sum()) != spec['painted_pixels']:
                raise ValueError(f'{path}: painted pixel count mismatch')
            out.append(mask)
    return out[0], out[1], float(entry['image']['axis_i_step_nm'])


def sbf_plane(name: str, root: Path = DATA, fetch: bool = False) -> np.ndarray:
    """Return one full SBF-SEM plane (4068 x 4638 uint8, 7 nm) or the 0031 drawing as bool."""
    relative = f'{SBF_PREFIX}{name}.nxs'
    path = download(relative, root) if fetch else root / relative
    if file_sha256(path) != SBF_FILES[name]:
        raise ValueError(f'{path}: file SHA-256 mismatch')
    drawing = not name.isdigit()
    data, steps = _read(path, f'/entry1/measurement/event{2 if drawing else 1}/image1/image_2d/real', not drawing)
    if data.shape != SBF_SHAPE or data.dtype != np.uint8:
        raise ValueError(f'{path}: expected uint8 {SBF_SHAPE}')
    if drawing:
        mask = data > 0
        if int(mask.sum()) != SBF_DRAWING_PIXELS:
            raise ValueError(f'{path}: drawing pixel count mismatch')
        return mask
    if steps is None or not np.allclose(steps, SBF_PITCH_NM, rtol=1e-5):
        raise ValueError(f'{path}: calibration {steps} is not {SBF_PITCH_NM} nm')
    return data
