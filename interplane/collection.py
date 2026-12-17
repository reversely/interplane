"""Released fields. Public coordinates are crop-local native pixels."""
import hashlib
import json
import io
from pathlib import Path

from PIL import Image
from .source import selected, manifest

ROOT = Path(__file__).resolve().parents[1]
DATA = selected()
COLLECTION=DATA.name if DATA.name!="data" else "released-crops"
STUDY = json.loads((DATA/"study.json").read_bytes())
TRACES = STUDY["traces"][::-1]
VIEWS = manifest()["views"]
FACES = [k for k,meta in VIEWS.items() if meta["field"].startswith("S")]
TEM = [k for k in VIEWS if k in STUDY["tem"]]
FIELDS = {k:dict(field=meta["field"],pitch=meta["pitch_nm"][0],crop=meta["crop"])
          for k,meta in VIEWS.items()}
if len(TRACES)!=len(FACES):
    raise ValueError("Serial faces and calibrated traces disagree")
NAMES = [*FIELDS, *(t+s for t in TEM for s in ("-prediction","-mask"))]


def sha(data):
    return hashlib.sha256(data).hexdigest()


SOURCE = {k:sha((DATA/(k+".png")).read_bytes()) for k in NAMES}
SOURCE["study"] = sha((DATA/"study.json").read_bytes().replace(b"\r\n",b"\n"))


def png(key):
    if key not in NAMES:
        raise ValueError("Unknown field")
    data=(DATA/(key+".png")).read_bytes()
    if sha(data)!=SOURCE[key]:
        raise ValueError("Field changed. Reopen the matching collection.")
    return data


def image(key):
    return Image.open(io.BytesIO(png(key))).convert("L")


def selection(s):
    if type(s) is not dict or set(s)!={"view","x","y","w","h"} or s["view"] not in FIELDS:
        raise ValueError("Choose a field and mark an interval.")
    width,height=FIELDS[s["view"]]["crop"][2:]
    if any(type(s[k]) is not int for k in "xywh") or min(s["x"],s["y"])<0 or min(s["w"],s["h"])<1 or s["x"]+s["w"]>width or s["y"]+s["h"]>height:
        raise ValueError("Region leaves the native field.")
    return s
