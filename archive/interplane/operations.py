"""Shared numerical instruments. No language model may publish measurements."""
import base64
import io
import json
from pathlib import Path

import numpy as np
from PIL import ImageDraw

from . import collection as c, science

VERSION = c.sha(b"".join((Path(__file__).parent/name).read_bytes().replace(b"\r\n",b"\n")
                         for name in ["science.py","projection.py","virtual_section.py","tracking.py","operations.py","collection.py"]))
METHODS = {
    "L1":["Sirianni et al. · Figs 1–4","https://pmc.ncbi.nlm.nih.gov/articles/PMC2662946/",
          "A gap in a lung section needs spatial follow-up. Dimensions in that study do not label this field."],
    "L2":["Schneider et al. · §4.3","https://pmc.ncbi.nlm.nih.gov/articles/PMC7038159/",
          "Inspect adjacent structures where paths can switch. Their FIB-SEM sampling was denser."],
    "L3":["Lettau et al. · 2022","https://pubmed.ncbi.nlm.nih.gov/35438000/",
          "Test alternate orientations of one structure. This analogy comes from surfactant tomography."],
    "L4":["Wan et al. · §§2.1–2.2","https://pmc.ncbi.nlm.nih.gov/articles/PMC5773259/",
          "A simulated projection tests geometric consequences. Stain and detector parameters require calibration."],
    "L5":["He et al. · Figs 1–3","https://pmc.ncbi.nlm.nih.gov/articles/PMC6113311/",
          "Backscatter integrates depth. A dual-energy response cannot be inferred here."],
    "L6":["Deng et al. · Tables 1–3","https://xueyangfu.github.io/paper/2020/MICCAI.pdf",
          "Vary degradation assumptions. Simulated downsampling cannot validate TEM contrast."],
}


def choice(items):
    return dict(type="string",enum=list(items))


def number(low,high):
    return dict(type="integer",minimum=low,maximum=high)


def tool(description,**args):
    return dict(description=description,input_schema=dict(type="object",properties=args,
                required=list(args),additionalProperties=False))


STATION=number(0,len(c.TRACES[0])-1)
TEXT=dict(type="string",minLength=1,maxLength=1000)
POSE_FIELDS=dict(anchor=choice(c.FACES),ribbon=number(1,1000),station=STATION,angle=number(-75,75),slab=number(0,160),depth=number(-210,210),
                 spacing=number(1,1000),omit=choice(["none",*c.FACES]),
                 registration=choice(["raw","global","local"]),renderer=choice(["occupancy","attenuation"]))
W,H=[max(v["crop"][d] for v in c.FIELDS.values()) for d in (2,3)]
REGION=dict(view=choice(c.FIELDS),x=number(0,W-1),y=number(0,H-1),w=number(1,W),h=number(1,H))
TOOLS={
    "hypotheses":tool("Record at least two competing explanations, one per line.",alternatives=TEXT),
    "profile":tool("Read native grayscale across the middle row of a crop-local rectangle.",**REGION),
    "register_faces":tool("Compare raw, global and local displacement across the original serial traces.",anchor=choice(c.FACES),station=STATION),
    "independent_track":tool("Test an independent ridge and review its identity against the reference drawing."),
    "check_tracking":tool("Inspect cross-face drift and identity at one station.",station=STATION),
    "optimize_contour":tool("Propose a paired-edge path with fixed endpoints. Keep human overrides.",face=choice(c.FACES),station=STATION),
    "compare_contours":tool("Compare a current and proposed path at one fixed pose without accepting.",proposal=number(1,99999),**POSE_FIELDS),
    "acquire_virtual_tem":tool("Cut the active geometry. Depth relative to anchor, slab and spacing in nm, angle in degrees.",**POSE_FIELDS),
    "compare_fixed_pose":tool("Recut the preceding and current geometry at the same pose.",**POSE_FIELDS),
    "review":tool("Request a human identity or registration check.",face=choice(c.FACES),station=STATION),
    "commission":tool("Describe a follow-up study and controls.",study=TEXT,face=choice(c.FACES),station=STATION),
    "finish":tool("Record the strongest supported conclusion and remaining uncertainty.",verdict=TEXT),
}
CUTS={"acquire_virtual_tem","compare_fixed_pose","compare_contours"}


def validate(op,args):
    if type(op) is not str or op not in TOOLS or type(args) is not dict:
        raise ValueError("Unknown operation")
    fields=TOOLS[op]["input_schema"]["properties"]
    if args.keys()!=fields.keys():
        raise ValueError("Check operation parameters")
    for k,v in args.items():
        f=fields[k]
        if f["type"]=="integer":
            valid=type(v) is int and ("enum" in f or f["minimum"]<=v<=f["maximum"])
        else:
            valid=type(v) is str and bool(v.strip()) and len(v)<=f.get("maxLength",1000)
        if not valid or ("enum" in f and v not in f["enum"]):
            raise ValueError("Invalid "+k)


def proposal(events,n,geometry):
    if type(n) is not int or not 1<=n<=len(events):
        raise ValueError("Choose an existing proposal")
    event=events[n-1]
    if event.get("op")!="optimize_contour" or event["geometry"]!=geometry:
        raise ValueError("Choose a proposal from this geometry")
    return event["args"]["face"],event["result"]["points"]


