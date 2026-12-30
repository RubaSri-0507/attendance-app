import os, sqlite3
from datetime import date
from flask import Flask, g, redirect, render_template, request, url_for

app = Flask(__name__)
DB = os.environ.get("DB_PATH", "data/attendance.db")
os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)

with sqlite3.connect(DB) as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, name TEXT NOT NULL, roll TEXT);
    CREATE TABLE IF NOT EXISTS attendance(
      person_id INTEGER, day TEXT, status TEXT, PRIMARY KEY(person_id, day));
    """)
    if "roll" not in [r[1] for r in c.execute("PRAGMA table_info(people)")]:
        c.execute("ALTER TABLE people ADD COLUMN roll TEXT")  # upgrade old data
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS roll_u ON people(roll) WHERE roll<>''")

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=10)
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.pop("db").close()

def valid_day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return date.today().isoformat()

def back(**extra):
    return redirect(url_for("index", day=valid_day(request.form.get("day")), **extra))

def write(sql, args):
    """Run one change; report a repeated name or roll number."""
    try:
        db().execute(sql, args)
        db().commit()
    except sqlite3.IntegrityError:
        return back(error="That name or roll number is already in use.")
    return back()

@app.get("/")
def index():
    day = valid_day(request.args.get("day"))
    rows = db().execute(
        """SELECT p.id, COALESCE(p.roll,''), p.name, a.status,
             (SELECT COUNT(*) FROM attendance WHERE person_id=p.id AND status='Present'),
             (SELECT COUNT(*) FROM attendance WHERE person_id=p.id)
           FROM people p LEFT JOIN attendance a ON a.person_id=p.id AND a.day=?
           ORDER BY p.roll, p.name""", (day,)).fetchall()
    chart = db().execute(
        """SELECT day, SUM(status='Present'), COUNT(*) FROM attendance
           GROUP BY day ORDER BY day DESC LIMIT 7""").fetchall()[::-1]
    return render_template("index.html", rows=rows, day=day, chart=chart,
                           error=request.args.get("error"))

@app.post("/add")
def add():
    name, roll = (request.form.get(k, "").strip() for k in ("name", "roll"))
    if not name:
        return back()
    return write("INSERT INTO people(name, roll) VALUES(?,?)", (name, roll))

@app.post("/edit/<int:pid>")
def edit(pid):
    name, roll = (request.form.get(k, "").strip() for k in ("name", "roll"))
    if not name:
        return back()
    return write("UPDATE people SET name=?, roll=? WHERE id=?", (name, roll, pid))

@app.post("/delete/<int:pid>")
def delete(pid):
    db().execute("DELETE FROM attendance WHERE person_id=?", (pid,))
    return write("DELETE FROM people WHERE id=?", (pid,))

@app.post("/mark")
def mark():
    day = valid_day(request.form.get("day"))
    for key, status in request.form.items():
        if key.startswith("s_") and status in ("Present", "Absent"):
            db().execute("INSERT OR REPLACE INTO attendance VALUES(?,?,?)",
                         (int(key[2:]), day, status))
    db().commit()
    return back()

@app.get("/health")
def health():
    return {"status": "ok"}
