"""Frozen DINOv2 ViT-S/14 tokens on a native-resolution tiling.

Recipe (unchanged from the earlier benchmark so saved heads still apply):
448-pixel tiles, 224-pixel cores, 112-pixel reflected halo, replicated
uint8 grayscale / 255 with ImageNet normalization. Only the 18 x 18 tokens
that influence a core are kept, and they are sampled bilinearly on the
original 32-to-448 grid.

One pass over the half-stride (112) grid yields both the final block
(x_norm_patchtokens) and block 6 (normalized by the final LayerNorm). The
stride-224 grid is the even-indexed subset of the stride-112 grid.
"""
import hashlib
import json
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from .paths import ENCODER_CONFIG, ROOT, TOKENS, WEIGHTS

VENDOR = ROOT / 'third_party' / 'dinov2'
CORE, HALO, TILE, CHANNELS, SIDE = 224, 112, 448, 384, 18
CROP = (7, 25)
STRIDE = CORE // 2
BLOCKS = {'final': 12, 'middle': 6}
RECIPE = dict(model='dinov2_vits14', tile=TILE, halo=HALO, core=CORE, token_crop=list(CROP),
              normalization='ImageNet RGB; replicated uint8 grayscale / 255', padding='numpy reflect',
              interpolation='bilinear align_corners=False', blocks=BLOCKS, dtype='float32')


def origins(shape, stride=STRIDE):
    if stride not in (CORE, STRIDE):
        raise ValueError('Registered strides are 224 and 112')
    return [(y, x) for y in range(0, shape[0], stride) for x in range(0, shape[1], stride)]


def subset(shape):
    """Indices of stride-224 tiles within the stride-112 tile list."""
    fine = {p: i for i, p in enumerate(origins(shape, STRIDE))}
    return np.array([fine[p] for p in origins(shape, CORE)])


@lru_cache(maxsize=1)
def config():
    return json.loads(ENCODER_CONFIG.read_text())


def identity():
    import torch
    source = json.loads((VENDOR / 'SOURCE.json').read_text())
    return dict(checkpoint_sha256=config()['sha256'], source_revision=source['revision'],
                torch=torch.__version__, recipe=RECIPE)


def ensure_weights(weights: Path = WEIGHTS):
    """Download the pinned official checkpoint if absent and verify its SHA-256."""
    import subprocess
    from .sources import file_sha256
    if not weights.exists():
        weights.parent.mkdir(parents=True, exist_ok=True)
        part = weights.with_suffix('.part')
        subprocess.run(['curl.exe' if os.name == 'nt' else 'curl', '-fsSL', '--retry', '3', '--proto', '=https',
                        '-o', str(part), config()['url']], check=True)
        part.replace(weights)
    if file_sha256(weights) != config()['sha256']:
        raise ValueError(f'{weights}: SHA-256 mismatch')
    return weights


@lru_cache(maxsize=1)
def load(weights: Path = WEIGHTS):
    import torch
    from .sources import file_sha256
    if file_sha256(weights) != config()['sha256']:
        raise ValueError('Encoder checkpoint SHA-256 mismatch')
    source = json.loads((VENDOR / 'SOURCE.json').read_text())
    for name, digest in source['files'].items():
        if file_sha256(VENDOR / name) != digest:
            raise ValueError(f'Vendored DINOv2 source changed: {name}')
    os.environ['XFORMERS_DISABLED'] = '1'
    sys.path.insert(0, str(VENDOR))
    from dinov2.models.vision_transformer import vit_small
    torch.set_num_threads(config().get('threads', 4))
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    model = vit_small(img_size=518, patch_size=14, init_values=1.0, block_chunks=0)
    model.load_state_dict(torch.load(weights, map_location='cpu', weights_only=True), strict=True)
    if len(model.blocks) != BLOCKS['final']:
        raise ValueError('Expected the twelve-block ViT-S/14')
    return model.eval().requires_grad_(False)


def _key(image):
    if image.dtype != np.uint8 or image.ndim != 2:
        raise ValueError('Encoder input must be native uint8 grayscale')
    spec = dict(image_sha256=hashlib.sha256(np.ascontiguousarray(image).tobytes()).hexdigest(),
                shape=list(image.shape), stride=STRIDE, encoder=identity())
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(), spec


