from flask import Flask, render_template, request, redirect, url_for, session, jsonify, abort
import sqlite3
import os
import datetime
import requests
from bs4 import BeautifulSoup
from werkzeug.security import generate_password_hash, check_password_hash

DB_PATH = os.path.join(os.path.dirname(__file__), 'data.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        '''CREATE TABLE IF NOT EXISTS users (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               username TEXT UNIQUE NOT NULL,
               password_hash TEXT NOT NULL,
               created_at TEXT NOT NULL
           )'''
    )
    cur.execute(
        '''CREATE TABLE IF NOT EXISTS source_data (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               keyword TEXT NOT NULL,
               title TEXT,
               link TEXT,
               snippet TEXT,
               raw_html TEXT,
               source TEXT,
               request_url TEXT,
               created_at TEXT NOT NULL
           )'''
    )
    conn.commit()

    # ensure admin user exists
    cur.execute('SELECT id FROM users WHERE username=?', ('admin',))
    row = cur.fetchone()
    if not row:
        pwd_hash = generate_password_hash('admin888')
        cur.execute(
            'INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)',
            ('admin', pwd_hash, datetime.datetime.utcnow().isoformat())
        )
        conn.commit()
    conn.close()


def baidu_crawl(keyword: str):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Cache-Control': 'no-cache',
    }
    params = {'wd': keyword}
    url = 'https://www.baidu.com/s'
    resp = requests.get(url, params=params, headers=headers, timeout=10)
    resp.raise_for_status()
    html = resp.text
    soup = BeautifulSoup(html, 'html.parser')

    results = []
    # Common result title selectors on Baidu
    for h3 in soup.select('h3.t, h3 > a, h3'):  # fallback chain
        a = h3.find('a') if h3 else None
        if not a:
            continue
        title = a.get_text(strip=True)
        href = a.get('href')
        # snippet: try sibling abstract blocks
        snippet = ''
        parent = h3.parent
        # Known classes often include c-abstract or a div following the h3
        abstract = None
        if parent:
            abstract = parent.select_one('.c-abstract') or parent.find('div')
        if abstract:
            snippet = abstract.get_text(' ', strip=True)
        results.append({
            'title': title,
            'link': href,
            'snippet': snippet,
            'raw_html': str(h3),
            'source': 'baidu',
            'request_url': resp.url,
        })

    # Deduplicate by title+link
    seen = set()
    unique = []
    for r in results:
        key = (r['title'], r['link'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    return unique


def create_app():
    app = Flask(__name__)
    app.secret_key = os.environ.get('APP_SECRET', 'change-this-secret')

    # Initialize database and ensure admin user exists
    init_db()

    def logged_in():
        return 'user' in session

    def require_login():
        if not logged_in():
            return redirect(url_for('login'))

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            conn = get_db()
            cur = conn.cursor()
            cur.execute('SELECT * FROM users WHERE username=?', (username,))
            user = cur.fetchone()
            conn.close()
            if user and check_password_hash(user['password_hash'], password):
                session['user'] = {'id': user['id'], 'username': user['username']}
                return redirect(url_for('dashboard'))
            return render_template('login.html', error='用户名或密码错误')
        if logged_in():
            return redirect(url_for('dashboard'))
        return render_template('login.html')

    @app.route('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'))

    @app.route('/')
    def root():
        if not logged_in():
            return redirect(url_for('login'))
        return redirect(url_for('dashboard'))

    @app.route('/dashboard')
    def dashboard():
        if not logged_in():
            return redirect(url_for('login'))
        return render_template('dashboard.html')

    @app.route('/data')
    def data_page():
        if not logged_in():
            return redirect(url_for('login'))
        return render_template('data.html')

    @app.route('/api/crawl', methods=['POST'])
    def api_crawl():
        if not logged_in():
            abort(401)
        payload = request.get_json(silent=True) or {}
        keyword = payload.get('keyword', '').strip()
        if not keyword:
            return jsonify({'error': '关键字不能为空'}), 400
        try:
            items = baidu_crawl(keyword)
            return jsonify({'items': items, 'count': len(items)})
        except Exception as e:
            return jsonify({'error': '爬取失败', 'detail': str(e)}), 500

    @app.route('/api/save', methods=['POST'])
    def api_save():
        if not logged_in():
            abort(401)
        payload = request.get_json(silent=True) or {}
        keyword = payload.get('keyword', '').strip()
        items = payload.get('items') or []
        if not items:
            return jsonify({'error': '没有需要保存的项目'}), 400
        now = datetime.datetime.utcnow().isoformat()
        conn = get_db()
        cur = conn.cursor()
        saved = 0
        for it in items:
            cur.execute(
                'INSERT INTO source_data (keyword, title, link, snippet, raw_html, source, request_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    keyword,
                    it.get('title'),
                    it.get('link'),
                    it.get('snippet'),
                    it.get('raw_html'),
                    it.get('source', 'baidu'),
                    it.get('request_url'),
                    now,
                )
            )
            saved += 1
        conn.commit()
        conn.close()
        return jsonify({'saved': saved})

    @app.route('/api/data', methods=['GET'])
    def api_data():
        if not logged_in():
            abort(401)
        q = request.args.get('q', '').strip()
        date = request.args.get('date', '').strip()  # YYYY-MM-DD filter
        conn = get_db()
        cur = conn.cursor()
        base_sql = 'SELECT * FROM source_data WHERE 1=1'
        params = []
        if q:
            base_sql += ' AND (title LIKE ? OR snippet LIKE ? OR keyword LIKE ? )'
            like = f'%{q}%'
            params.extend([like, like, like])
        if date:
            base_sql += " AND substr(created_at, 1, 10) = ?"
            params.append(date)
        base_sql += ' ORDER BY created_at DESC LIMIT 500'
        cur.execute(base_sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return jsonify({'items': rows, 'count': len(rows)})

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host='127.0.0.1', port=5000, debug=True)

