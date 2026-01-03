from flask import Flask, request, jsonify, render_template, session
import sqlite3
import random
from datetime import datetime
import os

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-me')

BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, 'game.db')


def get_db_connection():
	conn = sqlite3.connect(DB_PATH)
	conn.row_factory = sqlite3.Row
	return conn


def init_db():
	conn = get_db_connection()
	cur = conn.cursor()
	cur.executescript("""
	CREATE TABLE IF NOT EXISTS games (
		id TEXT PRIMARY KEY,
		secret INTEGER NOT NULL,
		attempts INTEGER NOT NULL DEFAULT 0,
		created_at TEXT NOT NULL
	);

	CREATE TABLE IF NOT EXISTS scores (
		id INTEGER PRIMARY KEY AUTOINCREMENT,
		player TEXT NOT NULL,
		attempts INTEGER NOT NULL,
		created_at TEXT NOT NULL
	);
	""")
	conn.commit()
	conn.close()


@app.before_request
def ensure_db():
	# ensure DB exists and tables are created; safe to call each request
	init_db()


@app.route('/')
def index():
	return render_template('index.html')


@app.route('/api/new_game', methods=['POST'])
def api_new_game():
	data = request.get_json(silent=True) or {}
	try:
		min_val = int(data.get('min', 1))
		max_val = int(data.get('max', 100))
	except Exception:
		return jsonify({'error': 'Invalid min/max values'}), 400

	if min_val >= max_val:
		return jsonify({'error': 'min must be less than max'}), 400

	game_id = os.urandom(16).hex()
	secret = random.randint(min_val, max_val)
	created_at = datetime.utcnow().isoformat()

	conn = get_db_connection()
	cur = conn.cursor()
	cur.execute(
		'INSERT INTO games (id, secret, attempts, created_at) VALUES (?, ?, ?, ?)',
		(game_id, secret, 0, created_at),
	)
	conn.commit()
	conn.close()

	session['game_id'] = game_id
	session['min'] = min_val
	session['max'] = max_val

	return jsonify({'message': 'new game started', 'min': min_val, 'max': max_val}), 201


@app.route('/api/guess', methods=['POST'])
def api_guess():
	if not request.is_json:
		return jsonify({'error': 'JSON body required'}), 400

	data = request.get_json()
	raw_guess = data.get('guess')

	if raw_guess is None:
		return jsonify({'error': 'guess is required'}), 400

	try:
		guess_val = int(raw_guess)
	except Exception:
		return jsonify({'error': 'guess must be an integer'}), 400

	game_id = data.get('game_id') or session.get('game_id')
	if not game_id:
		return jsonify({'error': 'no active game; call /api/new_game first'}), 400

	conn = get_db_connection()
	cur = conn.cursor()
	cur.execute('SELECT secret, attempts FROM games WHERE id = ?', (game_id,))
	row = cur.fetchone()
	if not row:
		conn.close()
		return jsonify({'error': 'game not found'}), 404

	secret = row['secret']
	attempts = row['attempts'] + 1

	cur.execute('UPDATE games SET attempts = ? WHERE id = ?', (attempts, game_id))
	conn.commit()

	if guess_val < secret:
		result = 'low'
	elif guess_val > secret:
		result = 'high'
	else:
		result = 'correct'

	payload = {'result': result, 'attempts': attempts}
	if result == 'correct':
		payload['message'] = 'Congratulations! You guessed correctly.'
		payload['secret'] = secret

	conn.close()
	return jsonify(payload), 200


@app.route('/api/save_score', methods=['POST'])
def api_save_score():
	if not request.is_json:
		return jsonify({'error': 'JSON body required'}), 400

	data = request.get_json()
	name = data.get('name') or data.get('player')
	attempts = data.get('attempts')

	if not name:
		return jsonify({'error': 'name is required'}), 400

	if attempts is None:
		game_id = data.get('game_id') or session.get('game_id')
		if not game_id:
			return jsonify({'error': 'attempts or game_id required'}), 400
		conn = get_db_connection()
		cur = conn.cursor()
		cur.execute('SELECT attempts FROM games WHERE id = ?', (game_id,))
		row = cur.fetchone()
		conn.close()
		if not row:
			return jsonify({'error': 'game not found'}), 404
		attempts = row['attempts']

	try:
		attempts = int(attempts)
	except Exception:
		return jsonify({'error': 'attempts must be an integer'}), 400

	created_at = datetime.utcnow().isoformat()
	conn = get_db_connection()
	cur = conn.cursor()
	cur.execute('INSERT INTO scores (player, attempts, created_at) VALUES (?, ?, ?)',
				(name, attempts, created_at))
	conn.commit()
	conn.close()

	return jsonify({'message': 'score saved', 'name': name, 'attempts': attempts}), 201


@app.route('/api/leaderboard', methods=['GET'])
def api_leaderboard():
	try:
		limit = int(request.args.get('limit', 10))
	except Exception:
		limit = 10

	conn = get_db_connection()
	cur = conn.cursor()
	cur.execute('SELECT player, attempts, created_at FROM scores ORDER BY attempts ASC, created_at ASC LIMIT ?', (limit,))
	rows = cur.fetchall()
	conn.close()

	results = []
	for r in rows:
		results.append({'name': r['player'], 'attempts': r['attempts'], 'created_at': r['created_at']})

	return jsonify(results), 200


if __name__ == '__main__':
	app.run(host='0.0.0.0', port=5000, debug=True)

