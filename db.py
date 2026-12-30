"""Persistência SQLite, transações e autenticação."""
import os, sqlite3, hashlib, secrets, hmac, json, re
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from zoneinfo import ZoneInfo

DATA = Path(os.environ.get("MP_DATA_DIR", Path(__file__).parent / "data")).resolve()
UPLOADS = DATA / "uploads"
STEPS = ("Atendimento","Desenvolvimento","Impressão","Estampa","Corte","Costura","Separação","Entrega")
DONE = "Concluído/Entregue"
TZ = ZoneInfo("America/Sao_Paulo")

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def today(): return datetime.now(TZ).date()
def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / "mp.sqlite3", timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn

@contextmanager
def db(write=False):
    c = connect()
    try:
        if write: c.execute("BEGIN IMMEDIATE")
        else: c.execute("BEGIN")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally: c.close()

def init():
    DATA.mkdir(parents=True, exist_ok=True); UPLOADS.mkdir(exist_ok=True)
    c = connect()
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','colaborador')),
 active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_login_at TEXT);
CREATE TABLE IF NOT EXISTS sessions(
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL,
 expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY, count INTEGER NOT NULL, until_ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS counters(kind TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('order','quote')), number INTEGER NOT NULL,
 customer_name TEXT NOT NULL, customer_company TEXT NOT NULL DEFAULT '', customer_phone TEXT NOT NULL DEFAULT '',
 delivery_date TEXT NOT NULL, valid_until TEXT, notes TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL, total_quantity INTEGER NOT NULL CHECK(total_quantity>0),
 total_cents INTEGER NOT NULL CHECK(total_cents>=0), discount_cents INTEGER NOT NULL DEFAULT 0,
 archived INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 1,
 created_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 completed_at TEXT, quote_id INTEGER UNIQUE REFERENCES documents(id), payment_method TEXT, payment_at TEXT,
 payment_reference TEXT, payment_cents INTEGER, paid_by INTEGER REFERENCES users(id),
 request_id TEXT NOT NULL UNIQUE, UNIQUE(kind,number));
CREATE TABLE IF NOT EXISTS quote_payments(
 quote_id INTEGER NOT NULL REFERENCES documents(id),
 stage TEXT NOT NULL CHECK(stage IN ('entry','delivery')),
 amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
 method TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
 paid_at TEXT NOT NULL, paid_by INTEGER NOT NULL REFERENCES users(id),
 PRIMARY KEY(quote_id,stage));
CREATE TABLE IF NOT EXISTS items(
 id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id), position INTEGER NOT NULL,
 model TEXT NOT NULL, fabric TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '',
 printing TEXT NOT NULL DEFAULT '', finishing TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
 unit_cents INTEGER NOT NULL DEFAULT 0 CHECK(unit_cents>=0), grade TEXT NOT NULL DEFAULT 'custom', UNIQUE(document_id,position));
CREATE TABLE IF NOT EXISTS sizes(
 id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id),
 size TEXT NOT NULL COLLATE NOCASE, quantity INTEGER NOT NULL CHECK(quantity>=0),
 separated INTEGER NOT NULL DEFAULT 0 CHECK(separated>=0 AND separated<=quantity),
 grade TEXT NOT NULL DEFAULT 'custom' CHECK(grade IN ('male','baby','child','custom')),
 position INTEGER NOT NULL, UNIQUE(item_id,grade,size));