def corrected(edits,face,points):
    if face not in c.FACES or type(points) is not list or not 0<len(points)<=80:
        raise ValueError("Choose 1–80 contour points")
    new=dict(edits)
    for pt in points:
        if type(pt) is not list or len(pt)!=3 or any(type(x) not in (int,float) for x in pt):
            raise ValueError("Invalid point")
        i,x,y=pt
        if type(i) is not int or not 0<=i<len(c.TRACES[0]) or not 0<=x<c.FIELDS[face]["crop"][2] or not 0<=y<c.FIELDS[face]["crop"][3]:
            raise ValueError("Point outside the calibrated crop")
        new[f"{face}/{i}"]=[x,y]
    return new


def execute(op,args,p,events):
    validate(op,args)
    edits=p["edits"]
    if op=="hypotheses":
        alternatives=list(dict.fromkeys(v.strip() for v in args["alternatives"].splitlines() if v.strip()))
        if len(alternatives)<2:raise ValueError("Enter two distinct explanations, one per line.")
        return dict(summary=" / ".join(alternatives),alternatives=alternatives)
    if op=="profile":
        a=c.selection(args)
        v=a["view"]
        x,y=a["x"],a["y"]+a["h"]//2
        raw=np.asarray(c.image(v))[y,x:x+a["w"]]
        info=c.FIELDS[v]
        return dict(summary=f'{len(raw)} native samples · range {raw.min()}–{raw.max()}',values=raw.tolist(),
                    origin=[info["crop"][0]+x,info["crop"][1]+y],pitch_nm=info["pitch"],method="L1")
    if op=="register_faces":
        r=science.registration(**args)
        local=r["station_nm"]
        i=int(np.argmax(local["global"]))
        return dict(**r,summary=f'S{c.FACES[i+1]} · station {args["station"]} · largest global residual · '
                    f'{local["raw"][i]} nm raw → {local["global"][i]} nm global · {local["local"][i]} nm local · '
                    f'{r["pitch_nm"]} nm/px serial',method="L2")
    if op=="independent_track":
        from .tracking import independent
        return {**independent(),"method":"L2"}
    if op=="check_tracking":
        j=args["station"]
        raw=np.array([edits.get(f"{f}/{j}",c.TRACES[i][j]) for i,f in enumerate(c.FACES)])
        aligned=raw+np.array(science.registration(p["pose"]["anchor"],j)["shifts"]["global"])
        d=c.FIELDS[p["pose"]["anchor"]]["pitch"]*np.linalg.norm(np.diff(aligned,axis=0),axis=1)
        return dict(summary=f'Station {j} · largest registered step {max(d):.1f} nm',points=raw.tolist(),
                    aligned=aligned.tolist(),steps_nm=d.round(3).tolist(),peak_face=c.FACES[int(d.argmax())+1],
                    identity="Unverified",method="L2")
    if op=="optimize_contour":
        r=science.optimize(edits,**args)
        r["optimizer"]=r.pop("method")
        return dict(**r,summary=f'S{args["face"]} · {len(r["points"])} proposed points · {len(r["unsupported"])} unsupported',method="L2")
    if op in CUTS:
        a=dict(args)
        prior=p["previous"]
        current=edits
        if op=="compare_contours":
            face,points=proposal(events,a.pop("proposal"),p["geometry"])
            prior=edits
            current=corrected(edits,face,points) if points else edits
        r=science.render(current,a,p["selection"])
        summary=f'{a["angle"]}° · {a["slab"]} nm slab · {a["spacing"]} nm spacing · '
        summary+=f'{r["width_nm"]} nm projected' if r["width_nm"] is not None else "No measurable width"
        if op!="acquire_virtual_tem":
            old=science.render(prior,a,p["selection"])
            pairs=[abs(x-y) for x,y in zip(old["widths"],r["widths"]) if x is not None and y is not None]
            changed=sum(x!=y for x,y in zip(old["widths"],r["widths"]))
            r.update(previous=old,changed=changed,common=len(pairs),max_delta_nm=max(pairs,default=None))
            summary+=f' · {changed} rows changed'
        r.update(summary=summary,method="L4" if a["renderer"]=="attenuation" else "L3")
        return r
    if op=="review":
        return dict(summary=f'Check identity on S{args["face"]}, station {args["station"]}',method="L2")
    if op=="commission":
        return dict(summary=args["study"],face=args["face"],station=args["station"])
    return dict(summary=args["verdict"])


def preview(p,events):
    a=p["selection"]
    img=c.image(a["view"]).convert("RGB")
    d=ImageDraw.Draw(img)
    d.rectangle((a["x"],a["y"],a["x"]+a["w"]-1,a["y"]+a["h"]-1),outline="#ffbc60",width=3)
    img.thumbnail((420,320))
    recent=next((e for e in reversed(events) if e.get("op") in ("check_tracking","optimize_contour","register_faces","edit","accept",*CUTS)),None)
    if recent:
        from PIL import Image
        face=recent["args"].get("face",recent["args"].get("anchor",p["pose"]["anchor"]))
        station=recent["args"].get("station",p["pose"]["station"])
        points=[p["edits"].get(f"{face}/{i}",pt) for i,pt in enumerate(c.TRACES[c.FACES.index(face)])]
        x,y=map(round,points[station])
        panel=c.image(face).convert("RGB")
        ImageDraw.Draw(panel).line([tuple(pt) for pt in points],fill="#66e4bf",width=2)
        panel=panel.crop((x-200,y-118,x+200,y+118))
        sheet=Image.new("RGB",(420,img.height+240))
        sheet.paste(img);sheet.paste(panel,(0,img.height+4));img=sheet
    b=io.BytesIO();img.save(b,format="PNG")
    return base64.b64encode(b.getvalue()).decode()
