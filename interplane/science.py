"""Released crop provider. Public coordinates are raw crop x,y pixels, stations zero-based."""
import copy
import hashlib
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates

from . import collection, projection

TRACES = np.array(collection.TRACES, float)
TRACES.flags.writeable = False
FACES = tuple(collection.FACES)
PITCH = collection.FIELDS[FACES[0]]["pitch"]
if not all(collection.FIELDS[face]["pitch"]==PITCH for face in FACES):
    raise ValueError("Serial reconstruction requires a common lateral calibration")


@lru_cache
def _image(name):
    frame = np.array(collection.image(name), np.float32)
    frame.flags.writeable = False
    return frame


def _translation(a, b):
    correlation = np.fft.ifft2(np.fft.fft2(a)*np.fft.fft2(b).conj()).real
    peak = np.array(np.unravel_index(correlation.argmax(), correlation.shape))
    size = np.array(correlation.shape)
    return np.where(peak > size/2, peak-size, peak)[::-1]


def _cycle(shift, anchor, station):
    """Visit both stack ends and return to this face by native patch matching."""
    start = FACES.index(anchor)
    point = TRACES[start,station].copy()
    steps = []
    route = [*range(start,0,-1),*range(len(FACES)),*range(len(FACES)-2,start-1,-1)]
    for i,j in zip(route,route[1:]):
        # 55 px template within a 79 px crop around the globally translated point.
        x,y = np.rint(point).astype(int)
        xx,yy = [x,y]+shift[i]-shift[j]
        template = gaussian_filter(_image(FACES[i])[y-27:y+28,x-27:x+28],2)
        search = gaussian_filter(_image(FACES[j])[yy-39:yy+40,xx-39:xx+40],2)
        if template.shape!=(55,55) or search.shape!=(79,79):
            return dict(anchor=anchor,station=station,steps=steps,reason="Patch leaves crop",error_nm=None)
        windows = np.lib.stride_tricks.sliding_window_view(search,template.shape)
        patches = windows-windows.mean(axis=(2,3),keepdims=True)
        template -= template.mean()
        denom = np.linalg.norm(patches,axis=(2,3))*np.linalg.norm(template)
        corr = (patches*template).sum(axis=(2,3))/np.maximum(denom,1e-10)
        b,a = np.unravel_index(corr.argmax(),corr.shape)
        peak = float(corr[b,a])
        corr[max(0,b-3):b+4,max(0,a-3):a+4] = -1
        margin = peak-float(corr.max())
        point += shift[i]-shift[j]+[a-12,b-12]
        steps.append(dict(face=FACES[j],xy=point.round(3).tolist(),ncc=round(peak,4),
                          margin=round(margin,4),at_limit=a in (0,24) or b in (0,24),
                          from_track_nm=round(float(np.linalg.norm(point-TRACES[j,station])*PITCH),2)))
    return dict(anchor=anchor,station=station,steps=steps,error_nm=steps[-1]["from_track_nm"],
                reason="Round trip by native patch correlation. Check weak or competing peaks.")


def _background(a, b, keep_a, keep_b, delta):
    """NCC outside both propagated contours on valid overlap, without FFT wrap."""
    x, y = map(int, delta)
    h, w = a.shape
    if abs(x)>=w or abs(y)>=h:
        return None
    r = np.s_[max(0,y):min(h,h+y), max(0,x):min(w,w+x)]
    s = np.s_[max(0,-y):min(h,h-y), max(0,-x):min(w,w-x)]
    keep = keep_a[r] & keep_b[s]
    if keep.sum() < 100:
        return None
    left,right = a[r][keep],b[s][keep]
    if not np.ptp(left) or not np.ptp(right):
        return None
    return round(float(np.corrcoef(left,right)[0,1]),5)


def _cumulative(frames, stride=1):
    increments = [_translation(a,b)*stride for a,b in zip(frames,frames[1:])]
    return np.cumsum([[0,0], *increments],axis=0)


@lru_cache(maxsize=1)
def _global():
    high, reduced, outside = [], [], []
    for face, trace in zip(FACES, TRACES):
        frame = _image(face)
        high.append(frame-gaussian_filter(frame, 12))
        reduced.append(frame[::3,::3]-gaussian_filter(frame[::3,::3], 4))
        support = Image.new("1", frame.shape[::-1], 1)
        ImageDraw.Draw(support).line(list(map(tuple, trace)), fill=0, width=37)
        outside.append(np.asarray(support))
    return high,outside,{"raw":np.zeros((len(FACES),2),int),
                         "global":_cumulative(high),"decimated":_cumulative(reduced,3)}


