"""Independent native dark-ridge candidate for identity review.

fit() deliberately accepts only grayscale arrays. The supplied trajectories are
opened separately by independent(), after hashing the image-only result.
"""
import copy
from functools import lru_cache
import hashlib
import json

import numpy as np
from scipy.ndimage import gaussian_filter

STRIDE = 4
MARGIN = 28
RADII = (3,5,7)
MIN_CONTRAST = 9.  # both flanks must exceed the smoothed centre by this many DN
HALO = 16
VERSION = "native-dark-ridge/2"


def _shifts(frames):
    """Decimated intensity registration, raw xy + shift = first frame."""
    shifts = [np.zeros(2,dtype=int)]
    prior = None
    for frame in frames:
        small = frame[::2,::2].astype(np.float32)
        transform = np.fft.rfft2(small-gaussian_filter(small,6))
        if prior is not None:
            corr = np.fft.irfft2(prior*transform.conj(),s=small.shape)
            peak = np.array(np.unravel_index(corr.argmax(),corr.shape))
            size = np.array(corr.shape)
            shift = np.where(peak>size/2,peak-size,peak)[::-1]*2
            shifts.append(shifts[-1]+shift)
        prior = transform
    return np.array(shifts)


def _evidence(smooth, station):
    """Response at each transverse pixel from the weaker of two opposing flanks."""
    valid = (station>=0)&(station<smooth.shape[1])
    lines = smooth[:,station.clip(0,smooth.shape[1]-1)].T
    response = np.zeros_like(lines)
    for radius in RADII:
        flanks = np.minimum(lines[:,2*radius:],lines[:,:-2*radius])
        middle = lines[:,radius:-radius]
        response[:,radius:-radius] = np.maximum(response[:,radius:-radius],flanks-middle)
    response[~valid] = 0
    return response


def _path(response, prior):
    """Optimize a continuous search coordinate. Return support separately.

    A flat response contributes zero utility and never becomes a reported
    station. The latent path only bounds the subsequent search.
    """
    n,m = response.shape
    movement = np.arange(-5,6)
    candidate = np.arange(m)[:,None]+movement
    valid = (candidate>=0)&(candidate<m)
    penalty = np.where(valid,.065*abs(movement),np.inf)
    candidate = np.clip(candidate,0,m-1)
    # A hard upper clip makes every pixel in a very dark band equally attractive
    # and biases ties towards the lower array index. Keep contrast order instead.
    utility = .5+np.log1p(np.maximum(0,response-MIN_CONTRAST)/8)
    utility[response<MIN_CONTRAST] = 0
    if prior is not None:
        delta = abs(np.arange(m)-prior[:,None])
        utility -= .022*delta
        utility[delta>HALO] = -np.inf
    history = np.empty((n,m),np.int32)
    score = utility[0]
    for i in range(1,n):
        options = score[candidate]-penalty
        parent = options.argmax(axis=1)
        history[i] = candidate[np.arange(m),parent]
        score = options[np.arange(m),parent]+utility[i]
    trace = np.empty(n,int)
    trace[-1] = score.argmax()
    if not np.isfinite(score[trace[-1]]):
        raise ValueError("Track leaves the permitted search corridor")
    for i in range(n-1,0,-1):
        trace[i-1] = history[i,trace[i]]
    return trace,float(score.max()/n)


def _track(evidence, shifts, order, prior=None):
    results = {}
    for i in order:
        station,response = evidence[i]
        guess = None if prior is None else prior-shifts[i,1]
        try:
            route,score = _path(response,guess)
        except ValueError:
            # The registered corridor no longer intersects this crop.
            break
        signal = response[np.arange(len(route)),route]
        supported = signal>=MIN_CONTRAST
        results[i] = (np.column_stack([station,route]),supported,signal,score)
        if not supported.any():
            break
        prior = route+shifts[i,1]
    return results


