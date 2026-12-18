"""SBF-SEM evidence: plane registration and membrane run lengths, from full native planes.

Registration estimates translation only. Each plane is binned 8x and
illumination-flattened *for estimation only*; the shift is applied to native
coordinates. Run lengths come from the 0031 Basalamina drawing at 7 nm.
"""
from functools import lru_cache

import numpy as np
from scipy import ndimage

from . import sources
from .metrics import thin

PIXEL_NM = 7.0
BIN = 8


def _prepared(name):
    img = sources.sbf_plane(name).astype(np.float32)
    h, w = img.shape[0] // BIN * BIN, img.shape[1] // BIN * BIN
    small = img[:h, :w].reshape(h // BIN, BIN, w // BIN, BIN).mean(axis=(1, 3))
    flat = small - ndimage.gaussian_filter(small, 16)
    flat /= flat.std() + 1e-6
    window = np.outer(np.hanning(flat.shape[0]), np.hanning(flat.shape[1]))
    return flat * window


def _phase(a, b):
    """Shift (dy, dx) that maps a onto b, in binned pixels, with parabolic subpixel and a peak z-score."""
    cross = np.fft.fft2(a) * np.conj(np.fft.fft2(b))
    corr = np.real(np.fft.ifft2(cross / (np.abs(cross) + 1e-9)))
    py, px = np.unravel_index(np.argmax(corr), corr.shape)
    z = float((corr[py, px] - corr.mean()) / corr.std())

    def sub(c_m, c_0, c_p):
        d = c_m - 2 * c_0 + c_p
        return 0.5 * (c_m - c_p) / d if d else 0.0
    n, m = corr.shape
    dy = py + sub(corr[(py - 1) % n, px], corr[py, px], corr[(py + 1) % n, px])
    dx = px + sub(corr[py, (px - 1) % m], corr[py, px], corr[py, (px + 1) % m])
    dy = dy - n if dy > n / 2 else dy
    dx = dx - m if dx > m / 2 else dx
    return -dy, -dx, z


@lru_cache(maxsize=1)
def registration():
    """Consecutive-plane shifts in native pixels and their peak z-scores."""
    planes = sources.SBF_PLANES
    prepared = {p: _prepared(p) for p in planes}
    pairs = []
    for a, b in zip(planes, planes[1:]):
        dy, dx, z = _phase(prepared[a], prepared[b])
        pairs.append(dict(source=a, target=b, dy_px=round(dy * BIN, 1), dx_px=round(dx * BIN, 1), z=round(z, 1)))
    return pairs


@lru_cache(maxsize=1)
def run_lengths():
    """Along-course lengths (nm) of the drawn membrane runs in plane 0031, ascending."""
    skeleton = thin(sources.sbf_plane('0031_Basalamina'))
    labels, n = ndimage.label(skeleton, np.ones((3, 3)))
    return np.sort(np.bincount(labels.ravel())[1:]) * PIXEL_NM


def fragment_floor(length_budget=0.02):
    """Longest drawn run length L such that runs strictly shorter than L hold at most `length_budget` of the course.

    A rule that drops fragments shorter than L then loses at most that fraction
    of true membrane length, by the SBF-SEM evidence.
    """
    lengths = run_lengths()
    before = np.r_[0.0, np.cumsum(lengths)[:-1]] / lengths.sum()
    k = int(np.flatnonzero(before <= length_budget)[-1])
    return dict(floor_nm=float(lengths[k]), budget=length_budget, runs=int(lengths.size),
                course_nm=float(lengths.sum()), runs_below=k, lost_fraction=float(before[k]),
                run_lengths_nm=lengths.tolist())
