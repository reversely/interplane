"""Serialized writes, revision-checked operations and a browser-independent worker."""
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager

from . import operations as ops, collection as c, drivers

BACKENDS = {"local","codex","claude"}
ACTIVE = {"queued", "running"}
PROTOCOL = "interplane.v1"


class Conflict(ValueError):
    pass


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def short(value, size=1000):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= size:
        raise ValueError(f"Enter 1–{size} characters")
    return value.strip()


def public(plan):
    return {k:v for k,v in plan.items() if k not in ("ticket","edits","previous","pending_ticket")}


def elapsed(start):
    return round((time.monotonic()-start)*1000, 2)


def plan_hash(plan):
    return digest({k:v for k,v in plan.items() if k not in ("updated","cursor","ticket")})


def record(plan, events, kind, actor, **fields):
    item = dict(seq=len(events)+1, at=time.time(), kind=kind, actor=actor, revision=plan["revision"],
                plan_hash=plan_hash(plan), geometry=plan["geometry"], edits=plan["edits"], pose=plan["pose"],
                previous=events[-1]["hash"] if events else plan["source"], **fields)
    item["hash"] = digest(item)
    events.append(item)
    plan["updated"] = item["at"]
    plan["cursor"] = item["seq"]


class Studio:
    def __init__(self, root):
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "investigations.sqlite"
        self.stop = threading.Event()
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, updated REAL, plan TEXT, manifest TEXT);
                CREATE TABLE IF NOT EXISTS history(id TEXT, seq INTEGER, item TEXT, PRIMARY KEY(id, seq));
                CREATE TRIGGER IF NOT EXISTS frozen BEFORE UPDATE ON history BEGIN SELECT RAISE(ABORT,'immutable'); END;
                CREATE TRIGGER IF NOT EXISTS retain BEFORE DELETE ON history BEGIN SELECT RAISE(ABORT,'immutable'); END;
                CREATE TABLE IF NOT EXISTS requests(token TEXT PRIMARY KEY, fingerprint TEXT, id TEXT, cursor INTEGER);
            """)

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    def list(self):
        with self.db() as db:
            return [public(json.loads(row[0])) for row in db.execute("SELECT plan FROM sessions ORDER BY updated DESC")]

    def load(self, db, ident):
        row = db.execute("SELECT plan,manifest FROM sessions WHERE id=?", (ident,)).fetchone()
        if not row:
            raise ValueError("Unknown investigation")
        events = [json.loads(it[0]) for it in db.execute("SELECT item FROM history WHERE id=? ORDER BY seq", (ident,))]
        doc = dict(plan=json.loads(row[0]), manifest=json.loads(row[1]), events=events)
        verify(doc)
        return doc

    def snapshot(self, ident):
        with self.db() as db:
            doc = self.load(db, ident)
        doc["plan"].pop("ticket", None)
        return doc

    def save(self, db, doc, start):
        p = doc["plan"]
        db.execute("INSERT INTO sessions VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "updated=excluded.updated, plan=excluded.plan",
                   (p["id"], p["updated"], encode(p), encode(doc["manifest"])))
        db.executemany("INSERT INTO history VALUES (?,?,?)",
                       [(p["id"], e["seq"], encode(e)) for e in doc["events"][start:]])

    def command(self, payload):
        if type(payload) is not dict:raise ValueError("Expected a command object")
        token = short(payload["request_id"], 100)
        fingerprint = digest(payload)
        actor = short(payload["actor"], 50)
        if actor.lower() in BACKENDS | {"system"}:
            raise ValueError("Choose a researcher name")
        with self.db(True) as db:
            prior = db.execute("SELECT fingerprint,id,cursor FROM requests WHERE token=?", (token,)).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    raise Conflict("Request ID already used")
                return dict(id=prior[1], cursor=prior[2])
            if payload["action"] == "create":
                doc = self.create(db, payload, actor)
                start = 0
            else:
                doc = self.load(db, short(payload["id"], 64))
                start = len(doc["events"])
                self.apply(doc, payload, actor)
            for e in doc["events"][start:]:
                e.pop("hash")
                e.update(request_id=token, previous=doc["events"][e["seq"]-2]["hash"] if e["seq"]>1 else doc["plan"]["source"])
                e["hash"] = digest(e)
            self.save(db, doc, start)
            p = doc["plan"]
            db.execute("INSERT INTO requests VALUES (?,?,?,?)", (token, fingerprint, p["id"], p["cursor"]))
            return dict(id=p["id"], cursor=p["cursor"])


    def create(self,db,d,actor):
        parent=d.get("parent")
        base=None
        if parent:
            origin=self.load(db,short(parent,64))
            n=d["through"]
            if type(n) is not int or not 1<=n<=len(origin["events"]):
                raise ValueError("Choose a branch point")
            base=origin["events"][n-1]
            selection=origin["plan"]["selection"]
        else:
            selection=c.selection(d["selection"])
            ops.validate("acquire_virtual_tem",d.get("pose"))
        view=d.get("snapshot",{})
        manifest=dict(contract=PROTOCOL,operator=ops.VERSION,inputs=c.SOURCE,selection=selection,
                      fields=c.FIELDS,collection=c.COLLECTION,mode="exploratory",parent=parent,through=base["seq"] if base else None,
                      inherited=base["hash"] if base else None,
                      initial_edits=base["edits"] if base else {},pose=base["pose"] if base else dict(d["pose"]))
        p=dict(id=uuid.uuid4().hex,objective=short(d["objective"],500),owner=actor,selection=selection,
               parent=parent,through=manifest["through"],source=digest(manifest),status="ready",revision=0,
               geometry=0,edits=manifest["initial_edits"],previous=manifest["initial_edits"],pose=manifest["pose"],
               backend=None,model=None,used=0,limit=0,input_tokens=0,output_tokens=0,cursor=0,dirty=False)
        events=[]
        record(p,events,"created",actor,reason=p["objective"],snapshot=view,
               parent=parent,through=p["through"],inherited=base.get("result",{}).get("summary") if base else None)
        return dict(plan=p,events=events,manifest=manifest)

    def apply(self,doc,d,actor):
        p,events=doc["plan"],doc["events"]
        action=d["action"]
        if type(d["revision"]) is not int or d["revision"]!=p["revision"]:
            raise Conflict("This revision changed. Keep your draft and branch from the earlier event.")
        if action not in ("pause","cancel","note") and not compatible(doc):
            raise Conflict("Input or instrument version changed. Open a new investigation.")
        if action in ("note","guidance","judgment"):
            target=d.get("evidence",p["cursor"])
            if type(target) is not int or not 1<=target<=p["cursor"]:
                raise ValueError("Choose a recorded event")
            if action=="guidance":p["revision"]+=1
            record(p,events,action,actor,reason=short(d["reason"]),evidence=target,snapshot=d.get("snapshot",{}))
        elif action=="operation":
            op,args=d["op"],d["args"]
            start=time.monotonic()
            result=ops.execute(op,args,p,events)
            publish(p,events,actor,op,args,result,short(d["reason"]),start,snapshot=d.get("snapshot",{}))
        elif action in ("edit","accept","reject","keep"):
            reason=short(d["reason"])
            if action=="edit":
                face,points=d["face"],d["points"]
            else:
                face,points=ops.proposal(events,d["proposal"],p["geometry"])
            if action in ("accept","edit"):
                changed=ops.corrected(p["edits"],face,points)
                p.update(previous=p["edits"],edits=changed,geometry=p["geometry"]+1,dirty=True,
                         pending_pose=d.get("pose",p["pose"]),pending_ticket=uuid.uuid4().hex)
                ops.validate("acquire_virtual_tem",p["pending_pose"])
                p["pose"]=p["pending_pose"]
            p["revision"]+=1
            record(p,events,action,actor,op=action,args=dict(face=face,points=points,proposal=d.get("proposal")),
                   reason=reason,snapshot=d.get("snapshot",{}),
                   stale=[e["seq"] for e in events if e.get("op") in ops.CUTS and e["geometry"]==p["geometry"]-1]
                   if action in ("edit","accept") else [])
        elif action=="start" and p["status"]=="ready" or action=="resume" and p["status"] in ("paused","failed"):
            if action=="start":
                backend=d["backend"]
                if backend not in BACKENDS or type(d["limit"]) is not int or not 1<=d["limit"]<=30:
                    raise ValueError("Choose an investigator and 1–30 turns")
                p.update(backend=backend,limit=d["limit"])
            if p["used"]>=p["limit"]:
                raise Conflict("Allowance used. Start a branch.")
            if p["backend"]!="local":
                config=drivers.status()[p["backend"]]
                if d.get("consent") is not True or not config["available"]:
                    raise ValueError("Check provider settings and confirm sharing.")
                p["model"]=config["model"]
            p.update(status="queued",ticket=None)
            record(p,events,action,actor,reason=f'{p["backend"].title()} · {p["limit"]} turns',backend=p["backend"],limit=p["limit"],model=p["model"],consent=d.get("consent") is True)
        elif (action=="pause" and p["status"] in ACTIVE) or (action=="cancel" and p["status"] in ACTIVE|{"failed","paused"}):
            p.update(status="paused" if action=="pause" else "cancelled",ticket=None)
            record(p,events,action,actor,reason="Paused" if action=="pause" else "Stopped")
        else:
            raise Conflict("The investigation changed. Review its latest state.")

    def recover(self):
        for item in self.list():
            if item["status"]=="running" or item["status"]=="queued" and item["backend"]!="local":
                with self.db(True) as db:
                    doc=self.load(db,item["id"])
                    p,events=doc["plan"],doc["events"]
                    p.update(status="paused",ticket=None)
                    record(p,events,"pause","system",reason="Interrupted by restart. Review the remaining allowance before resuming.")
                    self.save(db,doc,len(events)-1)

    def recut(self,ident):
        doc=self.snapshot(ident)
        base=doc["plan"]
        if not base["dirty"]:return
        start=time.monotonic()
        args=base["pending_pose"]
        try:
            if not compatible(doc):raise ValueError("Instrument changed")
            result=ops.execute("compare_fixed_pose",args,base,doc["events"])
        except Exception:
            logging.exception("Comparison failed")
            result=None
        with self.db(True) as db:
            doc=self.load(db,ident)
            p,events=doc["plan"],doc["events"]
            first=len(events)
            if p["pending_ticket"]!=base["pending_ticket"]:
                record(p,events,"discarded","system",reason="Superseded cut",input_geometry=base["geometry"])
            elif p["dirty"]:
                p.update(dirty=False)
                if result:
                    publish(p,events,"system","compare_fixed_pose",args,result,
                            "Recomputed after a contour correction at the unchanged pose.",start,kind="recomputed")
                else:
                    record(p,events,"failed","system",reason="Recomputation failed. Check the source and repeat the cut.")
            self.save(db,doc,first)

    def tick(self,ident):
        with self.db(True) as db:
            doc=self.load(db,ident)
            p,events=doc["plan"],doc["events"]
            if p["status"]!="queued" or p["dirty"]:return
            if not compatible(doc) or p["used"]>=p["limit"]:
                p["status"]="exhausted" if p["used"]>=p["limit"] else "failed"
                record(p,events,p["status"],"system",reason="Check allowance and source version.")
                self.save(db,doc,len(events)-1)
                return
            p.update(ticket=uuid.uuid4().hex,status="running",used=p["used"]+1)
            backend=p["backend"]
            record(p,events,"turn",backend,reason=f'Choosing observation {p["used"]} of {p["limit"]}')
            self.save(db,doc,len(events)-1)
        base=p
        start=time.monotonic()
        usage={}
        error=None
        meta=dict(input_revision=p["revision"],based_on=p["cursor"]-1)
        try:
            if backend=="local":
                from .policy import local
                decision=local(p,events)
            else:
                context=packet(p,events)
                meta["input_digest"]=digest(context)
                decision,usage=drivers.decide(backend,context,ops.TOOLS)
            op,args=decision["op"],decision["args"]
            refs=decision["evidence_refs"]
            if type(refs) is not list or any(type(n) is not int or not 1<=n<p["cursor"] for n in refs):
                raise ValueError("Invalid evidence reference")
            reason=short(decision["reason"])
            meta.update(expectation=short(decision["expectation"]),decision_rule=short(decision["decision_rule"]),
                        evidence_refs=refs,decision_ms=elapsed(start))
            result=ops.execute(op,args,p,events)
        except ValueError as exc:
            error=str(exc)[:240] if type(exc) is ValueError else "Invalid tool request"
        except Exception:
            logging.exception("Decision failed")
            error="Decision failed. Check operation parameters."
        with self.db(True) as db:
            doc=self.load(db,ident)
            p,events=doc["plan"],doc["events"]
            first=len(events)
            meta["usage"]=usage
            for k in ("input_tokens","output_tokens"):p[k]+=usage.get(k,0)
            if p.get("ticket")!=base["ticket"]:
                record(p,events,"discarded",backend,reason="Turn invalidated by run control.",**meta)
            else:
                p.update(ticket=None,status="queued")
                if p["revision"]!=base["revision"]:
                    record(p,events,"discarded",backend,reason="Correction received. Reassess the latest revision.",**meta)
                elif error:
                    p["status"]="failed"
                    record(p,events,"failed",backend,reason=error,**meta)
                else:
                    if op=="finish":p["status"]="completed"
                    publish(p,events,backend,op,args,result,reason,start,**meta)
                if p["used"]>=p["limit"] and p["status"]=="queued":
                    p["status"]="exhausted"
                    record(p,events,"exhausted","system",reason="Allowance used. Review unresolved alternatives on a branch.")
            self.save(db,doc,first)

    def work(self,recuts=False):
        while not self.stop.wait(.25 if recuts else 1.6):
            for p in reversed(self.list()):
                if p["dirty"] if recuts else p["status"]=="queued" and not p["dirty"]:
                    try:
                        (self.recut if recuts else self.tick)(p["id"])
                    except Exception:
                        logging.exception("Could not advance %s",p["id"])


def compatible(doc):
    return doc["manifest"]["operator"]==ops.VERSION and doc["manifest"]["inputs"]==c.SOURCE


def publish(p,events,actor,op,args,result,reason,start,kind="operation",**meta):
    if op in ops.CUTS and kind!="recomputed":p["pose"]=result["pose"]
    record(p,events,kind,actor,op=op,args=args,result=result,reason=reason,
           product=digest(result),duration_ms=elapsed(start),**meta)


def verify(doc,recompute=False):
    p,manifest,events=doc["plan"],doc["manifest"],doc["events"]
    previous=digest(manifest)
    if previous!=p["source"] or not events or p["cursor"]!=len(events) or plan_hash(p)!=events[-1]["plan_hash"]:
        raise ValueError("Invalid manifest or incomplete history")
    if recompute and not compatible(doc):raise ValueError("Matching operator and sources required")
    if recompute:
        for key in c.NAMES:c.png(key)
        if c.sha((c.DATA/"study.json").read_bytes().replace(b"\r\n",b"\n"))!=c.SOURCE["study"]:raise ValueError("Trace metadata changed")
    state=dict(pose=manifest["pose"],edits=manifest["initial_edits"],previous=manifest["initial_edits"],selection=manifest["selection"],geometry=0)
    for i,e in enumerate(events):
        if e["seq"]!=i+1 or e["previous"]!=previous or e["hash"]!=digest({k:v for k,v in e.items() if k!="hash"}):
            raise ValueError("Broken event chain")
        previous=e["hash"]
        if e["kind"] in ("edit","accept"):
            a=e["args"]
            state.update(previous=state["edits"],edits=ops.corrected(state["edits"],a["face"],a["points"]),geometry=state["geometry"]+1)
        if e["geometry"]!=state["geometry"] or e["edits"]!=state["edits"]:
            raise ValueError("Geometry mismatch")
        if recompute and e["kind"] in ("operation","recomputed"):
            result=ops.execute(e["op"],e["args"],state,events[:i])
            if digest(result)!=e["product"] or digest(e["result"])!=e["product"]:
                raise ValueError("Numerical replay differs at #"+str(i+1))
        state["pose"]=e["pose"]
    if (p["edits"]!=state["edits"] or p["previous"]!=state["previous"] or p["geometry"]!=state["geometry"] or
        p["selection"]!=manifest["selection"] or p["revision"]!=events[-1]["revision"] or p["objective"]!=events[0]["reason"]):
        raise ValueError("Plan differs from recorded evidence")
    return previous


def portable(doc):
    """Verify a downloaded investigation locally. Never execute archived agent messages."""
    if not isinstance(doc,dict) or set(doc)!={"plan","manifest","events"}:
        raise ValueError("Expected an Interplane investigation export.")
    checked=verify(doc,True)
    return dict(head=checked,operations=sum("product" in e for e in doc["events"]))


def packet(p,events):
    history=[]
    for e in events:
        if e["kind"]=="turn":continue
        row={k:e[k] for k in ("seq","kind","reason","actor","op","args","revision","geometry") if k in e}
        r=e.get("result",{})
        row["evidence"]={k:r[k] for k in ("summary","alternatives","width_nm","coverage","mismatch_nm","pairs","method",
                        "changed","steps_nm","unsupported","scores","max_delta_nm","peak_face","support","station_nm","pitch_nm") if k in r}
        history.append(row)
    return dict(question=p["objective"],selection=p["selection"],source_field_calibration=c.FIELDS[p["selection"]["view"]],
                serial_nm_per_pixel={face:c.FIELDS[face]["pitch"] for face in c.FACES},
                registration_face_order=c.FACES[1:-1],
                faces=c.FACES,methods=ops.METHODS,geometry=p["geometry"],overrides=p["edits"],
                pose=p["pose"],remaining=p["limit"]-p["used"]+1,history=history[-16:],
                guidance=[r for r in history if r["kind"] in ("guidance","judgment","edit","accept","reject")][-6:],
                preview_png=ops.preview(p,events),preview="Marked field, then latest serial anchor where applicable. Unpaired acquisitions.")
