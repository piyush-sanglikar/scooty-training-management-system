from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3, os
from datetime import date

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "scooty_training.db")
app = Flask(__name__)
SECRET_KEY = os.environ.get("SECRET_KEY")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

if not SECRET_KEY or not ADMIN_PASSWORD:
    raise RuntimeError("Missing environment variables")

app.secret_key = SECRET_KEY

ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            joining_date TEXT NOT NULL,
            total_fee REAL NOT NULL DEFAULT 0,
            license_status TEXT NOT NULL DEFAULT 'No',
            aadhaar_note TEXT,
            pan_note TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            amount REAL NOT NULL CHECK(amount > 0),
            method TEXT NOT NULL DEFAULT 'Cash',
            paid_on TEXT NOT NULL,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            training_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Present',
            UNIQUE(customer_id, training_date)
        );
        """)

def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if check_password_hash(ADMIN_PASSWORD_HASH, request.form.get("password", "")):
            session["logged_in"] = True
            return redirect(url_for("dashboard"))
        flash("Incorrect password.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required
def dashboard():
    with db() as con:
        customers = con.execute("""
          SELECT c.*, COALESCE(SUM(p.amount),0) AS paid,
          (c.total_fee-COALESCE(SUM(p.amount),0)) AS balance,
          (SELECT COUNT(*) FROM attendance a WHERE a.customer_id=c.id AND a.status='Present') AS days_done
          FROM customers c LEFT JOIN payments p ON p.customer_id=c.id
          GROUP BY c.id ORDER BY c.id DESC
        """).fetchall()
        totals = con.execute("""
          SELECT COUNT(*) AS count, COALESCE(SUM(total_fee),0) AS fees
          FROM customers
        """).fetchone()
        collected = con.execute("SELECT COALESCE(SUM(amount),0) FROM payments").fetchone()[0]
        pending = sum(max(0, float(c["balance"])) for c in customers)
        active = sum(1 for c in customers if c["days_done"] < 15)
    return render_template("dashboard.html", customers=customers, count=totals["count"],
        collected=collected, pending=pending, active=active)

@app.route("/customers")
@login_required
def customer_list():
    q = request.args.get("q", "").strip()
    with db() as con:
        rows = con.execute("""
          SELECT c.*, COALESCE(SUM(p.amount),0) AS paid,
          c.total_fee-COALESCE(SUM(p.amount),0) AS balance,
          (SELECT COUNT(*) FROM attendance a WHERE a.customer_id=c.id AND a.status='Present') AS days_done
          FROM customers c LEFT JOIN payments p ON p.customer_id=c.id
          WHERE c.name LIKE ? OR c.phone LIKE ?
          GROUP BY c.id ORDER BY c.id DESC
        """, (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("customers.html", customers=rows, q=q)

@app.route("/customer/add", methods=["GET", "POST"])
@login_required
def add_customer():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            total_fee = float(request.form.get("total_fee", "0"))
            if not name or total_fee < 0: raise ValueError()
        except ValueError:
            flash("Enter a customer name and a valid fee.")
            return render_template("customer_form.html", customer=None)
        with db() as con:
            con.execute("""INSERT INTO customers
              (name, phone, joining_date, total_fee, license_status, aadhaar_note, pan_note, notes)
              VALUES (?,?,?,?,?,?,?,?)""",
              (name, request.form.get("phone","").strip(),
               request.form.get("joining_date") or date.today().isoformat(),
               total_fee, request.form.get("license_status","No"),
               request.form.get("aadhaar_note","").strip(),
               request.form.get("pan_note","").strip(),
               request.form.get("notes","").strip()))
            cid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
        flash("Customer added successfully.")
        return redirect(url_for("customer_detail", cid=cid))
    return render_template("customer_form.html", customer=None)

@app.route("/customer/<int:cid>")
@login_required
def customer_detail(cid):
    with db() as con:
        c = con.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        if not c: return "Customer not found", 404
        payments = con.execute("SELECT * FROM payments WHERE customer_id=? ORDER BY paid_on DESC, id DESC", (cid,)).fetchall()
        attendance = con.execute("SELECT * FROM attendance WHERE customer_id=? ORDER BY training_date DESC", (cid,)).fetchall()
        paid = con.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE customer_id=?", (cid,)).fetchone()[0]
    return render_template("customer_detail.html", c=c, payments=payments, attendance=attendance,
                           paid=paid, balance=float(c["total_fee"])-float(paid))

@app.route("/customer/<int:cid>/payment", methods=["POST"])
@login_required
def add_payment(cid):
    try:
        amount = float(request.form.get("amount", "0"))
        if amount <= 0: raise ValueError()
    except ValueError:
        flash("Payment must be greater than zero.")
        return redirect(url_for("customer_detail", cid=cid))
    with db() as con:
        c = con.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        paid = con.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE customer_id=?", (cid,)).fetchone()[0]
        if not c: return "Customer not found", 404
        if amount > float(c["total_fee"])-float(paid) + 0.0001:
            flash("Payment is higher than the remaining balance.")
            return redirect(url_for("customer_detail", cid=cid))
        con.execute("INSERT INTO payments(customer_id,amount,method,paid_on,note) VALUES(?,?,?,?,?)",
          (cid, amount, request.form.get("method","Cash"), request.form.get("paid_on") or date.today().isoformat(),
           request.form.get("note","").strip()))
    flash("Payment recorded.")
    return redirect(url_for("customer_detail", cid=cid))

@app.route("/customer/<int:cid>/attendance", methods=["POST"])
@login_required
def mark_attendance(cid):
    training_date = request.form.get("training_date") or date.today().isoformat()
    status = request.form.get("status", "Present")
    if status not in ("Present", "Absent"): status = "Present"
    with db() as con:
        con.execute("""INSERT INTO attendance(customer_id,training_date,status) VALUES(?,?,?)
          ON CONFLICT(customer_id,training_date) DO UPDATE SET status=excluded.status""",
          (cid, training_date, status))
    flash("Training attendance saved.")
    return redirect(url_for("customer_detail", cid=cid))

@app.route("/customer/<int:cid>/delete", methods=["POST"])
@login_required
def delete_customer(cid):
    with db() as con:
        con.execute("DELETE FROM customers WHERE id=?", (cid,))
    flash("Customer and related records deleted.")
    return redirect(url_for("customer_list"))

@app.route("/export")
@login_required
def export_csv():
    import csv, io
    from flask import Response
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Customer ID","Name","Phone","Joining Date","Total Fee","Paid","Balance","License"])
    with db() as con:
        rows = con.execute("""
          SELECT c.id,c.name,c.phone,c.joining_date,c.total_fee,
          COALESCE(SUM(p.amount),0),c.total_fee-COALESCE(SUM(p.amount),0),c.license_status
          FROM customers c LEFT JOIN payments p ON p.customer_id=c.id GROUP BY c.id
        """).fetchall()
        writer.writerows([list(r) for r in rows])
    return Response("\\ufeff"+out.getvalue(), mimetype="text/csv",
                     headers={"Content-Disposition":"attachment; filename=customers.csv"})

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
