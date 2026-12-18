"""Deterministic synthetic controls for the released registration and section operators."""
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Protocol
import copy
import math

import numpy as np

from . import projection, science, tem, virtual_section


@dataclass(frozen=True)
class PotentialSpec:
    """Inputs for a physical backend, independent of the SEM intensity proxy."""
    spacing_zyx_nm: tuple[float,float,float]
    preparation: str
    potential_model: str
    voltage_kv: float
    defocus_nm: float
    spherical_aberration_mm: float
    detector: str
    pixel_nm: float
    dose_per_nm2: float
    calibration: str


class PotentialBackend(Protocol):
    """An adapter consumes an oriented specimen potential and returns detected intensity."""
    name: str
    version: str

    def propagate(self, potential_zyx_v: np.ndarray, spec: PotentialSpec) -> np.ndarray: ...


def simulate_potential(backend: PotentialBackend, potential_zyx_v, spec: PotentialSpec):
    """Explicit opt-in only. No fallback from a missing potential to an SEM intensity."""
    if backend is None or potential_zyx_v is None or spec is None:
        raise ValueError("Requires a potential backend, potential in volts and instrument specification")
    a = np.asarray(potential_zyx_v)
    positive = [*spec.spacing_zyx_nm,spec.voltage_kv,spec.pixel_nm,spec.dose_per_nm2]
    if (len(positive)!=6 or min(positive)<=0 or not np.isfinite(positive).all()
            or not np.isfinite([spec.defocus_nm,spec.spherical_aberration_mm]).all()
            or a.dtype.kind not in "fc" or a.ndim!=3 or not a.size or not np.isfinite(a).all()
            or not all((spec.preparation,spec.potential_model,spec.detector,spec.calibration,
                        backend.name,backend.version))):
        raise ValueError("Invalid specimen potential or instrument specification")
    result = np.asarray(backend.propagate(a,spec))
    if (result.ndim!=2 or not result.size or result.dtype.kind not in "fiu"
            or not np.isfinite(result).all() or result.min()<0):
        raise ValueError("Expected a nonnegative finite detector image")
    return result,dict(backend=backend.name,version=backend.version,spec=asdict(spec))


SHAPES = {
    "flat": "50 nm sheet",
    "inclined": "50 nm sheet, normal rotated by 30 degrees",
    "curved": "350 nm radius, 50 nm wall",
    "folded": "Continuous U with a 65 nm bend and two visible limbs",
    "aperture": "80 nm circular opening through a 50 nm sheet",
    "tapered": "Width changes from 30 to 70 nm over 200 nm",
    "thickened": "90 nm peak on a 50 nm baseline",
    "adjacent": "Two 50 nm sheets, 21 nm clear gap",
}


def phantom(name,z,y,x):
    """Continuous membership at broadcast-compatible z,y,x coordinates in nm."""
    if name=="flat":
        mask = abs(x)<25
    elif name=="inclined":
        mask = abs(x*math.sqrt(3)/2-z*.5)<25
    elif name=="curved":
        mask = abs(np.hypot(x-350,z)-350)<25
    elif name=="folded":
        mask = abs(np.hypot(x-.35*z,np.maximum(y,0))-65)<25
    elif name=="aperture":
        mask = (abs(x)<25)&(np.hypot(y,z)>=40)
    elif name=="tapered":
        mask = abs(x)<25+np.clip(y,-100,100)/10
    elif name=="thickened":
        mask = abs(x)<25+20*np.exp(-(y/50)**2-(z/40)**2)
    elif name=="adjacent":
        mask = abs(abs(x)-35.5)<25
    else:
        raise ValueError("Unknown specimen")
    return np.broadcast_to(mask,np.broadcast_shapes(z.shape,y.shape,x.shape))


def _morphology():
    rows = []
    z,y,x = np.ogrid[-3:4,-18:19,-28:29]
    v,u = np.ogrid[-100:101:2,-160:161:2]
    w = np.arange(-34.75,35,.5)[:,None,None]
    for name,description in SHAPES.items():
        direct = phantom(name,w,v,u).mean(axis=0)
        expected,flags = projection.measure(direct,2)
        for step in (50,70):
            pitch = (step,7,7)
            masks = phantom(name,z*step,y*7,x*7)
            field = virtual_section.reconstruct(masks,pitch)
            projected,support = virtual_section.section(field,pitch,(3*step,126,196),
                                                       0,2,70,direct.shape)
            observed,actual = projection.measure(projected,2)
            errors = [abs(a-b) for a,b in zip(expected,observed) if None not in (a,b)]
            rows.append(dict(name=name,description=description,spacing_nm=step,
                             center_truth=flags[50],center_result=actual[50],
                             direct_width_nm=expected[50],projected_width_nm=observed[50],
                             pairs=len(errors),mae_nm=round(float(np.mean(errors)),3) if errors else None,
                             flag_changes=sum(a!=b for a,b in zip(flags,actual)),
                             partial_pixels=int(((projected>0)&(projected<1)).sum()),
                             coverage=float(support.mean()),occupancy_mae=round(float(abs(direct-projected).mean()),6)))
    return rows


