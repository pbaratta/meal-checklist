import os
import sqlite3
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
	Flask,
	g,
	make_response,
	redirect,
	render_template,
	request,
	session,
	url_for,
)
from werkzeug.security import check_password_hash

load_dotenv()

app = Flask(__name__)

secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    if os.environ.get("FLASK_DEBUG") == "1":
        secret_key = "dev-only-change-me"
    else:
        raise RuntimeError("SECRET_KEY must be set in .env or environment")
app.secret_key = secret_key
app.config.update(
	SESSION_COOKIE_HTTPONLY=True,
	SESSION_COOKIE_SAMESITE='Lax',
	SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE', '0') == '1',
)

ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD_HASH = os.environ.get('ADMIN_PASSWORD_HASH', '')
DB_PATH = Path(os.environ.get('DB_PATH', 'app.db'))


def get_db():
	if 'db' not in g:
		conn = sqlite3.connect(DB_PATH)
		conn.row_factory = sqlite3.Row
		conn.execute('PRAGMA journal_mode=WAL;')
		conn.execute('PRAGMA foreign_keys=ON;')
		g.db = conn
	return g.db


@app.teardown_appcontext
def close_db(error):
	db = g.pop('db', None)
	if db is not None:
		db.close()


def init_db():
	DB_PATH.parent.mkdir(parents=True, exist_ok=True)
	with sqlite3.connect(DB_PATH) as conn:
		conn.execute(
			'''
			CREATE TABLE IF NOT EXISTS items (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				title TEXT NOT NULL,
				done INTEGER NOT NULL DEFAULT 0,
				created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
			)
			'''
		)


def login_required(view):
	@wraps(view)
	def wrapped(*args, **kwargs):
		if not session.get('logged_in'):
			if request.headers.get('HX-Request'):
				resp = make_response('', 204)
				resp.headers['HX-Redirect'] = url_for('login')
				return resp
			return redirect(url_for('login'))
		return view(*args, **kwargs)

	return wrapped

@app.get("/health")
def health():
	try:
		db = get_db()
		db.execute("SELECT 1").fetchone()
	except Exception:
		return {"status": "error"}, 500
	return {"status": "ok"}, 200

@app.route('/login', methods=['GET', 'POST'])
def login():
	error = None
	if request.method == 'POST':
		username = request.form.get('username', '').strip()
		password = request.form.get('password', '')
		if (
			username == ADMIN_USERNAME
			and ADMIN_PASSWORD_HASH
			and check_password_hash(ADMIN_PASSWORD_HASH, password)
		):
			session.clear()
			session['logged_in'] = True
			return redirect(url_for('index'))
		error = 'Invalid username or password.'
	return render_template('login.html', error=error)


@app.post('/logout')
def logout():
	session.clear()
	return redirect(url_for('login'))


@app.get('/')
@login_required
def index():
	items = get_db().execute(
		'SELECT id, title, done FROM items ORDER BY done ASC, id DESC'
	).fetchall()
	return render_template('index.html', items=items)


@app.post('/items')
@login_required
def add_item():
	title = request.form.get('title', '').strip()
	if title:
		db = get_db()
		db.execute('INSERT INTO items (title) VALUES (?)', (title,))
		db.commit()
	return redirect(url_for('index'))


@app.post('/items/<int:item_id>/toggle')
@login_required
def toggle_item(item_id: int):
	db = get_db()
	db.execute(
		'UPDATE items SET done = CASE done WHEN 1 THEN 0 ELSE 1 END WHERE id = ?',
		(item_id,),
	)
	db.commit()
	return redirect(url_for('index'))


@app.post('/items/<int:item_id>/delete')
@login_required
def delete_item(item_id: int):
	db = get_db()
	db.execute('DELETE FROM items WHERE id = ?', (item_id,))
	db.commit()
	return redirect(url_for('index'))


init_db()

if __name__ == '__main__':
	app.run(host='127.0.0.1', port=8000, debug=True)