def fit(frames, pitch):
    """Choose one orientation on the first image, track to the last and back."""
    faces = list(frames)
    last = len(faces)-1
    if last<1 or not np.isfinite(pitch) or pitch<=0:
        raise ValueError("Need serial faces and positive lateral pitch")
    images = [np.asarray(frames[name]) for name in faces]
    if any(im.ndim!=2 or im.shape!=images[0].shape or min(im.shape)<=2*MARGIN
           or im.dtype!=np.uint8 for im in images):
        raise ValueError("Expected matched 8-bit grayscale crops")
    shifts = _shifts(images)
    smooth = [gaussian_filter(im.astype(np.float32),1.6) for im in images]
    scores = []
    for frame in (smooth[0],smooth[0].T):
        u = np.arange(MARGIN,frame.shape[1]-MARGIN,STRIDE)
        scores.append(_path(_evidence(frame,u),None)[1])
    vertical = scores[1]>scores[0]
    if vertical:
        smooth = [frame.T for frame in smooth]
    offsets = shifts[:,::-1] if vertical else shifts
    u = np.arange(MARGIN,smooth[0].shape[1]-MARGIN,STRIDE)
    evidence = []
    for frame,shift in zip(smooth,offsets):
        station = u-shift[0]
        evidence.append((station,_evidence(frame,station)))
    forward = _track(evidence,offsets,range(len(faces)))
    backward = {}
    if last in forward and forward[last][1].any():
        # Return pass begins at the actual arrival track. Never substitute a new seed.
        backward[last] = forward[last]
        prior = forward[last][0][:,1]+offsets[last,1]
        backward.update(_track(evidence,offsets,range(last-1,-1,-1),prior))
    continuous = np.zeros(len(u),bool)
    if len(backward)==len(faces):
        continuous = np.logical_and.reduce([track[i][1] for track in (forward,backward)
                                             for i in range(len(faces))])
    paths,diagnostics = {},{}
    for i,name in enumerate(faces):
        paths[name] = [None]*len(u)
        info = dict(supported=0,coverage=0.,contrast=None,cycle_nm=None,cycle_pairs=0,
                    reason="Previous track lost support or search corridor outside crop")
        diagnostics[name] = info
        if i not in forward:
            continue
        points,valid,signal,score = forward[i]
        if vertical:
            points = points[:,::-1]
        paths[name] = [xy.tolist() if ok else None for xy,ok in zip(points,valid)]
        info.update(supported=int(valid.sum()),coverage=round(float(valid.mean()),4),
                    contrast=round(float(np.median(signal[valid])),3) if valid.any() else None,
                    score=round(score,4),reason="Review identity and unsupported intervals"
                    if valid.any() else "No qualifying paired flanks")
        if i<last and i in backward:
            return_points,return_ok,_,_ = backward[i]
            shared = valid & return_ok
            if vertical:
                return_points = return_points[:,::-1]
            if shared.any():
                error = np.linalg.norm(points[shared]-return_points[shared],axis=1)*pitch
                info.update(cycle_nm=round(float(np.median(error)),3),cycle_pairs=int(shared.sum()),
                            cycle_p90_nm=round(float(np.percentile(error,90)),3))
    return dict(paths=paths,diagnostics=diagnostics,cycle_nm=diagnostics[faces[0]]["cycle_nm"],
                continuous_stations=np.flatnonzero(continuous).tolist(),
                continuous_cycle_nm=(float(np.median(
                    abs(forward[0][0][continuous,1]-backward[0][0][continuous,1])*pitch))
                    if continuous.any() else None),
                faces=faces,seed_face=faces[0],review_face=faces[last],
                version=VERSION,source=f"Automatic native dark ridge seeded on S{faces[0]}",identity="unverified",
                axis="y" if vertical else "x",stride_px=STRIDE,stations=len(u),pitch_nm=pitch,
                raw_to_seed_px=shifts.tolist(),seed_scores=dict(x=round(scores[0],4),y=round(scores[1],4)),
                search_radius_px=HALO,minimum_contrast=MIN_CONTRAST)


def _distance(points, trace, pitch):
    """Minimum distance to any segment. No station-index correspondence is assumed."""
    if not points:
        return dict(median_distance_nm=None,within_28_nm=0,within_fraction=None)
    trace = np.asarray(trace,float)
    vector = np.diff(trace,axis=0)
    relative = np.asarray(points)[:,None,:]-trace[:-1]
    t = np.clip((relative*vector).sum(axis=2)/np.maximum(1e-10,(vector**2).sum(axis=1)),0,1)
    distance = pitch*np.linalg.norm(relative-t[:,:,None]*vector,axis=2).min(axis=1)
    return dict(median_distance_nm=round(float(np.median(distance)),3),
                within_28_nm=int((distance<=28).sum()),within_fraction=round(float((distance<=28).mean()),4))


def _freeze(fit_result):
    return json.dumps(fit_result,allow_nan=False,sort_keys=True,separators=(",",":")).encode()


def _review(frozen, references):
    """Attach a post-fit comparison to the drawing-seeded reference, preserving all paths."""
    result = json.loads(frozen)
    digest = hashlib.sha256(frozen).hexdigest()
    for name,trace in zip(result["faces"],references,strict=True):
        present = [point for point in result["paths"][name] if point is not None]
        result["diagnostics"][name].update(_distance(present,trace,result["pitch_nm"]))
    start,end = result["seed_face"],result["review_face"]
    reference = result["diagnostics"][end].copy()
    result.update(fit_sha256=digest,reference=reference,
                  summary=(f'Automatic S{start} ridge ? {reference["within_28_nm"]}/{reference["supported"]} supported '
                           f'S{end} samples within 28 nm of the drawing-seeded centreline.'
                           if reference["supported"] else f"Independent track has no S{end} support."),
                  limitation="Open intervals indicate insufficient contrast. Proximity cannot establish identity.")
    return result


@lru_cache(maxsize=1)
def _report():
    from . import collection
    faces = collection.FACES
    pitch = collection.FIELDS[faces[0]]["pitch"]
    if any(collection.FIELDS[face]["pitch"]!=pitch for face in faces):
        raise ValueError("Tracking requires a common lateral calibration")
    frozen = _freeze(fit({name:np.asarray(collection.image(name)) for name in faces},pitch))
    result = _review(frozen,collection.TRACES)
    result["source_sha256"] = {face:collection.SOURCE[face] for face in faces}
    result["reference_sha256"] = collection.SOURCE["study"]
    return result


def independent():
    return copy.deepcopy(_report())
