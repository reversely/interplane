"""Local raster and virtual cut operators. Lengths in nm. Positive z follows acquisition order."""
import base64
import hashlib
import io
import math
import zlib

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates

from .virtual_section import reconstruct

PIXEL = 5.
Y = np.arange(-200,201,PIXEL)
X = np.arange(-400,401,PIXEL)
WINDOW = 180.
GRID = 3.5
HALF = np.array([160,80])  # local x,y half extents in grid samples
DETECTOR = dict(blur_nm=4.,dose=2000,seed=31,polarity="dark",depth_nm=12.,
                background_per_nm=.001,stain_per_nm=.012,ribbon_per_nm=.008)


def _capsules(line, ribbon):
    """Union of constant-width tubes around every segment, preserving tight folds."""
    w,h = HALF*2+1
    mask = np.zeros((h,w),bool)
    r = ribbon/(2*GRID)
    for a,b in zip(line,line[1:]):
        x0,y0 = np.maximum(0,np.floor(np.minimum(a,b)-r)).astype(int)
        x1,y1 = np.minimum((w,h),np.ceil(np.maximum(a,b)+r+1)).astype(int)
        if x1<=x0 or y1<=y0:
            continue
        y,x = np.ogrid[y0:y1,x0:x1]
        dx,dy = b-a
        f = np.clip(((x-a[0])*dx+(y-a[1])*dy)/max(1e-12,dx*dx+dy*dy),0,1)
        mask[y0:y1,x0:x1] |= (x-a[0]-f*dx)**2+(y-a[1]-f*dy)**2 <= r*r
    return mask


def volume(traces, origin, axes, translations, frames, station, pitch, ribbon):
    """Apply translations only in world space, inverse-map native support and intensities."""
    masks, valid, intensity = [], [], []
    w,h = HALF*2+1
    row,col = np.mgrid[:h,:w]
    world = origin+(np.stack([col,row],axis=-1)-HALF)@axes.T*(GRID/pitch)
    for trace,shift,image in zip(traces,translations,frames):
        raw = world-shift
        h0,w0 = image.shape
        ok = np.all((raw>=0)&(raw<=[w0-1,h0-1]),axis=-1)
        # Exclude continuation beyond either end when the section reaches it.
        reach = np.hypot(*HALF)*GRID/pitch+ribbon/(2*pitch)
        if np.linalg.norm(trace[0]-trace[station])<=reach:
            ok &= ((raw-trace[0])@(trace[1]-trace[0]))>=0
        if np.linalg.norm(trace[-1]-trace[station])<=reach:
            ok &= ((raw-trace[-1])@(trace[-2]-trace[-1]))>=0
        line = (trace+shift-origin)@axes*pitch/GRID+HALF
        masks.append(_capsules(line,ribbon))
        valid.append(ok)
        intensity.append(map_coordinates(image,np.moveaxis(raw[...,::-1],2,0),order=1))
    sdf = reconstruct(masks,(1,GRID,GRID),valid)
    return sdf,np.stack(intensity)


def matrix(origin_nm, axes, angle, depth):
    """u across, v along, w through the section, all in physical nm."""
    s,c = np.sin(np.radians(angle)), np.cos(np.radians(angle))
    basis = np.eye(4)
    basis[:2,:2] = axes
    basis[:3,3] = [*origin_nm,depth]
    rotation = np.eye(4)
    rotation[:3,:3] = [[c,0,-s],[0,1,0],[s,0,c]]
    return basis@rotation


def inferred_stain(intensity, spacing, settings, omit):
    """Effective dark/bright contrast with a one-sided exponential depth assumption."""
    stain = intensity.astype(float)/255
    if settings["polarity"]=="dark":
        stain = 1-stain
    if settings["depth_nm"]>0:
        alpha = math.exp(-spacing/settings["depth_nm"])
        # Keep an omitted plane out of depth filtering as well as interpolation.
        for i in range(len(stain)-1):
            if i!=omit and i+1!=omit:
                stain[i] = (1-alpha)*stain[i]+alpha*stain[i+1]
    return stain


def expose(depth, valid, settings):
    """Transmitted flux with normalized PSF support and deterministic Poisson counting."""
    sigma = settings["blur_nm"]/PIXEL
    mass = gaussian_filter(valid.astype(float),sigma)
    flux = gaussian_filter(np.where(valid,np.exp(-depth),0),sigma)/np.maximum(mass,1e-12)
    if settings["dose"]:
        rng = np.random.default_rng(settings["seed"])
        flux = rng.poisson(flux*settings["dose"])/settings["dose"]
    return np.where(valid,flux,np.nan)