def _apertures():
    """Integrate linear interpolation analytically using the antiderivative of a tent."""
    def integral(x):
        return np.where(x<0,np.maximum(0,1+x)**2/2,1-np.maximum(0,1-x)**2/2)
    rows = []
    for size in (40,80,120):
        for step in (50,70):
            offset = ((np.arange(1000)+.5)/1000-.5)*step
            z = step*np.arange(-3,4)-offset[:,None]
            absent = abs(z)<size/2
            weight = (integral((35-z)/step)-integral((-35-z)/step))*step/70
            missing = np.clip((weight*absent).sum(axis=1),0,1)
            rows.append(dict(diameter_nm=size,step_nm=step,offsets=1000,
                             missed=int((~absent.any(axis=1)).sum()),truth=min(1,size/70),
                             missing_range=[round(float(f(missing)),6) for f in (np.min,np.max)]))
    return rows


@lru_cache(maxsize=1)
def _report():
    checks = []
    def check(name,expected,observed,unit,tolerance=0.):
        passed = bool(np.allclose(expected,observed,atol=tolerance,rtol=0))
        checks.append(dict(name=name,expected=expected,observed=observed,unit=unit,
                           tolerance=tolerance,passed=passed))

    # Transform direction is independently identifiable on a shifted texture.
    sample = np.random.default_rng(31).normal(size=(127,143))
    for x,y in ((13,-10),(-5,2)):
        shift = science._translation(sample,np.roll(sample,(y,x),axis=(0,1)))
        check(f"Recover translation ({x}, {y})",[-x,-y],shift.tolist(),"px")

    # Test the same live-pose integrator used by the instrument.
    sdf = np.broadcast_to(abs(np.arange(-160,161)*projection.GRID)-25.,(7,161,321))
    middle = len(sdf)//2
    for angle in (0,15,30,45,60,75):
        for h in (0,70):
            cut,_,_,_ = projection.integrate(sdf,None,70,angle,0,h,None,False,middle)
            theta = math.radians(angle)
            extent = 50/math.cos(theta)+h*math.tan(theta)
            # SDF support extends only +/-210 nm. At 75 degrees the theoretical
            # extent exceeds this span. Verify that the renderer censors its edges.
            if not np.isfinite(cut[40,abs(projection.X)<=extent/2]).all():
                check(f"{angle} degrees, {h} nm slab outside stack",True,
                      projection.measure(cut,5)[1][40]=="unsupported","censored")
                continue
            check(f"{angle} degrees, {h} nm slab",round(extent,4),
                  float((cut[40]>0).sum()*projection.PIXEL),"nm",
                  projection.PIXEL+(2*abs(math.tan(theta)) if h else 0))
    cut,_,_,_ = projection.integrate(sdf,None,70,0,0,70,middle,False,middle)
    check("Omitted anchor support",0,int(np.isfinite(cut).sum()),"pixels")

    volume = np.full((20,41,41),.01)
    camera = tem.Camera(pixels=9,pitch=1.,twist=0.,convergence=0.)
    transmission = tem.expose(volume,(2,2,2),0,camera)
    check("Uniform attenuation",math.exp(-.4),float(transmission.mean()),"flux",1e-9)
    check("Increasing stain reduces intensity",True,
          bool((tem.expose(volume*2,(2,2,2),0,camera)<transmission).all()),"monotonic")
    noise = tem.expose(volume,(2,2,2),0,camera,seed=31)
    check("Repeated detector seed",True,np.array_equal(noise,tem.expose(volume,(2,2,2),0,camera,seed=31)),
          "identical")
    structures = _morphology()
    for name,flag in [("aperture","empty"),("folded","multiple"),("adjacent","multiple")]:
        check(name+" centre at both spacings",2,
              sum(r["center_result"]==flag for r in structures if r["name"]==name),flag)
    aperture = _apertures()
    # For uniform phase an infinitesimal plane misses the central chord with
    # probability max(0,1-diameter/step). A midpoint grid can differ by one count.
    predicted = [round(r["offsets"]*max(0,1-r["diameter_nm"]/r["step_nm"]),5)
                 for r in aperture]
    check("Aperture misses under uniform phase",predicted,
          [r["missed"] for r in aperture],"counts across all diameter and spacing pairs",1)
    successes = sum(c["passed"] for c in checks)
    return dict(status="passed" if successes==len(checks) else "failed",
                summary=f"{successes}/{len(checks)} synthetic checks passed. Eight structures at two spacings.",
                checks=checks,structures=structures,apertures=aperture,
                physical=dict(status="unavailable",backend="PotentialBackend.propagate",
                              reason="The released crops lack a calibrated specimen potential, preparation and optics."),
                scope="Geometry and approximate attenuation only. Synthetic results do not identify anatomy.")


def report():
    return copy.deepcopy(_report())
