from flask import Flask, request, jsonify, send_from_directory
import sqlite3
import difflib
import os
from datetime import datetime, timezone, timedelta

app = Flask(__name__, static_folder='static')

# CORS support for cross-origin requests (TOY on B站 → PythonAnywhere API)
@app.after_request
def add_cors(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Max-Age'] = '3600'
    return response

@app.route('/api/suggestions', methods=['OPTIONS'])
@app.route('/api/suggestions/<int:suggestion_id>', methods=['OPTIONS'])
def handle_options(**kwargs):
    return '', 204

DATABASE = 'suggestions.db'
TZ = timezone(timedelta(hours=8))


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            author TEXT NOT NULL,
            content TEXT NOT NULL,
            dream TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()


@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/api/suggestions', methods=['POST'])
def submit():
    data = request.get_json(force=True)
    s_type = data.get('type', '').strip()
    author = data.get('author', '').strip()
    content = data.get('content', '').strip()
    dream = data.get('dream', '').strip()

    # validation
    errors = []
    if not s_type:
        errors.append('请选择建议类型')
    if not author:
        errors.append('请填写你的名字')
    if not content:
        errors.append('请填写建议内容')

    if errors:
        return jsonify({'ok': False, 'errors': errors}), 400

    force = data.get('_force', False)
    conn = get_db()

    # fuzzy dedup (skip if forced)
    if not force:
        rows = conn.execute(
            'SELECT id, type, content, created_at FROM suggestions ORDER BY id DESC'
        ).fetchall()

        similar = None
        for row in rows:
            ratio = difflib.SequenceMatcher(None, content, row['content']).ratio()
            if ratio > 0.6:
                similar = {
                    'id': row['id'],
                    'type': row['type'],
                    'content': row['content'],
                    'created_at': row['created_at'],
                    'ratio': round(ratio * 100)
                }
                break

        if similar:
            conn.close()
            return jsonify({'ok': True, 'duplicate': True, 'similar': similar})

    now = datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')
    conn.execute(
        'INSERT INTO suggestions (type, author, content, dream, created_at) VALUES (?, ?, ?, ?, ?)',
        (s_type, author, content, dream, now)
    )
    conn.commit()

    new_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.close()

    return jsonify({
        'ok': True,
        'duplicate': False,
        'suggestion': {
            'id': new_id,
            'type': s_type,
            'author': author,
            'content': content,
            'dream': dream,
            'created_at': now
        }
    })


@app.route('/api/suggestions', methods=['GET'])
def list_suggestions():
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 10, type=int)
    offset = (page - 1) * page_size

    conn = get_db()
    count = conn.execute('SELECT COUNT(*) FROM suggestions').fetchone()[0]
    rows = conn.execute(
        'SELECT id, type, author, content, dream, created_at FROM suggestions ORDER BY id DESC LIMIT ? OFFSET ?',
        (page_size, offset)
    ).fetchall()
    conn.close()

    items = [dict(r) for r in rows]
    return jsonify({
        'ok': True,
        'items': items,
        'total': count,
        'has_more': offset + page_size < count
    })


if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('DEBUG', 'false').lower() == 'true'
    app.run(debug=debug, host='0.0.0.0', port=port)