def integrate(sdf, intensity, spacing, angle, depth, slab, omit, attenuation, anchor, step=2.,
              settings=DETECTOR):
    """Midpoint integral of a trilinearly interpolated SDF, with strict ray support."""
    s,c = np.sin(np.radians(angle)),np.cos(np.radians(angle))
    n = max(1,math.ceil(slab/step))
    w = ((np.arange(n)+.5)/n-.5)*slab
    z = anchor+(X[None,:]*s+w[:,None]*c+depth)/spacing
    x = HALF[0]+(X[None,:]*c-w[:,None]*s)/GRID
    y = HALF[1]+Y[:,None,None]/GRID
    q = np.broadcast_arrays(z,y,x)
    valid = np.isfinite(sdf)
    if omit is not None:
        valid[omit] = False
    support = map_coordinates(valid,q,order=1,output=float)>=1-1e-10
    complete = support.all(axis=1)
    dist = map_coordinates(np.nan_to_num(sdf),q,order=1)
    inside = dist<=0
    occupancy = np.where(complete,inside.mean(axis=1),np.nan)
    flux = None
    if attenuation:
        stain = inferred_stain(intensity,spacing,settings,omit)
        density = map_coordinates(stain,q,order=1)
        coefficient = (settings["background_per_nm"]+settings["stain_per_nm"]*density+
                       settings["ribbon_per_nm"]*inside)
        flux = expose(slab*coefficient.mean(axis=1),complete,settings)
    # z depends only on output column and midpoint. This is the exact interpolation
    # schedule for each supported row. Missing columns have no measured result.
    weights = np.maximum(0,1-abs(z[:,:,None]-np.arange(len(sdf))))
    contribution = weights.mean(axis=0)*complete.any(axis=0)[:,None]
    return occupancy,flux,contribution,n


def measure(samples, pitch):
    widths, flags = [], []
    for row in samples:
        mask = row>=.5
        count = int((np.diff(np.r_[0,mask,0].astype(int))==1).sum())
        if not np.isfinite(row).all():
            flag = "unsupported"
        elif mask[0] or mask[-1]:
            flag = "boundary"
        elif count==0:
            flag = "empty"
        elif count>1:
            flag = "multiple"
        else:
            flag = "measured"
        widths.append(float(mask.sum()*pitch) if flag=="measured" else None)
        flags.append(flag)
    return widths,flags


def median(values):
    valid = [v for v in values if v is not None]
    return round(float(np.median(valid)),4) if valid else None


def png(values, attenuation):
    visual = np.clip(np.nan_to_num(values),0,1)
    if attenuation:
        rgb = np.repeat((visual[...,None]*255),3,axis=2)
    else:
        rgb = [16,27,38]+visual[...,None]*[226,183,85]
    y,x = np.indices(values.shape)
    hatch = np.where(((x+y)%8<2)[...,None],[145,130,146],[55,53,72])
    image = Image.fromarray(np.where(np.isfinite(values)[...,None],rgb,hatch).astype("uint8"))
    out = io.BytesIO()
    image.save(out,format="PNG")
    return base64.b64encode(out.getvalue()).decode()


def product(sdf, intensity, pose, omit, anchor):
    attenuation = pose["renderer"]=="attenuation"
    occupancy,flux,weights,n = integrate(sdf,intensity,pose["spacing"],pose["angle"],
                                        pose["depth"],pose["slab"],omit,attenuation,anchor)
    widths,flags = measure(occupancy[:,abs(X)<=WINDOW],PIXEL)
    _,full_flags = measure(occupancy,PIXEL)
    image = flux if attenuation else occupancy
    supported = np.isfinite(occupancy)
    raw = np.nan_to_num(np.stack((occupancy,image)),nan=-1.).astype("<f4")
    return dict(image=png(image,attenuation),widths=widths,width_nm=median(widths),flags=flags,
                coverage=flags.count("measured")/len(flags),support=float(supported.mean()),
                pixel_nm=PIXEL,stations_nm=Y.tolist(),ribbon_nm=pose["ribbon"],grid_nm=GRID,
                full_flags=full_flags,window_nm=[-WINDOW,WINDOW],
                samples=n,step_nm=pose["slab"]/n,measurement="Median single-band projected width at 50% occupancy",
                model="Approximate attenuation" if attenuation else "Geometric occupancy",
                detector=dict(DETECTOR) if attenuation else None,
                supported_columns=[[int(i) for i in np.flatnonzero(np.diff(np.r_[0,row,0]))]
                                   for row in supported],
                face_weights=weights.round(7).tolist(),
                occupancy_zlib=base64.b64encode(zlib.compress(raw[0].tobytes())).decode(),
                digest=hashlib.sha256(raw.tobytes()).hexdigest())
