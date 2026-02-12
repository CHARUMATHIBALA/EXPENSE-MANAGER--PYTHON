from flask import Flask, render_template, request, redirect, jsonify, session, flash, url_for
import sqlite3
from datetime import datetime, date, timedelta
import calendar
import bcrypt
from functools import wraps
import os

app = Flask(__name__)
app.secret_key = os.urandom(24)


# -------------------- DATABASE HELPER --------------------

def get_db():
    conn = sqlite3.connect('expenses.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (id),
        UNIQUE(user_id, name)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        type TEXT,
        category_id INTEGER,
        amount REAL,
        date TEXT,
        description TEXT,
        payment_mode TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (id),
        FOREIGN KEY (category_id) REFERENCES categories (id)
    )''')

    # Check if we need to migrate old data (for existing databases)
    c.execute("PRAGMA table_info(transactions)")
    columns = [column[1] for column in c.fetchall()]
    
    # If old category column exists, migrate data
    if 'category' in columns and 'category_id' not in columns:
        # Add new category_id column
        c.execute("ALTER TABLE transactions ADD COLUMN category_id INTEGER")
        
        # Create default categories for each user
        c.execute("SELECT DISTINCT user_id FROM transactions")
        users = c.fetchall()
        
        for user in users:
            user_id = user[0]
            # Create default categories
            default_categories = ['Food', 'Transport', 'Shopping', 'Entertainment', 'Bills', 'Healthcare', 'Other']
            for cat_name in default_categories:
                c.execute("INSERT OR IGNORE INTO categories (user_id, name) VALUES (?, ?)", (user_id, cat_name))
        
        # Map old category names to new category_ids
        c.execute('''UPDATE transactions SET category_id = (
            SELECT c.id FROM categories c 
            WHERE c.user_id = transactions.user_id 
            AND c.name = transactions.category
        ) WHERE category IS NOT NULL''')
        
        # Drop old category column
        c.execute("ALTER TABLE transactions DROP COLUMN category")

    conn.commit()
    conn.close()


# -------------------- LOGIN REQUIRED --------------------

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in first', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


# -------------------- AUTH ROUTES --------------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm = request.form['confirm_password']

        if not username or not email or not password:
            flash("All fields required", "error")
            return render_template("register.html")

        if password != confirm:
            flash("Passwords do not match", "error")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters", "error")
            return render_template("register.html")

        conn = get_db()
        c = conn.cursor()

        c.execute("SELECT id FROM users WHERE username=? OR email=?", (username, email))
        if c.fetchone():
            flash("Username or Email already exists", "error")
            conn.close()
            return render_template("register.html")

        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        c.execute("INSERT INTO users (username,email,password_hash) VALUES (?,?,?)",
                  (username, email, password_hash))

        # Get the new user's ID
        user_id = c.lastrowid

        # Create default categories for the new user
        default_categories = ['Food', 'Transport', 'Shopping', 'Entertainment', 'Bills', 'Healthcare', 'Other', 'Salary', 'Business', 'Investment']
        for cat_name in default_categories:
            c.execute("INSERT INTO categories (user_id, name) VALUES (?, ?)", (user_id, cat_name))

        conn.commit()
        conn.close()

        flash("Registration successful! Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register-modern.html")


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        user = c.fetchone()
        conn.close()

        if user and bcrypt.checkpw(password.encode(), user["password_hash"].encode()):
            session['user_id'] = user["id"]
            session['username'] = user["username"]
            flash("Login successful", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid credentials", "error")

    return render_template("login-modern.html")


@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully", "info")
    return redirect(url_for("login"))


# -------------------- DASHBOARD --------------------

@app.route('/dashboard')
@login_required
def dashboard():
    conn = None
    try:
        conn = get_db()
        c = conn.cursor()

        # Get user's categories
        c.execute("SELECT id, name FROM categories WHERE user_id=? ORDER BY name", (session['user_id'],))
        categories = c.fetchall()

        # Get transactions with category names using JOIN
        c.execute("""SELECT t.id, t.type, t.amount, t.date, t.description, 
                         t.payment_mode, c.name as category_name
                  FROM transactions t
                  LEFT JOIN categories c ON t.category_id = c.id
                  WHERE t.user_id=? 
                  ORDER BY t.date DESC""",
              (session['user_id'],))
        data = c.fetchall()

        formatted_data = []
        for row in data:
            row_dict = dict(row)
            if row_dict["date"]:
                try:
                    date_obj = datetime.strptime(row_dict["date"], "%Y-%m-%d")
                    row_dict["date"] = date_obj.strftime("%d-%m-%Y")
                except:
                    row_dict["date"] = "-"
            else:
                row_dict["date"] = "-"
            formatted_data.append(row_dict)

        # Get dashboard data (unfiltered for current user)
        dashboard_data = get_dashboard_data()
        years = get_available_years()

        return render_template("fintech-index.html", 
                               data=formatted_data, 
                               dashboard=dashboard_data, 
                               years=years,
                               categories=categories)
    except Exception as e:
        flash(f"Error loading dashboard: {str(e)}", "error")
        return render_template("fintech-index.html", 
                               data=[], 
                               dashboard={}, 
                               years=[],
                               categories=[])
    finally:
        if conn:
            conn.close()


# -------------------- DASHBOARD ANALYTICS --------------------

def get_available_years():
    conn = None
    try:
        conn = get_db()
        c = conn.cursor()

        c.execute("SELECT DISTINCT strftime('%Y', date) as year FROM transactions WHERE user_id=? ORDER BY year DESC",
                  (session['user_id'],))
        years = [row["year"] for row in c.fetchall()]
        return years
    except Exception as e:
        print(f"Error getting available years: {e}")
        return []
    finally:
        if conn:
            conn.close()


def get_dashboard_data():
    conn = None
    try:
        conn = get_db()
        c = conn.cursor()

        user_id = session['user_id']
        today = date.today().strftime('%Y-%m-%d')
        current_month = date.today().strftime('%Y-%m')

        c.execute("SELECT SUM(amount) as total FROM transactions WHERE type='Expense' AND user_id=?",
                  (user_id,))
        total_expenses = c.fetchone()["total"] or 0

        c.execute("SELECT SUM(amount) as total FROM transactions WHERE type='Income' AND user_id=?",
                  (user_id,))
        total_income = c.fetchone()["total"] or 0

        balance = total_income - total_expenses

        c.execute("SELECT SUM(amount) as total FROM transactions WHERE type='Expense' AND user_id=? AND date LIKE ?",
                  (user_id, f"{current_month}%"))
        monthly_total = c.fetchone()["total"] or 0

        c.execute("SELECT SUM(amount) as total FROM transactions WHERE type='Expense' AND user_id=? AND date=?",
                  (user_id, today))
        today_expense = c.fetchone()["total"] or 0

        c.execute("""SELECT c.name, SUM(t.amount) as total
                     FROM transactions t
                     JOIN categories c ON t.category_id = c.id
                     WHERE t.type='Expense' AND t.user_id=?
                     GROUP BY c.id, c.name
                     ORDER BY total DESC""",
                  (user_id,))
        category_summary = c.fetchall()

        category_names = [row["name"] for row in category_summary]
        category_amounts = [row["total"] for row in category_summary]

        return {
            "total_expenses": total_expenses,
            "total_income": total_income,
            "balance": balance,
            "monthly_total": monthly_total,
            "today_expense": today_expense,
            "category_names": category_names,
            "category_amounts": category_amounts,
            "highest_category": category_summary[0] if category_summary else ("None", 0)
        }
    except Exception as e:
        print(f"Error getting dashboard data: {e}")
        return {
            "total_expenses": 0,
            "total_income": 0,
            "balance": 0,
            "monthly_total": 0,
            "today_expense": 0,
            "category_names": [],
            "category_amounts": [],
            "highest_category": ("None", 0)
        }
    finally:
        if conn:
            conn.close()


# -------------------- ADD / EDIT / DELETE --------------------

@app.route('/add', methods=['POST'])
@login_required
def add():
    conn = None
    try:
        # Validate amount
        try:
            amount = float(request.form['amount'])
        except:
            flash("Invalid amount", "error")
            return redirect(url_for('dashboard'))

        # Validate category
        category_id = request.form.get('category_id')
        if not category_id:
            flash("Please select a category", "error")
            return redirect(url_for('dashboard'))

        # Get other form data
        transaction_type = request.form.get('type')
        transaction_date = request.form.get('date')
        description = request.form.get('description', '')
        payment_mode = request.form.get('payment_mode', '')

        # Validate required fields
        if not transaction_type or not transaction_date:
            flash("Type and date are required", "error")
            return redirect(url_for('dashboard'))

        conn = get_db()
        c = conn.cursor()

        # Verify category belongs to user
        c.execute("SELECT user_id FROM categories WHERE id=?", (category_id,))
        category = c.fetchone()
        
        if not category or category['user_id'] != session['user_id']:
            flash("Invalid category", "error")
            return redirect(url_for('dashboard'))

        # Insert transaction
        c.execute("""INSERT INTO transactions
                     (type, category_id, amount, date, description, payment_mode, user_id)
                     VALUES (?, ?, ?, ?, ?, ?, ?)""",
                  (transaction_type,
                   category_id,
                   amount,
                   transaction_date,
                   description,
                   payment_mode,
                   session['user_id']))

        conn.commit()
        flash("Transaction added successfully", "success")
        return redirect(url_for('dashboard'))

    except Exception as e:
        print(f"Error adding transaction: {e}")
        flash("Error adding transaction. Please try again.", "error")
        return redirect(url_for('dashboard'))
    finally:
        if conn:
            conn.close()


@app.route('/delete/<int:id>')
@login_required
def delete(id):
    conn = None
    try:
        conn = get_db()
        c = conn.cursor()
        c.execute("DELETE FROM transactions WHERE id=? AND user_id=?",
                  (id, session['user_id']))
        conn.commit()
        flash("Transaction deleted successfully", "success")
    except Exception as e:
        print(f"Error deleting transaction: {e}")
        flash("Error deleting transaction", "error")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('dashboard'))


# -------------------- CHART --------------------

@app.route('/chart')
@login_required
def chart():
    conn = None
    try:
        conn = get_db()
        c = conn.cursor()

        c.execute("""SELECT c.name, SUM(t.amount) as total
                     FROM transactions t
                     JOIN categories c ON t.category_id = c.id
                     WHERE t.type='Expense' AND t.user_id=?
                     GROUP BY c.id, c.name
                     ORDER BY total DESC""",
                  (session['user_id'],))

        data = c.fetchall()
        
        categories = [row["name"] for row in data]
        amounts = [row["total"] for row in data]
        total = sum(amounts)

        return render_template("chart.html",
                               categories=categories,
                               amounts=amounts,
                               total=total)
    except Exception as e:
        flash(f"Error loading chart data: {str(e)}", "error")
        return redirect(url_for('dashboard'))
    finally:
        if conn:
            conn.close()


# -------------------- CATEGORY MANAGEMENT --------------------

@app.route('/categories')
@login_required
def manage_categories():
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM categories WHERE user_id=? ORDER BY name", (session['user_id'],))
    categories = c.fetchall()
    
    conn.close()
    
    return render_template("categories.html", categories=categories)

@app.route('/add_category', methods=['POST'])
@login_required
def add_category():
    name = request.form.get('name', '').strip()
    
    if not name:
        flash('Category name is required', 'error')
        return redirect(url_for('manage_categories'))
    
    conn = get_db()
    c = conn.cursor()
    
    try:
        c.execute("INSERT INTO categories (user_id, name) VALUES (?, ?)", 
                 (session['user_id'], name))
        conn.commit()
        flash('Category added successfully', 'success')
    except sqlite3.IntegrityError:
        flash('Category already exists', 'warning')
    finally:
        conn.close()
    
    return redirect(url_for('manage_categories'))

@app.route('/edit_category', methods=['POST'])
@login_required
def edit_category():
    category_id = request.form.get('category_id')
    name = request.form.get('name', '').strip()
    
    if not category_id or not name:
        flash('Invalid request', 'error')
        return redirect(url_for('manage_categories'))
    
    conn = get_db()
    c = conn.cursor()
    
    # Verify category belongs to user
    c.execute("SELECT user_id FROM categories WHERE id=?", (category_id,))
    category = c.fetchone()
    
    if not category or category['user_id'] != session['user_id']:
        flash('Category not found', 'error')
        conn.close()
        return redirect(url_for('manage_categories'))
    
    try:
        c.execute("UPDATE categories SET name=? WHERE id=?", (name, category_id))
        conn.commit()
        flash('Category updated successfully', 'success')
    except sqlite3.IntegrityError:
        flash('Category name already exists', 'warning')
    finally:
        conn.close()
    
    return redirect(url_for('manage_categories'))

@app.route('/delete_category', methods=['POST'])
@login_required
def delete_category():
    category_id = request.form.get('category_id')
    
    if not category_id:
        flash('Invalid request', 'error')
        return redirect(url_for('manage_categories'))
    
    conn = get_db()
    c = conn.cursor()
    
    # Verify category belongs to user
    c.execute("SELECT user_id FROM categories WHERE id=?", (category_id,))
    category = c.fetchone()
    
    if not category or category['user_id'] != session['user_id']:
        flash('Category not found', 'error')
        conn.close()
        return redirect(url_for('manage_categories'))
    
    # Check if category has transactions
    c.execute("SELECT COUNT(*) as count FROM transactions WHERE category_id=?", (category_id,))
    count = c.fetchone()['count']
    
    if count > 0:
        flash(f'Cannot delete category - it has {count} transactions', 'warning')
    else:
        c.execute("DELETE FROM categories WHERE id=?", (category_id,))
        conn.commit()
        flash('Category deleted successfully', 'success')
    
    conn.close()
    return redirect(url_for('manage_categories'))

@app.route('/get_categories')
@login_required
def get_categories():
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT id, name FROM categories WHERE user_id=? ORDER BY name", (session['user_id'],))
    categories = c.fetchall()
    
    conn.close()
    
    return jsonify([{'id': cat['id'], 'name': cat['name']} for cat in categories])


# -------------------- MAIN --------------------

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