@lru_cache(maxsize=32)
def _register(anchor, station):
    if anchor not in FACES or not 0 <= station < TRACES.shape[1]:
        raise ValueError("Unknown serial anchor or station")
    high,masks,global_shifts = _global()
    cx,cy = TRACES[FACES.index(anchor),station].round().astype(int)
    height,width = high[0].shape
    w,h = min(320,width),min(320,height)
    x = int(np.clip(cx-w//2,0,width-w))
    y = int(np.clip(cy-h//2,0,height-h))
    region = np.s_[y:y+h,x:x+w]
    window = np.outer(np.hanning(h),np.hanning(w))
    outside = [mask[region] for mask in masks]
    shifts = dict(global_shifts,local=_cumulative([image[region]*window for image in high]))

    result = dict(shifts={}, inverse={}, peaks={}, background_ncc={},station_nm={},
                  convention=f"Add x,y crop pixels to raw positions for S{FACES[0]} coordinates",
                  anchor=anchor,station=station,local_roi_xywh=[x,y,w,h],
                  faces=list(FACES), stations=TRACES.shape[1], pitch_nm=PITCH)
    for method, shift in shifts.items():
        points = TRACES+shift[:,None]
        error = PITCH*np.linalg.norm(points[1:-1]-(points[2:]+points[:-2])/2, axis=2)
        result["station_nm"][method]=error[:,station].round(2).tolist()
        result[method] = np.median(error,axis=1).round(2).tolist()
        result["shifts"][method] = shift.tolist()
        result["inverse"][method] = (-shift).tolist()
        result["peaks"][method] = [
            dict(face=face,station=int(row.argmax()),nm=round(float(row.max()),2))
            for face,row in zip(FACES[1:-1],error)]
        result["background_ncc"][method] = [
            _background(high[i][region], high[i+1][region], outside[i], outside[i+1], delta)
            for i,delta in enumerate(np.diff(shift,axis=0))]
    result["cycle"] = _cycle(shifts["global"],anchor,station)
    return result


def registration(anchor,station):
    """Report §5 errors on the original tracks. Never revise source positions here."""
    return copy.deepcopy(_register(anchor,station))


def _geometry(edits):
    points = TRACES.copy()
    for key, xy in edits.items():
        face, index = key.split("/")
        if not 0 <= int(index) < points.shape[1] or np.shape(xy)!=(2,):
            raise ValueError("Invalid station edit")
        x,y = xy
        width,height = collection.FIELDS[face]["crop"][2:]
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Station edit outside crop")
        points[FACES.index(face),int(index)] = xy
    return points


def _normals(line):
    tangent = np.gradient(gaussian_filter1d(line,1,axis=0),axis=0)
    return tangent[:,[1,0]]*[1,-1]/np.maximum(1e-12,np.linalg.norm(tangent,axis=1)[:,None])


def _solve(edge, offsets, neighbour, locked, limit):
    """Minimum cost path, including an explicit unsupported state at each station."""
    displacement = np.abs(offsets)/10
    prior = np.minimum(2,abs(offsets-neighbour[:,None])/10)
    cost = np.where(edge>0,-edge+.22*displacement+.17*prior,np.inf)
    cost[:,abs(offsets)>limit] = np.inf
    cost[locked] = np.where(offsets==0, 0, np.inf)
    # The missing state leaves the previous revision intact and requests review.
    cost = np.column_stack([cost,np.where(locked,np.inf,-.12)])
    n = len(offsets)
    transition = np.full((n+1,n+1),.36)
    delta = abs(offsets[:,None]-offsets)
    transition[:-1,:-1] = np.where(delta<=5,.105*delta,np.inf)
    transition[-1,-1] = 0
    value, path = cost[0], []
    for row in cost[1:]:
        previous = value[:,None]+transition
        path.append(previous.argmin(axis=0))
        value = previous.min(axis=0)+row
    solution = [value.argmin()]
    for parents in path[::-1]:
        solution.append(parents[solution[-1]])
    selected = np.array(solution[::-1])
    supported = selected!=n
    selected[~supported] = n//2
    chosen = offsets[selected]
    scores = dict(cost=round(float(value.min()),4),
                  gradient=round(float(np.mean(edge[np.arange(len(edge)),selected])),4),
                  displacement_nm=round(float(PITCH*np.mean(abs(chosen))),2),
                  neighbour_nm=round(float(PITCH*np.mean(abs(chosen-neighbour))),2),
                  continuity_nm=round(float(PITCH*np.mean(abs(np.diff(chosen)))),2),
                  unresolved=int((~supported).sum()))
    return chosen, supported, scores


def optimize(edits, face, station):
    """Generate two proposals on raw profiles. Existing edits and endpoints are fixed."""
    z = FACES.index(face)
    points = _geometry(edits)
    if not 0 <= station < points.shape[1]:
        raise ValueError("Invalid station")
    ids = np.arange(max(0,station-9),min(points.shape[1],station+10))
    line = points[z,ids]
    normal = _normals(points[z])[ids]
    sample = line[:,None]+np.arange(-18,19)[None,:,None]*normal[:,None]
    raw = map_coordinates(_image(face),sample.T[::-1],order=1,cval=np.nan).T
    gradient = gaussian_filter1d(raw,1,axis=1,order=1,radius=2)
    offsets = np.arange(-10,11)
    half = np.arange(3,7)[:,None]
    left,right = gradient[:,18+offsets-half],gradient[:,18+offsets+half]
    # Opposite signed responses on both sides. Evaluate either polarity.
    strength = np.maximum(0,np.maximum(np.minimum(left,-right),np.minimum(-left,right)))
    strength = np.nan_to_num(strength)
    edge = np.minimum(2,strength.max(axis=1)/8)
    aligned = points+_global()[2]["global"][:,None]
    adjacent = [k for k in (z-1,z+1) if 0 <= k < len(FACES)]
    neighbour = np.sum((aligned[adjacent][:,ids].mean(axis=0)-aligned[z,ids])*normal,axis=1)
    locked = np.array([f"{face}/{i}" in edits for i in ids])
    locked[[0,-1]] = True
    def propose(limit):
        delta, ok, scores = _solve(edge,offsets,neighbour,locked,limit)
        locations = line+delta[:,None]*normal
        changed = [[int(i),float(x),float(y)]
                   for i,(x,y),d in zip(ids,locations,delta) if d]
        boundaries = []
        for j,(loc,d,supported) in enumerate(zip(locations,delta,ok)):
            k = d+10
            if not supported or edge[j,k]==0:
                boundaries.append(None)
                continue
            radius = int(half[strength[j,:,k].argmax(),0])
            boundaries.append(dict(left=(loc-normal[j]*radius).tolist(),
                                   right=(loc+normal[j]*radius).tolist(),
                                   separation_nm=2*radius*PITCH,
                                   response=round(float(strength[j,:,k].max()),5)))
        return dict(points=changed, scores=scores, unsupported=ids[~ok].tolist(),
                    offsets_nm=(delta*PITCH).tolist(),edge_pairs=boundaries)
    answer = propose(10)
    answer.update(face=face, station=station, method="paired_gradient_dp_v1",
                  constrained=propose(3), locked=ids[locked].tolist(),
                  indices=ids.tolist(), max_displacement_nm=float(offsets.max()*PITCH),
                  reason="Paired native gradients with movement, continuity and adjacent-face costs. Review unresolved stations.",
                  profiles=[[round(float(x),2) if np.isfinite(x) else None for x in row] for row in raw],
                  profile_offsets_nm=(np.arange(-18,19)*PITCH).tolist())
    return answer


def _compare(selection, widths):
    """Exploratory drawing comparison. Anchor on a local principal axis within the ROI."""
    n = len(widths)
    output = dict(tem_widths=[None]*n,tem_width_nm=None,mismatch_nm=None,pairs=0,
                  residual_nm=[None]*n,comparison="No TEM selection")
    if not selection or selection["view"] not in collection.TEM:
        return output
    view = selection["view"]
    metadata = collection.FIELDS[view]
    pitch = metadata["pitch"]
    mask = _image(view+"-mask")>0
    x,y,w,h = (selection[k] for k in "xywh")
    xy = np.column_stack(np.nonzero(mask[y:y+h,x:x+w]))[:,::-1]+[x,y]
    output.update(comparison="Unpaired TEM drawing. Insufficient local support.",
                  drawing_sha256=collection.SOURCE[view+"-mask"],
                  tem_field=metadata["field"],tem_pitch_nm=pitch)
    if len(xy)<5:
        return output
    centre = np.array([x+(w-1)/2,y+(h-1)/2])
    # Keep the selection centred at a possible interruption along the tangent.
    local = xy[np.linalg.norm(xy-centre,axis=1)*pitch <= 350]
    if len(local)<5:
        return output
    values,vectors = np.linalg.eigh(np.cov(local.T))
    if values[1]<1 or values[1]<1.25*values[0]:
        return output
    tangent = vectors[:,1]
    primary = int(abs(tangent).argmax())
    if tangent[primary]<0:
        tangent = -tangent
    normal = tangent[[1,0]]*[1,-1]
    origin = centre+np.median((local-centre)@normal)*normal
    # One native row/column per station, even when acquired pitch exceeds display pitch.
    interval = pitch/tangent[primary]
    station = np.rint(projection.Y/interval).astype(int)
    u = np.arange(-int(projection.WINDOW/interval),int(projection.WINDOW/interval)+1)
    grid = origin+(station[:,None,None]*tangent+u[None,:,None]*normal)*interval/pitch
    drawing = map_coordinates(mask,grid.transpose(2,0,1)[::-1],order=0,output=float,cval=np.nan)
    measured,flags = projection.measure(drawing,interval)
    used = set()
    for i in np.argsort(abs(projection.Y-station*interval),kind="stable"):
        if station[i] in used:
            measured[i],flags[i] = None,"duplicate"
        used.add(station[i])
    delta = [round(a-b,4) if a is not None and b is not None else None
             for a,b in zip(widths,measured)]
    valid = [abs(v) for v in delta if v is not None]
    output.update(tem_widths=measured,tem_width_nm=projection.median(measured),
                  mismatch_nm=projection.median(valid),pairs=len(valid),residual_nm=delta,
                  tem_flags=flags,tem_origin_xy=origin.tolist(),tem_tangent=tangent.tolist(),
                  tem_interval_nm=float(interval),tem_stations_nm=(interval*station).tolist(),
                  comparison="Unpaired TEM drawing. Median absolute width difference on shared stations.")
    return output


def render(edits, pose, selection=None):
    """One fixed physical plane applied to the selected revision of the serial specimen."""
    if pose.get("anchor") not in FACES:
        raise ValueError("Choose a serial anchor")
    anchor = FACES.index(pose["anchor"])
    if any(type(pose.get(key)) not in (float,int) or not np.isfinite(pose[key])
           for key in ("ribbon","spacing","slab","angle","depth")):
        raise ValueError("Expected a finite calibrated pose and ribbon width")
    station = pose["station"]
    if (type(station) is not int or not 0 <= station < TRACES.shape[1]
            or min(pose["spacing"],pose["ribbon"])<=0):
        raise ValueError("Invalid sampling scenario")
    if not (0 <= pose["slab"] <= 500 and -90 <= pose["angle"] <= 90):
        raise ValueError("Invalid section pose")
    if pose["renderer"] not in ("occupancy","attenuation"):
        raise ValueError("A calibrated potential model is unavailable")
    omit = FACES.index(pose["omit"]) if pose["omit"]!="none" else None
    mode = pose["registration"]
    if mode=="local":
        shifts = np.array(_register(pose["anchor"],station)["shifts"][mode])
    elif mode in _global()[2]:
        shifts = _global()[2][mode]
    else:
        raise ValueError("Unknown registration method")
    translations = shifts-shifts[anchor]
    # Freeze the original frame even when that exact point is edited.
    origin = TRACES[anchor,station]
    normal = _normals(TRACES[anchor])[station]
    axes = np.column_stack([normal,normal[[1,0]]*[-1,1]])
    points = _geometry(edits)
    sdf, intensity = projection.volume(points, origin, axes, translations,
                                       [_image(name) for name in FACES],station,PITCH,pose["ribbon"])
    result = projection.product(sdf,intensity,pose,omit,anchor)
    result.update(_compare(selection,result["widths"]))
    transform = projection.matrix(origin*PITCH, axes, pose["angle"],pose["depth"])
    sources = {}
    for i in np.flatnonzero(np.asarray(result["face_weights"]).sum(axis=0)>0):
        face = FACES[i]
        sources[face] = dict(raw_anchor_xy=(origin-translations[i]).tolist(),
                             source="drawing seed" if face==FACES[-1] else f"propagated from S{FACES[-1]}",
                             raw_trace_xy=points[i,station].tolist(),
                             edits=sorted(int(k.split("/")[1]) for k in edits if k.startswith(face+"/")),
                             raw_to_world_px=translations[i].tolist(),sha256=collection.SOURCE[face])
    result.update(pose=dict(pose),matrix=transform.tolist(),faces=list(sources),face_sources=sources,
                  serial_step_status="assumed",source_identity="unverified",
                  anchor_index=anchor,face_order=list(FACES),pitch_nm=PITCH,
                  geometry_digest=hashlib.sha256(points.astype("<f8").tobytes()+
                      np.array([pose["ribbon"],PITCH],dtype="<f8").tobytes()).hexdigest(),
                  study_sha256=collection.SOURCE["study"],version="serial-ribbon/2")
    return result
