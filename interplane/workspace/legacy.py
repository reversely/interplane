"""One-way conversion of pre-v3 browser snapshots. Never load the archive as a view."""
import copy
import json

from .images import digest

QUESTION = "38affbe310b037fc8db4977308521fd1f9e08ea18550bdb08293c44a2d02e21c"
LINES = {"1d70c70bb235b441a837f6357ec2abd466b9230cfcf2a130b920eeca38f58fc6",
         "4eac6b517e69419f10ec3d67202ad825beef46bf78fb436b21ade9dcd30a4fe6"}


def convert(manifest, original):
    state = copy.deepcopy(original)
    views = state["views"]
    lung = manifest["origin"].startswith("https://nomad.")
    for name, view in views.items():
        marker = view.pop("example", False)
        fingerprint = digest((name + ":" + ",".join(map(str, view.get("line", [])))).encode())
        if marker or (lung and fingerprint in LINES):
            if fingerprint in LINES:
                view.pop("line", None)
    question = state.pop("question", "")
    if (lung and digest(question.encode()) == QUESTION) or (
            not lung and question == "Inspect " + manifest["title"]):
        question = ""
    if question:
        state["authored"] = question
    if not (question or state.get("notes") or any("line" in v for v in views.values())):
        return None
    # Former defaults and camera offsets cannot establish a deliberate selection.
    state.update(version=3, pair=[], plane=None, active=None, environment="collection")
    state["views"] = {name: view for name, view in views.items() if "line" in view}
    return state


def archive(db, collection, kind, row):
    payload = json.dumps(dict(row), sort_keys=True)
    db.execute("INSERT OR IGNORE INTO legacy_archive VALUES (?,?,?,?)",
               (digest((kind + payload).encode()), collection, kind, payload))


def migrate(db):
    db.execute("BEGIN IMMEDIATE")
    for table in ("revisions", "drafts"):
        rows = db.execute(f"""SELECT r.rowid AS rid,r.*,c.manifest FROM {table} r
            JOIN collections c ON c.id=r.collection
            WHERE json_extract(state,'$.version') IS NOT 3""").fetchall()
        for item in rows:
            row = dict(item)
            rid = row.pop("rid")
            manifest = json.loads(row.pop("manifest"))
            archive(db, row["collection"], table, row)
            try:
                clean = convert(manifest, json.loads(row["state"]))
            except (KeyError, TypeError, AttributeError):
                clean = None
            if clean is None:
                db.execute(f"DELETE FROM {table} WHERE rowid=?", (rid,))
            else:
                db.execute(f"UPDATE {table} SET state=? WHERE rowid=?", (json.dumps(clean), rid))
