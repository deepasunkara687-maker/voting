from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os

app = Flask(__name__)
app.secret_key = 'replace-this-with-a-real-secret-key'  # change before deploying

DB_PATH = os.path.join(os.path.dirname(__file__), 'voting.db')

CANDIDATES = [
    {'id': 'YCP', 'label': 'YCP', 'image': 'ycp.png'},
    {'id': 'Janasena', 'label': 'Janasena', 'image': 'janasena.png'},
    {'id': 'TDP', 'label': 'TDP', 'image': 'tdp.png'},
]
CANDIDATE_IDS = [c['id'] for c in CANDIDATES]

ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'admin'


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            aadhar TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            age INTEGER NOT NULL,
            has_voted INTEGER DEFAULT 0
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS votes (
            candidate TEXT PRIMARY KEY,
            count INTEGER DEFAULT 0
        )
    ''')
    for cand in CANDIDATE_IDS:
        c.execute('INSERT OR IGNORE INTO votes (candidate, count) VALUES (?, 0)', (cand,))
    conn.commit()
    conn.close()


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        aadhar = request.form.get('aadhar', '').strip()
        password = request.form.get('password', '')
        name = request.form.get('name', '').strip()
        address = request.form.get('address', '').strip()
        age = request.form.get('age', '').strip()

        if not (aadhar.isdigit() and len(aadhar) == 12):
            flash('Aadhaar number must be exactly 12 digits.')
            return redirect(url_for('register'))
        if not password or len(password) < 6:
            flash('Password must be at least 6 characters long.')
            return redirect(url_for('register'))
        if not name:
            flash('Name is required.')
            return redirect(url_for('register'))
        if not address:
            flash('Address is required.')
            return redirect(url_for('register'))
        if not age.isdigit() or int(age) < 18:
            flash('You must be 18 years or older to register as a voter.')
            return redirect(url_for('register'))

        conn = get_db()
        existing = conn.execute('SELECT * FROM users WHERE aadhar = ?', (aadhar,)).fetchone()
        if existing:
            flash('This Aadhaar number is already registered. Please login instead.')
            conn.close()
            return redirect(url_for('register'))

        password_hash = generate_password_hash(password)
        conn.execute(
            'INSERT INTO users (aadhar, password_hash, name, address, age, has_voted) '
            'VALUES (?, ?, ?, ?, ?, 0)',
            (aadhar, password_hash, name, address, int(age))
        )
        conn.commit()
        conn.close()
        flash('Registration successful! Please login to cast your vote.')
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        aadhar = request.form.get('aadhar', '').strip()
        password = request.form.get('password', '')

        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE aadhar = ?', (aadhar,)).fetchone()
        conn.close()

        if user is None or not check_password_hash(user['password_hash'], password):
            flash('Invalid Aadhaar number or password.')
            return redirect(url_for('login'))

        if user['has_voted']:
            flash('You have already cast your vote. Each voter may vote only once.')
            return redirect(url_for('login'))

        session['aadhar'] = user['aadhar']
        session['name'] = user['name']
        return redirect(url_for('vote'))

    return render_template('login.html')


@app.route('/vote', methods=['GET', 'POST'])
def vote():
    if 'aadhar' not in session:
        flash('Please login to vote.')
        return redirect(url_for('login'))

    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE aadhar = ?', (session['aadhar'],)).fetchone()

    if user is None:
        session.clear()
        conn.close()
        flash('Session expired. Please login again.')
        return redirect(url_for('login'))

    if user['has_voted']:
        conn.close()
        session.clear()
        flash('You have already voted.')
        return redirect(url_for('login'))

    if request.method == 'POST':
        candidate = request.form.get('candidate')
        if candidate not in CANDIDATE_IDS:
            flash('Please select a candidate before clicking Vote.')
            conn.close()
            return redirect(url_for('vote'))

        conn.execute('UPDATE votes SET count = count + 1 WHERE candidate = ?', (candidate,))
        conn.execute('UPDATE users SET has_voted = 1 WHERE aadhar = ?', (session['aadhar'],))
        conn.commit()
        conn.close()
        session.clear()
        return render_template('thankyou.html', candidate=candidate)

    conn.close()
    return render_template('vote.html', name=user['name'], candidates=CANDIDATES)


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['is_admin'] = True
            return redirect(url_for('admin_dashboard'))
        flash('Invalid admin credentials.')
        return redirect(url_for('admin_login'))
    return render_template('admin_login.html')


@app.route('/admin/dashboard')
def admin_dashboard():
    if not session.get('is_admin'):
        flash('Please login as admin to view results.')
        return redirect(url_for('admin_login'))

    conn = get_db()
    rows = conn.execute('SELECT * FROM votes').fetchall()
    total_users = conn.execute('SELECT COUNT(*) as c FROM users').fetchone()['c']
    total_voted = conn.execute('SELECT COUNT(*) as c FROM users WHERE has_voted = 1').fetchone()['c']
    conn.close()

    results = [{'candidate': r['candidate'], 'count': r['count']} for r in rows]
    results.sort(key=lambda x: x['count'], reverse=True)
    max_count = max([r['count'] for r in results], default=0)

    return render_template(
        'admin_dashboard.html',
        results=results,
        total_users=total_users,
        total_voted=total_voted,
        max_count=max_count
    )


@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin', None)
    return redirect(url_for('admin_login'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)


    
