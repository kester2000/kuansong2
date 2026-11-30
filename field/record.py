import json
import sqlite3

SEND_UNKNOWN = "最后一次发送结果未知"
WAIT_FOR_PROMPT = "等待裁判确认新的行动机会"


class Journal:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=FULL;
          CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY, source TEXT UNIQUE, frame TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS actions (
            seq INTEGER PRIMARY KEY, view TEXT NOT NULL, response TEXT, receipt TEXT);
          CREATE TABLE IF NOT EXISTS session (key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS superseded_sends (seq INTEGER PRIMARY KEY, advanced_at INTEGER NOT NULL);
        """)

    def flag(self, key, default=""):
        row = self.db.execute("SELECT value FROM session WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def mark(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO session VALUES (?,?)", (key,value))

    def add(self, source, event):
        with self.db:
            cur = self.db.execute("INSERT OR IGNORE INTO events(source,frame) VALUES (?,?)",
                                  (source,json.dumps(event,ensure_ascii=False)))
            return cur.lastrowid if cur.rowcount else None

    def start(self, view, supersedes=None):
        with self.db:
            if supersedes is not None:
                self.db.execute("INSERT INTO superseded_sends VALUES (?,?)",(supersedes,view["event_id"]))
                self.db.execute("UPDATE session SET value='' WHERE key='paused'")
            self.db.execute("INSERT INTO actions(seq,view) VALUES (?,?)",
                            (view["event_id"],json.dumps(view,ensure_ascii=False)))

    def intent(self, seq, response):
        with self.db:
            self.db.execute("UPDATE actions SET response=? WHERE seq=?",
                            (json.dumps(response,ensure_ascii=False),seq))

    def ack(self, seq, receipt):
        with self.db:
            self.db.execute("UPDATE actions SET receipt=? WHERE seq=?", (receipt,seq))
