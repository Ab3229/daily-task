#!/usr/bin/env python3
"""Daily Flow: a small, single-workspace personal task manager."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
import json
import os
import sqlite3
import time
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("DAILY_FLOW_DB", ROOT / "daily-flow.sqlite3"))
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "127.0.0.1")


@contextmanager
def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("BEGIN")
        tables = {row["name"] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}

        if "tasks" in tables:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}
            if "user_id" in columns:
                db.execute("""
                    CREATE TABLE tasks_new (
                        id INTEGER PRIMARY KEY,
                        title TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        priority TEXT NOT NULL DEFAULT 'Medium',
                        category TEXT NOT NULL DEFAULT 'Personal',
                        status TEXT NOT NULL DEFAULT 'Pending',
                        created_at TEXT NOT NULL,
                        due_date TEXT NOT NULL,
                        completed_at TEXT
                    )
                """)
                db.execute("""
                    INSERT INTO tasks_new
                    SELECT id, title, description, priority, category, status,
                           created_at, due_date, completed_at
                    FROM tasks
                """)
                db.execute("DROP TABLE tasks")
                db.execute("ALTER TABLE tasks_new RENAME TO tasks")

        if "reviews" in tables:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(reviews)")}
            if "user_id" in columns:
                old_reviews = db.execute(
                    "SELECT review_date, notes FROM reviews ORDER BY review_date, user_id"
                ).fetchall()
                db.execute("DROP TABLE reviews")
                db.execute("""
                    CREATE TABLE reviews (
                        review_date TEXT PRIMARY KEY,
                        notes TEXT NOT NULL DEFAULT ''
                    )
                """)
                merged_reviews = {}
                for review in old_reviews:
                    date = review["review_date"]
                    note = review["notes"]
                    if date in merged_reviews and note:
                        merged_reviews[date] += "\n\n" + note
                    else:
                        merged_reviews[date] = note
                db.executemany(
                    "INSERT INTO reviews(review_date, notes) VALUES(?, ?)",
                    merged_reviews.items(),
                )

        db.execute("DROP TABLE IF EXISTS sessions")
        db.execute("DROP TABLE IF EXISTS users")
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Medium',
                category TEXT NOT NULL DEFAULT 'Personal',
                status TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT NOT NULL,
                due_date TEXT NOT NULL,
                completed_at TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                review_date TEXT PRIMARY KEY,
                notes TEXT NOT NULL DEFAULT ''
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS tasks_due_date ON tasks(due_date)")
        db.commit()
        db.execute("PRAGMA foreign_keys=ON")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, *_):
        pass

    def send_json(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        static_path = Path(self.translate_path(self.path)).resolve()
        database_path = DB.resolve()
        if static_path == database_path or (
            static_path.parent == database_path.parent
            and static_path.name.startswith(database_path.name + "-")
        ):
            return self.send_error(404)
        if path == "/api/tasks":
            with connect() as db:
                rows = db.execute("""
                    SELECT * FROM tasks
                    ORDER BY due_date,
                        CASE priority WHEN 'High' THEN 0
                                      WHEN 'Medium' THEN 1 ELSE 2 END,
                        id
                """).fetchall()
            return self.send_json([dict(row) for row in rows])
        if path == "/api/review":
            date = urlparse(self.path).query.removeprefix("date=")
            with connect() as db:
                row = db.execute(
                    "SELECT notes FROM reviews WHERE review_date=?", (date,)
                ).fetchone()
            return self.send_json({"date": date, "notes": row["notes"] if row else ""})
        if path.startswith("/api/"):
            return self.send_json({"error": "Not found"}, 404)
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/tasks":
            data = self.body()
            title = str(data.get("title", "")).strip()[:240]
            due = str(data.get("due_date", ""))
            if not title or len(due) != 10:
                return self.send_json({"error": "Task title and date are required."}, 400)
            priority = data.get("priority", "Medium")
            category = data.get("category", "Personal")
            if priority not in ("High", "Medium", "Low") or category not in (
                "Personal", "College", "Work", "Learning", "Projects", "Other"
            ):
                return self.send_json({"error": "Invalid priority or category."}, 400)
            now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            with connect() as db:
                cursor = db.execute("""
                    INSERT INTO tasks(title, description, priority, category, status,
                                      created_at, due_date)
                    VALUES(?, ?, ?, ?, 'Pending', ?, ?)
                """, (
                    title, str(data.get("description", ""))[:2000],
                    priority, category, now, due,
                ))
                task = db.execute(
                    "SELECT * FROM tasks WHERE id=?", (cursor.lastrowid,)
                ).fetchone()
            return self.send_json(dict(task), 201)
        if path == "/api/review":
            data = self.body()
            date = str(data.get("date", ""))
            notes = str(data.get("notes", ""))[:5000]
            if len(date) != 10:
                return self.send_json({"error": "A valid date is required."}, 400)
            with connect() as db:
                db.execute("""
                    INSERT INTO reviews(review_date, notes) VALUES(?, ?)
                    ON CONFLICT(review_date) DO UPDATE SET notes=excluded.notes
                """, (date, notes))
            return self.send_json({"date": date, "notes": notes})
        return self.send_json({"error": "Not found"}, 404)

    def do_PATCH(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/tasks/"):
            return self.send_json({"error": "Not found"}, 404)
        try:
            task_id = int(path.rsplit("/", 1)[1])
        except ValueError:
            return self.send_json({"error": "Invalid task id."}, 400)
        data = self.body()
        allowed = {"title", "description", "priority", "category", "status", "due_date"}
        changes = {key: data[key] for key in allowed if key in data}
        with connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                return self.send_json({"error": "Task not found."}, 404)
            if "title" in changes:
                changes["title"] = str(changes["title"]).strip()[:240]
            if "description" in changes:
                changes["description"] = str(changes["description"])[:2000]
            if "status" in changes and changes["status"] not in ("Pending", "Completed"):
                return self.send_json({"error": "Invalid status."}, 400)
            if "priority" in changes and changes["priority"] not in ("High", "Medium", "Low"):
                return self.send_json({"error": "Invalid priority."}, 400)
            if "category" in changes and changes["category"] not in (
                "Personal", "College", "Work", "Learning", "Projects", "Other"
            ):
                return self.send_json({"error": "Invalid category."}, 400)
            if "due_date" in changes and len(str(changes["due_date"])) != 10:
                return self.send_json({"error": "Invalid date."}, 400)
            if changes.get("status") == "Completed" and row["status"] != "Completed":
                changes["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            if changes.get("status") == "Pending":
                changes["completed_at"] = None
            if changes:
                db.execute(
                    "UPDATE tasks SET " + ",".join(f"{key}=?" for key in changes) + " WHERE id=?",
                    (*changes.values(), task_id),
                )
            updated = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return self.send_json(dict(updated))

    def do_DELETE(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/tasks/"):
            return self.send_json({"error": "Not found"}, 404)
        try:
            task_id = int(path.rsplit("/", 1)[1])
        except ValueError:
            return self.send_json({"error": "Invalid task id."}, 400)
        with connect() as db:
            cursor = db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        return self.send_json(
            {"ok": True} if cursor.rowcount else {"error": "Task not found."},
            200 if cursor.rowcount else 404,
        )


if __name__ == "__main__":
    initialize()
    print(f"Daily Flow running at http://127.0.0.1:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
