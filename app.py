import os
import sqlite3
from flask import Flask, render_template, request, redirect, session, flash, send_file
from flask_bcrypt import Bcrypt
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "secretkey")

bcrypt = Bcrypt(app)

# Database Connection (SQLite)
def get_db():
    conn = sqlite3.connect("expense_tracker.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT NOT NULL,
                password TEXT NOT NULL,
                income REAL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                date TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)
        db.commit()

init_db()

@app.route('/')
def home():
    if 'user_id' in session:
        return redirect('/dashboard')
    return redirect('/login')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']

        hashed = bcrypt.generate_password_hash(password).decode('utf-8')

        try:
            with get_db() as db:
                db.execute(
                    "INSERT INTO users (username, email, password) VALUES (?, ?, ?)",
                    (username, email, hashed)
                )
                db.commit()
            flash("Account created successfully")
            return redirect('/login')
        except sqlite3.IntegrityError:
            flash("Username already exists")

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].lower()
        password = request.form['password']

        with get_db() as db:
            user = db.execute(
                "SELECT * FROM users WHERE LOWER(username)=? OR LOWER(email)=?",
                (username, username)
            ).fetchone()

        if not user:
            flash("User not found")
            return redirect('/login')

        if not bcrypt.check_password_hash(user['password'], password):
            flash("Invalid password")
            return redirect('/login')

        session['user_id'] = user['id']
        session['username'] = user['username']

        return redirect('/dashboard')

    return render_template('login.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect('/login')

    month = request.args.get('month', '').strip()

    with get_db() as db:
        user_data = db.execute(
            "SELECT income FROM users WHERE id=?",
            (session['user_id'],)
        ).fetchone()
        monthly_income = float(user_data['income'] or 0)

        if month:
            expenses = db.execute(
                "SELECT * FROM expenses WHERE user_id=? AND strftime('%Y-%m', date)=? ORDER BY date DESC",
                (session['user_id'], month)
            ).fetchall()
            total_row = db.execute(
                "SELECT IFNULL(SUM(amount), 0) AS total FROM expenses WHERE user_id=? AND strftime('%Y-%m', date)=?",
                (session['user_id'], month)
            ).fetchone()
        else:
            expenses = db.execute(
                "SELECT * FROM expenses WHERE user_id=? ORDER BY date DESC",
                (session['user_id'],)
            ).fetchall()
            total_row = db.execute(
                "SELECT IFNULL(SUM(amount), 0) AS total FROM expenses WHERE user_id=?",
                (session['user_id'],)
            ).fetchone()

    total_expense = float(total_row['total'])
    balance = monthly_income - total_expense

    return render_template(
        'dashboard.html',
        expenses=expenses,
        total_expense=total_expense,
        monthly_income=monthly_income,
        balance=balance,
        selected_month=month if month else None
    )

@app.route('/add_expense', methods=['POST'])
def add_expense():
    if 'user_id' not in session:
        return redirect('/login')

    action = request.form.get('action')

    with get_db() as db:
        if action == "income":
            income = request.form.get('monthly_income')
            db.execute(
                "UPDATE users SET income=? WHERE id=?",
                (income, session['user_id'])
            )
            db.commit()
            flash("Income updated")
            return redirect('/dashboard')

        if action == "add":
            title = request.form.get('title')
            amount = request.form.get('amount')
            category = request.form.get('category')
            date = request.form.get('date')

            db.execute(
                "INSERT INTO expenses (user_id, title, amount, category, date) VALUES (?, ?, ?, ?, ?)",
                (session['user_id'], title, amount, category, date)
            )
            db.commit()
            flash("Expense added")
            return redirect('/dashboard')

    return redirect('/dashboard')

@app.route('/delete/<int:id>')
def delete_expense(id):
    if 'user_id' not in session:
        return redirect('/login')

    with get_db() as db:
        db.execute(
            "DELETE FROM expenses WHERE id=? AND user_id=?",
            (id, session['user_id'])
        )
        db.commit()
    return redirect('/dashboard')

@app.route('/edit/<int:id>', methods=['GET', 'POST'])
def edit_expense(id):
    if 'user_id' not in session:
        return redirect('/login')

    with get_db() as db:
        if request.method == 'POST':
            title = request.form['title']
            amount = request.form['amount']
            category = request.form['category']
            date = request.form['date']

            db.execute(
                "UPDATE expenses SET title=?, amount=?, category=?, date=? WHERE id=? AND user_id=?",
                (title, amount, category, date, id, session['user_id'])
            )
            db.commit()
            return redirect('/dashboard')

        expense = db.execute(
            "SELECT * FROM expenses WHERE id=? AND user_id=?",
            (id, session['user_id'])
        ).fetchone()

    return render_template('edit.html', expense=expense)

@app.route('/download_pdf')
def download_pdf():
    if 'user_id' not in session:
        return redirect('/login')

    month = request.args.get('month', '').strip()

    with get_db() as db:
        if month:
            expenses = db.execute(
                "SELECT * FROM expenses WHERE user_id=? AND strftime('%Y-%m', date)=? ORDER BY date DESC",
                (session['user_id'], month)
            ).fetchall()
            title = f"Expense Report - {month}"
        else:
            expenses = db.execute(
                "SELECT * FROM expenses WHERE user_id=? ORDER BY date DESC",
                (session['user_id'],)
            ).fetchall()
            title = "Expense Report - All Expenses"

    file_path = "report.pdf"
    doc = SimpleDocTemplate(file_path, pagesize=letter)

    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph(title, styles['Title']))
    elements.append(Spacer(1, 10))

    if expenses:
        data = [["Title", "Amount", "Category", "Date"]]

        total = 0
        for e in expenses:
            data.append([
                e['title'],
                f"- ₹{int(e['amount'])}",
                e['category'],
                str(e['date'])
            ])
            total += e['amount']

        table = Table(data)

        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))

        elements.append(table)
        elements.append(Spacer(1, 15))
        elements.append(Paragraph(f"<b>Total Amount: ₹{int(total)}</b>", styles['Normal']))
    else:
        elements.append(Paragraph("No expenses found for this period.", styles['Normal']))

    doc.build(elements)

    return send_file(file_path, as_attachment=True)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