CREATE TABLE IF NOT EXISTS images(
 id TEXT PRIMARY KEY, filename TEXT NOT NULL, thumb TEXT NOT NULL, mime TEXT NOT NULL,
 original_name TEXT NOT NULL, created_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS item_images(
 item_id INTEGER NOT NULL REFERENCES items(id), image_id TEXT NOT NULL REFERENCES images(id),
 position INTEGER NOT NULL, label TEXT NOT NULL DEFAULT '', PRIMARY KEY(item_id,image_id));
CREATE TABLE IF NOT EXISTS spreadsheet_files(
 id TEXT PRIMARY KEY, filename TEXT NOT NULL UNIQUE, original_name TEXT NOT NULL,
 byte_size INTEGER NOT NULL CHECK(byte_size>0), created_by INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_spreadsheets(
 document_id INTEGER NOT NULL REFERENCES documents(id),
 spreadsheet_id TEXT NOT NULL REFERENCES spreadsheet_files(id),
 attached_at TEXT NOT NULL, PRIMARY KEY(document_id,spreadsheet_id));
CREATE INDEX IF NOT EXISTS document_spreadsheets_doc ON document_spreadsheets(document_id);
CREATE TABLE IF NOT EXISTS steps(
 document_id INTEGER NOT NULL REFERENCES documents(id), number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 8),
 name TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, completed_by INTEGER REFERENCES users(id),
 completed_at TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(document_id,number));
CREATE TABLE IF NOT EXISTS logs(
 id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents(id), user_id INTEGER NOT NULL REFERENCES users(id),
 action TEXT NOT NULL, description TEXT NOT NULL, previous_value TEXT, new_value TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS docs_kind_status_due ON documents(kind,archived,status,delivery_date);
CREATE INDEX IF NOT EXISTS items_document ON items(document_id);
CREATE INDEX IF NOT EXISTS logs_doc ON logs(document_id,id);
CREATE INDEX IF NOT EXISTS logs_user ON logs(user_id,id);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
INSERT OR IGNORE INTO counters VALUES ('order',0),('quote',0);
INSERT OR IGNORE INTO settings VALUES ('company','Estamparia MP'),('phone',''),('email',''),('address',''),('quote_terms','Orçamento sujeito à confirmação de disponibilidade e prazo.');
""")
        from v8_finance import init as finance_init
        finance_init(c)
        # Migração idempotente: preserva IDs, quantidades, separações e demais registros.
        c.execute("BEGIN IMMEDIATE")
        try:
            columns={r["name"] for r in c.execute("PRAGMA table_info(items)")}
            if "grade" not in columns:
                c.execute("ALTER TABLE items ADD COLUMN grade TEXT NOT NULL DEFAULT 'custom'")
            size_columns={r["name"] for r in c.execute("PRAGMA table_info(sizes)")}
            if "grade" not in size_columns:
                # SQLite não permite substituir UNIQUE por ALTER. Copiamos somente
                # a tabela de grade em uma transação com todos os IDs preservados.
                c.execute("""CREATE TABLE sizes_v3(
                    id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id),
                    size TEXT NOT NULL COLLATE NOCASE, quantity INTEGER NOT NULL CHECK(quantity>=0),
                    separated INTEGER NOT NULL DEFAULT 0 CHECK(separated>=0 AND separated<=quantity),
                    grade TEXT NOT NULL DEFAULT 'custom' CHECK(grade IN ('male','baby','child','custom')),
                    position INTEGER NOT NULL, UNIQUE(item_id,grade,size))""")
                c.execute("""INSERT INTO sizes_v3(id,item_id,size,quantity,separated,grade,position)
                    SELECT s.id,s.item_id,s.size,s.quantity,s.separated,
                    CASE WHEN i.grade IN ('male','baby','child','custom') THEN i.grade ELSE 'custom' END,
                    s.position FROM sizes s JOIN items i ON i.id=s.item_id""")
                if c.execute("SELECT count(*) FROM sizes_v3").fetchone()[0]!=c.execute("SELECT count(*) FROM sizes").fetchone()[0]:
                    raise RuntimeError("Migração de tamanhos incompleta. Restaure o backup.")
                c.execute("DROP TABLE sizes")
                c.execute("ALTER TABLE sizes_v3 RENAME TO sizes")
            c.execute("UPDATE documents SET status='Aguardando entrada' WHERE kind='quote' AND status='Aguardando pagamento'")
            c.commit()
        except BaseException:
            c.rollback()
            raise
        from v9_ops import init as ops_init
        ops_init(c)
    finally: c.close()

def next_number(c,kind):
    c.execute("UPDATE counters SET value=value+1 WHERE kind=?", (kind,))
    return c.execute("SELECT value FROM counters WHERE kind=?", (kind,)).fetchone()[0]

def hash_password(password):
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=2**15,r=8,p=1,maxmem=64*1024*1024)
    return "scrypt$"+salt.hex()+"$"+digest.hex()

def verify_password(password,encoded):
    try:
        alg,salt,digest=encoded.split("$")
        if alg!="scrypt": return False
        actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=1,maxmem=64*1024*1024)
        return hmac.compare_digest(actual.hex(),digest)
    except (ValueError, TypeError): return False

def validate_user(name,email,password=None):
    name=name.strip(); email=email.strip().lower()
    if not name or len(name)>120: raise ValueError("Informe um nome válido.")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or len(email)>254: raise ValueError("Informe um e-mail válido.")
    if password is not None and not 10<=len(password)<=128: raise ValueError("A senha deve ter entre 10 e 128 caracteres.")
    return name,email

def log(c,doc,user,action,description,old=None,new=None):
    c.execute("INSERT INTO logs(document_id,user_id,action,description,previous_value,new_value,created_at) VALUES (?,?,?,?,?,?,?)",
      (doc,user,action,description,json.dumps(old,ensure_ascii=False) if old is not None else None,json.dumps(new,ensure_ascii=False) if new is not None else None,now()))

def tag(kind,number): return ("ORC-" if kind=="quote" else "#")+str(number).zfill(4)

def setup_admin(name,email,password):
    name,email=validate_user(name,email,password)
    with db(True) as c:
        if c.execute("SELECT 1 FROM users WHERE role='admin' AND active=1").fetchone(): raise ValueError("Já existe um administrador ativo.")
        c.execute("INSERT INTO users(name,email,password_hash,role,created_at,updated_at) VALUES(?,?,?,'admin',?,?)",(name,email,hash_password(password),now(),now()))
