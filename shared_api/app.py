from flask import Flask, request, jsonify
from pathlib import Path
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
import sqlite3, json, secrets, os, re
app=Flask(__name__)
base=Path(__file__).parent
admin_name=os.getenv('FRESHCHEF_ADMIN','demo')
admin_password=os.getenv('FRESHCHEF_ADMIN_PASSWORD','demo')
tokens={}
def now(): return datetime.now(timezone.utc).isoformat()
def db():
    c=sqlite3.connect(base/'freshchef.sqlite3'); c.row_factory=sqlite3.Row; return c
with db() as c:
    c.executescript('CREATE TABLE IF NOT EXISTS members(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, password_hash TEXT, created_at TEXT, last_login TEXT); CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, result TEXT, detail TEXT, created_at TEXT); CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY, value TEXT);')
    c.execute('INSERT OR IGNORE INTO config VALUES (?,?)',('categories',(base/'categories.json').read_text(encoding='utf-8')))
def log(c,actor,action,result,detail=''):
    c.execute('INSERT INTO logs(actor,action,result,detail,created_at) VALUES (?,?,?,?,?)',(actor,action,result,detail,now()))
def actor(): return tokens.get(request.headers.get('Authorization','').removeprefix('Bearer '))
def data(): return request.get_json(silent=True) or {}
def err(message,status=400): return jsonify(error=message),status
@app.after_request
def cors(r):
    origin=request.headers.get('Origin')
    if origin in ('http://127.0.0.1:8000','http://127.0.0.1:8001'):
        r.headers['Access-Control-Allow-Origin']=origin; r.headers['Access-Control-Allow-Headers']='Content-Type, Authorization'; r.headers['Access-Control-Allow-Methods']='GET, PUT, POST, OPTIONS'; r.headers['Vary']='Origin'
    return r
@app.post('/api/v1/auth/register')
def register():
    d=data(); name=str(d.get('name','')).strip(); email=str(d.get('email','')).strip().lower(); pw=d.get('password','')
    if not name or len(name)>40 or len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or not isinstance(pw,str) or not 6<=len(pw)<=128: return err('註冊資料不合法')
    try:
        with db() as c: c.execute('INSERT INTO members(name,email,password_hash,created_at) VALUES (?,?,?,?)',(name,email,generate_password_hash(pw),now()))
    except sqlite3.IntegrityError: return err('此帳號已註冊',409)
    return jsonify(ok=True),201
@app.post('/api/v1/auth/login')
def login():
    d=data(); email=str(d.get('email','')).strip().lower(); pw=d.get('password','')
    with db() as c:
        m=c.execute('SELECT * FROM members WHERE email=?',(email,)).fetchone()
        if not m or not isinstance(pw,str) or not check_password_hash(m['password_hash'],pw): return err('帳號或密碼錯誤',401)
        c.execute('UPDATE members SET last_login=? WHERE id=?',(now(),m['id']))
        return jsonify(name=m['name'],email=email)
@app.post('/api/v1/admin/login')
def admin_login():
    d=data(); name=str(d.get('username',''))[:100]; pw=d.get('password','')
    ok=bool(admin_password) and name==admin_name and isinstance(pw,str) and secrets.compare_digest(pw.encode(),admin_password.encode())
    with db() as c: log(c,name,'登入','成功' if ok else '失敗')
    if not ok: return err('登入失敗，請確認帳密及伺服器設定',401)
    token=secrets.token_urlsafe(32); tokens[token]=name; return jsonify(token=token)
@app.post('/api/v1/admin/logout')
def admin_logout():
    if not actor(): return err('請登入',401)
    with db() as c: log(c,actor(),'登出','成功')
    tokens.pop(request.headers['Authorization'].removeprefix('Bearer '),None); return jsonify(ok=True)
@app.get('/api/v1/admin/members')
def members():
    if not actor(): return err('請登入',401)
    with db() as c:
        log(c,actor(),'查看會員','成功'); return jsonify(members=[dict(r) for r in c.execute('SELECT id,name,email,created_at,last_login FROM members ORDER BY id DESC')])
@app.get('/api/v1/admin/logs')
def logs():
    if not actor(): return err('請登入',401)
    with db() as c: return jsonify(logs=[dict(r) for r in c.execute('SELECT * FROM logs ORDER BY id DESC LIMIT 500')])
@app.route('/api/v1/categories',methods=['GET','PUT'])
def categories():
    with db() as c:
        old=json.loads(c.execute("SELECT value FROM config WHERE key='categories'").fetchone()[0])
        if request.method=='PUT':
            if not actor(): return err('請登入',401)
            items=data().get('categories')
            if not isinstance(items,list) or not items or not all(isinstance(x,str) and x.strip()==x and 0<len(x)<=40 for x in items) or len(set(items))!=len(items): return err('類別不合法')
            c.execute("UPDATE config SET value=? WHERE key='categories'",(json.dumps(items,ensure_ascii=False),)); log(c,actor(),'修改食材類別','成功',json.dumps({'新增':[x for x in items if x not in old],'移除':[x for x in old if x not in items]},ensure_ascii=False)); old=items
        return jsonify(categories=old)
with db() as c:
    c.execute('INSERT OR IGNORE INTO config VALUES (?,?)',('tools',json.dumps(['炒鍋','電鍋','氣炸鍋','烤箱','微波爐','平底鍋','湯鍋'],ensure_ascii=False)))
@app.route('/api/v1/tool-catalog',methods=['GET','PUT'])
def tool_catalog():
    with db() as c:
        old=json.loads(c.execute("SELECT value FROM config WHERE key='tools'").fetchone()[0])
        if request.method=='PUT':
            if not actor(): return err('請登入',401)
            items=data().get('tools')
            if not isinstance(items,list) or len(items)>500 or not all(isinstance(x,str) and x.strip()==x and 0<len(x)<=40 for x in items) or len(set(items))!=len(items): return err('廚具清單不合法')
            c.execute("UPDATE config SET value=? WHERE key='tools'",(json.dumps(items,ensure_ascii=False),))
            log(c,actor(),'修改廚具','成功',json.dumps({'before':old,'after':items},ensure_ascii=False));old=items
        return jsonify(tools=old)
from nutrition import register_nutrition
register_nutrition(app)
if __name__=='__main__': app.run(host='127.0.0.1',port=5000)
