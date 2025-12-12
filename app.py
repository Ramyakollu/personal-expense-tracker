from flask import Flask, render_template, request, redirect, session, url_for
import sqlite3
from collections import defaultdict
from datetime import datetime

app = Flask(__name__)
app.secret_key = "expense_tracker_key"

def get_db():
    return sqlite3.connect("database.db")

def create_tables():
    db = get_db()
    cur = db.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, title TEXT, category TEXT, amount REAL, date TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS budgets (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, category TEXT, amount REAL)""")
    db.commit()
    db.close()

create_tables()

# --- HELPER: Fetch Common Data ---
def get_user_data(user_id):
    db = get_db()
    cur = db.cursor()
    cur.execute("SELECT id, title, category, amount, date FROM expenses WHERE user_id=? ORDER BY date DESC", (user_id,))
    expenses = cur.fetchall()
    cur.execute("SELECT category, amount FROM budgets WHERE user_id=?", (user_id,))
    budgets = {row[0]: row[1] for row in cur.fetchall()}
    db.close()
    return expenses, budgets

@app.route("/", methods=["GET", "POST"])
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        cur = db.cursor()
        cur.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
        db.commit()
        db.close()
        return redirect("/login")
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        cur = db.cursor()
        cur.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password))
        user = cur.fetchone()
        db.close()
        if user:
            session["user_id"] = user[0]
            return redirect("/dashboard")
        else:
            return "Invalid Login"
    return render_template("login.html")

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user_id" not in session: return redirect("/login")
    user_id = session["user_id"]

    if request.method == "POST":
        db = get_db()
        db.execute("INSERT INTO expenses (user_id, title, category, amount, date) VALUES (?, ?, ?, ?, ?)", 
                    (user_id, request.form["title"], request.form["category"], float(request.form["amount"]), request.form["date"]))
        db.commit()
        db.close()

    expenses, budgets = get_user_data(user_id)

    cat_spent = defaultdict(float)
    total_spent = 0
    monthly = defaultdict(float)
    daily = defaultdict(float)
    
    today = datetime.now()
    current_year = today.year
    current_week = today.isocalendar()[1]
    
    current_week_spent = 0
    past_weeks_total = 0
    unique_past_weeks = set()

    for exp in expenses:
        cat_spent[exp[2]] += exp[3]
        total_spent += exp[3]
        monthly[exp[4][:7]] += exp[3]
        daily[exp[4]] += exp[3]
        
        try:
            exp_date = datetime.strptime(exp[4], '%Y-%m-%d')
            if exp_date.year == current_year:
                exp_week = exp_date.isocalendar()[1]
                if exp_week == current_week:
                    current_week_spent += exp[3]
                elif exp_week < current_week:
                    past_weeks_total += exp[3]
                    unique_past_weeks.add(exp_week)
        except ValueError:
            pass

    avg_weekly_spent = 0
    if unique_past_weeks:
        avg_weekly_spent = past_weeks_total / len(unique_past_weeks)

    alerts = []
    total_b = budgets.get("TOTAL", 0)
    if total_b > 0:
        pct = (total_spent / total_b) * 100
        if pct > 100: 
            alerts.append({"type": "critical", "msg": f"🚨 <b>Total Limit Exceeded!</b> Spent ₹{total_spent} / ₹{total_b}"})
        elif pct >= 80: 
            alerts.append({"type": "warning", "msg": f"⚠️ <b>Total Budget:</b> 80% Used."})

    if avg_weekly_spent > 0 and current_week_spent > avg_weekly_spent:
        diff = int(current_week_spent - avg_weekly_spent)
        alerts.append({"type": "info", "msg": f"📈 <b>High Spending:</b> This week is ₹{diff} above avg."})

    for cat, b_amt in budgets.items():
        if cat == "TOTAL": continue 
        spent = cat_spent[cat]
        if b_amt > 0:
            pct = (spent / b_amt) * 100
            if pct > 100:
                alerts.append({"type": "critical", "msg": f"🚨 <b>{cat} Limit Exceeded!</b>"})
            elif pct >= 80:
                alerts.append({"type": "warning", "msg": f"⚠️ <b>{cat}:</b> 80% of budget used."})

    return render_template(
        "dashboard.html",
        active_page='dashboard',
        expenses=expenses[:5],
        total_spent=total_spent,
        alerts=alerts,
        current_week_spent=current_week_spent,
        pie_labels=list(cat_spent.keys()), pie_values=list(cat_spent.values()),
        bar_labels=sorted(monthly.keys()), bar_values=[monthly[k] for k in sorted(monthly.keys())],
        line_labels=sorted(daily.keys()), line_values=[daily[k] for k in sorted(daily.keys())]
    )

@app.route("/expenses")
def expenses_page():
    if "user_id" not in session: return redirect("/login")
    user_id = session["user_id"]

    category = request.args.get('category')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    min_amount = request.args.get('min_amount')
    max_amount = request.args.get('max_amount')

    query = "SELECT id, title, category, amount, date FROM expenses WHERE user_id=?"
    params = [user_id]

    if category:
        query += " AND category = ?"
        params.append(category)
    if start_date:
        query += " AND date >= ?"
        params.append(start_date)
    if end_date:
        query += " AND date <= ?"
        params.append(end_date)
    if min_amount:
        query += " AND amount >= ?"
        params.append(float(min_amount))
    if max_amount:
        query += " AND amount <= ?"
        params.append(float(max_amount))

    query += " ORDER BY date DESC"

    db = get_db()
    cur = db.cursor()
    cur.execute(query, params)
    expenses = cur.fetchall()
    db.close()

    return render_template("expenses.html", active_page='expenses', expenses=expenses)

@app.route("/budget", methods=["GET", "POST"])
def budget_page():
    if "user_id" not in session: return redirect("/login")
    user_id = session["user_id"]

    if request.method == "POST":
        b_cat = request.form["budget_category"]
        b_amt = float(request.form["budget_amount"])
        db = get_db()
        cur = db.cursor()
        cur.execute("SELECT id FROM budgets WHERE user_id=? AND category=?", (user_id, b_cat))
        existing = cur.fetchone()
        if existing: cur.execute("UPDATE budgets SET amount=? WHERE id=?", (b_amt, existing[0]))
        else: cur.execute("INSERT INTO budgets (user_id, category, amount) VALUES (?, ?, ?)", (user_id, b_cat, b_amt))
        db.commit()
        db.close()

    expenses, budgets = get_user_data(user_id)
    cat_spent = defaultdict(float)
    total_spent = 0
    for exp in expenses:
        cat_spent[exp[2]] += exp[3]
        total_spent += exp[3]

    budget_status = []
    alerts = []
    
    total_b = budgets.get("TOTAL", 0)
    if total_b > 0:
        pct = (total_spent / total_b) * 100
        budget_status.append({"name": "Total Monthly", "spent": total_spent, "budget": total_b, "percent": min(pct, 100)})
        if pct > 100: alerts.append(f"🚨 <b>Total Limit Exceeded!</b>")
        elif pct >= 80: alerts.append(f"⚠️ <b>80% Used:</b> Watch your spending.")

    for cat, b_amt in budgets.items():
        if cat == "TOTAL": continue
        spent = cat_spent[cat]
        pct = (spent / b_amt) * 100
        budget_status.append({"name": cat, "spent": spent, "budget": b_amt, "percent": min(pct, 100)})
        if pct > 100: alerts.append(f"🚨 <b>{cat} Exceeded!</b>")

    return render_template("budget.html", active_page='budget', budget_status=budget_status, alerts=alerts)

@app.route("/delete_expense/<int:id>")
def delete_expense(id):
    if "user_id" not in session: return redirect("/login")
    db = get_db()
    db.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (id, session["user_id"]))
    db.commit()
    return redirect(request.referrer or "/dashboard")

@app.route("/edit_expense/<int:id>", methods=["POST"])
def edit_expense(id):
    if "user_id" not in session: return redirect("/login")
    db = get_db()
    db.execute("UPDATE expenses SET title=?, category=?, amount=?, date=? WHERE id=? AND user_id=?", 
               (request.form["title"], request.form["category"], request.form["amount"], request.form["date"], id, session["user_id"]))
    db.commit()
    return redirect(request.referrer or "/dashboard")

@app.route("/logout")
def logout():
    session.clear()
    # Redirect to login with a flag so we can show the toast
    return redirect(url_for('login', logged_out='true'))

if __name__ == "__main__":
    app.run(debug=True)