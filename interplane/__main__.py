import ipaddress
import os
import re
import threading
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory
from waitress import create_server

from . import operations as ops
from .ledger import Conflict, Studio, verify, portable
from . import collection as c, drivers, science, blind
import argparse
PROTOCOL="1"


@contextmanager
def ownership(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "controller.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Interplane is already running for this storage directory.") from None
        yield


def create_app(studio):
    app = Flask(__name__, static_folder=str(c.ROOT/"web"), static_url_path="/web")
    app.config["MAX_CONTENT_LENGTH"] = 16000000

    @app.before_request
    def guard():
        if request.host.split(":")[0] not in ("localhost", "127.0.0.1") or not ipaddress.ip_address(request.remote_addr).is_loopback:
            abort(403)
        if request.method == "POST" and (request.headers.get("X-Interplane") != PROTOCOL or
                request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or
                request.headers.get("Origin", request.host_url.rstrip("/")) != request.host_url.rstrip("/") or
                not request.is_json):
            abort(403)

    @app.after_request
    def secure(response):
        response.headers.update({"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
            "Content-Security-Policy":"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
        return response

    @app.errorhandler(Conflict)
    def conflict(error):
        return jsonify(error=str(error), code="conflict"), 409

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error), code="invalid_request"), 400

    @app.errorhandler(KeyError)
    @app.errorhandler(TypeError)
    def missing(error):
        return jsonify(error="Check the request fields", code="invalid_request"), 400

    @app.get("/")
    @app.get("/desk")
    @app.get("/microscopy")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/catalog")
    def catalog():
        return jsonify(faces=c.FACES,tem=c.TEM,traces=c.TRACES,fields=c.FIELDS,drivers=drivers.status(),tools=ops.TOOLS,
                       methods=ops.METHODS,operator=ops.VERSION,collection=c.COLLECTION)

    @app.post("/api/registration")
    def registration():
        args=request.get_json()
        ops.validate("register_faces",args)
        return jsonify(science.registration(**args))

    @app.get("/api/tracking")
    def tracking():
        from .tracking import independent
        return jsonify(independent())

    @app.post("/api/replay")
    def replay():
        return jsonify(portable(request.get_json()))

    @app.get("/api/controls")
    def controls():
        from .controls import report
        return jsonify(report())

    @app.get("/api/image/<key>")
    def image(key):
        return Response(c.png(key),mimetype="image/png")

    @app.get("/api/runs")
    def runs():
        return jsonify(studio.list())

    @app.get("/api/runs/<ident>")
    def detail(ident):
        response=jsonify(studio.snapshot(ident))
        if "download" in request.args:
            response.headers["Content-Disposition"]=f'attachment; filename="interplane-{ident}.json"'
        return response

    @app.get("/api/runs/<ident>/verify")
    def check(ident):
        doc=studio.snapshot(ident)
        return jsonify(head=verify(doc,True),operations=sum("product" in e for e in doc["events"]))

    @app.post("/api/preview")
    def preview():
        d=request.get_json()
        if type(d) is not dict:raise ValueError("Expected a preview object")
        if d.get("id"):
            if type(d.get("revision")) is not int:raise ValueError("Check revision")
            doc=studio.snapshot(d["id"])
            p=doc["plan"]
            n=d.get("event",0)
            if n:
                if type(n) is not int or not 0<n<=len(doc["events"]):raise ValueError("Unknown event")
                e=doc["events"][n-1]
                p.update(geometry=e["geometry"],edits=e["edits"],
                         previous=next((a["edits"] for a in reversed(doc["events"][:n]) if a["geometry"]<e["geometry"]),doc["manifest"]["initial_edits"]))
            elif d["revision"]!=p["revision"]:
                raise Conflict("Review the latest correction before recutting.")
        else:
            p=dict(edits={},previous={},selection=c.selection(d["selection"]))
        op="compare_fixed_pose" if p["previous"]!=p["edits"] else "acquire_virtual_tem"
        return jsonify(ops.execute(op,d["pose"],p,[]))

    @app.post("/api/command")
    def command():
        if len(request.get_data())>64000:abort(413)
        return jsonify(studio.command(request.get_json()))

    blind.register(app,studio.path.parent)
    return app


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8788)
    parser.add_argument("--root",type=Path,default=c.ROOT/".state")
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    with ownership(args.root):
        studio=Studio(args.root)
        studio.recover()
        server=create_server(create_app(studio),host="127.0.0.1",port=args.port,threads=6)
        url=f"http://127.0.0.1:{server.effective_port}/"
        print(url,flush=True)
        for recut in (True,False):
            threading.Thread(target=studio.work,args=(recut,),daemon=True).start()
        if args.open:webbrowser.open(url)
        try:server.run()
        finally:
            studio.stop.set()
            server.close()


if __name__=="__main__":
    main()
