"""Amplitude-contrast TEM of a stained volume, following Wan et al. §2.

Lengths are nm. The (z,y,x) array contains linear attenuation K*u in 1/nm.
Camera rays are indexed at exit. Tilt is about y, from +z toward +x.
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates


@dataclass(frozen=True)
class Camera:
    pixels: int = 81
    pitch: float = 2.
    subpixels: int = 2
    blur: float = 2.     # Gaussian sigma, nm
    step: float = 2.     # maximum axial integration step, nm
    twist: float = 5e-5  # rad/nm
    convergence: float = 4e-5  # 1/nm
    dose: float = 2000.  # incident electrons per output pixel


def trajectory(x, y, t, length, twist, convergence):
    """Invert Eq. 4 at the exit, evaluate the path and its speed at depth t."""
    radius_scale = 1-convergence*t
    exit_scale = 1-convergence*length
    if exit_scale <= 0:
        raise ValueError("Convergence crosses the optical axis")
    angle = twist*(length-t)
    c, s = math.cos(angle), math.sin(angle)
    scale = radius_scale/exit_scale
    speed = np.sqrt(1+(x*x+y*y)*(convergence**2+(twist*radius_scale)**2)/exit_scale**2)
    return scale*(c*x-s*y), scale*(s*x+c*y), speed


def project(volume, spacing, angle, camera, *, helical=False, thin=False):
    """Midpoint quadrature over the tilted bounding box, with vacuum outside.

    Thin returns the central section in 1/nm. Otherwise return optical depth.
    """
    a = np.asarray(volume, float)
    pitch = np.asarray(spacing, float)
    if (a.ndim != 3 or not a.size or pitch.shape != (3,) or not np.isfinite(pitch).all()
            or np.min(pitch) <= 0 or not np.isfinite(a).all() or a.min() < 0):
        raise ValueError("Expected nonnegative finite attenuation and positive z,y,x spacing")
    if (min(camera.pitch, camera.step, camera.dose, camera.pixels, camera.subpixels) <= 0
            or min(camera.blur, camera.convergence) < 0):
        raise ValueError("Invalid camera")
    half = pitch*np.array(a.shape)/2
    centre = (np.array(a.shape)-1)/2
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    length = 2*(abs(c)*half[0]+abs(s)*half[2])
    if helical and camera.convergence*length > .1:
        raise ValueError("Choose a smaller convergence for this path length")
    n = 1 if thin else math.ceil(length/camera.step)
    dt = length/n
    side = camera.pixels*camera.subpixels
    u = (np.arange(side)-(side-1)/2)*(camera.pitch/camera.subpixels)
    x, y = np.meshgrid(u, u)
    depth = np.zeros_like(x)
    for i in range(n):
        t = (i+.5)*dt
        X, Y, speed = (trajectory(x, y, t, length, camera.twist, camera.convergence)
                       if helical else (x, y, 1.))
        Z = length/2-t
        z, yobj, xobj = s*X+c*Z, Y, c*X-s*Z
        valid = (abs(z) <= half[0]) & (abs(yobj) <= half[1]) & (abs(xobj) <= half[2])
        coords = [v/d+w for v, d, w in zip((z, yobj, xobj), pitch, centre)]
        value = map_coordinates(a, coords, order=1, mode="nearest")
        depth += np.where(valid, value, 0.)*(1. if thin else dt*speed)
    return depth


def detector(depth, camera):
    """Apply the PSF and finite pixel footprint to transmitted intensity."""
    flux = gaussian_filter(np.exp(-depth), camera.blur*camera.subpixels/camera.pitch)
    return flux.reshape((camera.pixels, camera.subpixels)*2).mean((1, 3))


def expose(volume, spacing, angle, camera, *, seed=None):
    depth = project(volume, spacing, angle, camera, helical=True)
    mean = detector(depth, camera)
    if seed is None:
        return mean
    return np.random.default_rng(seed).poisson(mean*camera.dose)/camera.dose