def extract(image, cache: Path = TOKENS, progress=None):
    """Compute (or reuse) both blocks on the stride-112 grid. Returns the cache key."""
    import torch
    from .sources import file_sha256
    key, spec = _key(image)
    folder = cache / key
    if (folder / 'receipt.json').exists():
        return key
    folder.mkdir(parents=True, exist_ok=True)
    positions = origins(image.shape, STRIDE)
    pad = CORE + HALO
    padded = np.pad(image, pad, mode='reflect')
    shape = (len(positions), CHANNELS, SIDE, SIDE)
    arrays = {b: np.lib.format.open_memmap(folder / f'{b}.partial.npy', mode='w+', dtype=np.float32, shape=shape)
              for b in BLOCKS}
    model = load()
    captured = {}
    hook = model.blocks[BLOCKS['middle'] - 1].register_forward_hook(lambda m, i, o: captured.__setitem__('x', o))
    mean = torch.tensor([.485, .456, .406]).reshape(1, 3, 1, 1)
    std = torch.tensor([.229, .224, .225]).reshape(1, 3, 1, 1)
    lo, hi = CROP
    started, cpu = time.monotonic(), time.process_time()
    try:
        with torch.inference_mode():
            for i, (y, x) in enumerate(positions):
                tile = padded[y + pad - HALO:y + pad - HALO + TILE, x + pad - HALO:x + pad - HALO + TILE]
                pixels = torch.from_numpy(tile.copy()).float()[None, None] / 255
                out = model.forward_features((pixels.expand(-1, 3, -1, -1) - mean) / std)
                tokens = dict(final=out['x_norm_patchtokens'],
                              middle=model.norm(captured['x'])[:, 1 + model.num_register_tokens:])
                for b, t in tokens.items():
                    if t.shape != (1, 1024, CHANNELS) or not torch.isfinite(t).all():
                        raise ValueError('Invalid encoder tokens')
                    arrays[b][i] = t.reshape(32, 32, CHANNELS).permute(2, 0, 1)[:, lo:hi, lo:hi].numpy()
                if progress:
                    progress(i + 1, len(positions))
    finally:
        hook.remove()
    for b in BLOCKS:
        arrays[b].flush()
    arrays.clear()            # drop every memmap reference before renaming (required on Windows)
    receipt = dict(inputs=spec, tiles=len(positions), seconds=time.monotonic() - started,
                   cpu_seconds=time.process_time() - cpu)
    _finalize(folder, receipt)
    return key


def _finalize(folder, receipt):
    from .sources import file_sha256
    receipt['sha256'] = {}
    for b in BLOCKS:
        if (folder / f'{b}.partial.npy').exists() or not (folder / f'{b}.npy').exists():
            (folder / f'{b}.partial.npy').replace(folder / f'{b}.npy')
        receipt['sha256'][b] = file_sha256(folder / f'{b}.npy')
    (folder / 'receipt.json').write_text(json.dumps(receipt, indent=1))


def tokens(image, block, stride=STRIDE, cache: Path = TOKENS, verify=False):
    """Memory-mapped (tiles, 384, 18, 18) tokens for one block on the requested grid."""
    key, spec = _key(image)
    folder = cache / key
    receipt = json.loads((folder / 'receipt.json').read_text())
    if receipt['inputs'] != spec:
        raise ValueError('Token cache was built for different inputs')
    if verify:
        from .sources import file_sha256
        if file_sha256(folder / f'{block}.npy') != receipt['sha256'][block]:
            raise ValueError('Token cache integrity failure')
    array = np.load(folder / f'{block}.npy', mmap_mode='r', allow_pickle=False)
    if array.shape != (len(origins(image.shape, STRIDE)), CHANNELS, SIDE, SIDE):
        raise ValueError('Token cache shape mismatch')
    return array if stride == STRIDE else array[subset(image.shape)]


def _axis(size):
    scale = np.float32(32 / TILE)
    u = (np.arange(size, dtype=np.float32) + HALO + .5) * scale - .5 - CROP[0]
    lower = np.floor(u).astype(int)
    return lower, (u - lower)


def expand(grid, h, w):
    """Separable bilinear interpolation of an (18, 18, C) token-space grid to (h, w, C) core pixels."""
    ix, dx = _axis(w)
    iy, dy = _axis(h)
    horizontal = grid[:, ix, :] * (1 - dx)[None, :, None] + grid[:, ix + 1, :] * dx[None, :, None]
    return (horizontal[iy] * (1 - dy)[:, None, None] + horizontal[iy + 1] * dy[:, None, None]).astype(np.float32)


def interpolate_points(tile_tokens, y, x):
    """Sample (C, 18, 18) tokens at core pixel centres (y, x). Returns N x C."""
    scale = np.float32(32 / TILE)
    fy = (np.asarray(y, dtype=np.float32) + HALO + .5) * scale - .5 - CROP[0]
    fx = (np.asarray(x, dtype=np.float32) + HALO + .5) * scale - .5 - CROP[0]
    iy, ix = np.floor(fy).astype(int), np.floor(fx).astype(int)
    wy, wx = fy - iy, fx - ix
    t = tile_tokens
    return ((t[:, iy, ix] * (1 - wx) + t[:, iy, ix + 1] * wx) * (1 - wy)
            + (t[:, iy + 1, ix] * (1 - wx) + t[:, iy + 1, ix + 1] * wx) * wy).T.astype(np.float32)


def sample(tokens224, shape, indices):
    """Token features at flat pixel indices from the stride-224 (non-overlapping) grid."""
    ys, xs = np.unravel_index(indices, shape)
    out = np.empty((len(indices), CHANNELS), dtype=np.float32)
    for i, (y, x) in enumerate(origins(shape, CORE)):
        sel = (ys >= y) & (ys < y + CORE) & (xs >= x) & (xs < x + CORE)
        if sel.any():
            out[sel] = interpolate_points(tokens224[i], ys[sel] - y, xs[sel] - x)
    return out
