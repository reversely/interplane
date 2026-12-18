"""Append-only, hash-chained event ledger plus current records (SQLite)."""
import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, actor TEXT NOT NULL, verb TEXT NOT NULL,
  case_id TEXT, payload TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records (
  kind TEXT NOT NULL, id TEXT NOT NULL, case_id TEXT, data TEXT NOT NULL, updated REAL NOT NULL,
  PRIMARY KEY (kind, id));
"""
GENESIS = '0' * 64


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)


class Ledger:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)  # service serializes calls
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript(SCHEMA)

    def new_id(self, prefix):
        return f'{prefix}-{uuid.uuid4().hex[:10]}'

    def event(self, actor, verb, payload, case_id=None):
        row = self.db.execute('SELECT hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        prev = row[0] if row else GENESIS
        at = time.time()
        body = canonical(dict(at=at, actor=actor, verb=verb, case_id=case_id, payload=payload, prev=prev))
        digest = hashlib.sha256(body.encode()).hexdigest()
        self.db.execute('INSERT INTO events(at,actor,verb,case_id,payload,prev,hash) VALUES (?,?,?,?,?,?,?)',
                        (at, actor, verb, case_id, canonical(payload), prev, digest))
        return digest

    def put(self, kind, rid, data, case_id=None):
        self.db.execute('INSERT INTO records(kind,id,case_id,data,updated) VALUES (?,?,?,?,?) '
                        'ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data, updated=excluded.updated',
                        (kind, rid, case_id, canonical(data), time.time()))
        return data

    def get(self, kind, rid):
        row = self.db.execute('SELECT data FROM records WHERE kind=? AND id=?', (kind, rid)).fetchone()
        return json.loads(row[0]) if row else None

    def all(self, kind, case_id=None):
        q, args = 'SELECT data FROM records WHERE kind=?', [kind]
        if case_id is not None:
            q, args = q + ' AND case_id=?', args + [case_id]
        return [json.loads(r[0]) for r in self.db.execute(q + ' ORDER BY updated', args)]

    def feed(self, since=0, limit=200):
        rows = self.db.execute('SELECT seq,at,actor,verb,case_id,payload,hash FROM events WHERE seq>? '
                               'ORDER BY seq LIMIT ?', (since, limit))
        return [dict(seq=s, at=a, actor=ac, verb=v, case_id=c, payload=json.loads(p), hash=h)
                for s, a, ac, v, c, p, h in rows]

    def verify(self):
        prev = GENESIS
        for seq, at, actor, verb, case_id, payload, p, h in self.db.execute(
                'SELECT seq,at,actor,verb,case_id,payload,prev,hash FROM events ORDER BY seq'):
            body = canonical(dict(at=at, actor=actor, verb=verb, case_id=case_id, payload=json.loads(payload), prev=p))
            if p != prev or hashlib.sha256(body.encode()).hexdigest() != h:
                raise ValueError(f'Ledger chain broken at event {seq}')
            prev = h
        return True
