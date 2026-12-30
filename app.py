"""API e interface do MP Produção."""
import os, time, uuid, hashlib, secrets, sqlite3, re, unicodedata, io, csv, warnings
from datetime import date,timedelta,datetime,time as clocktime,timezone
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal, Annotated
from fastapi import FastAPI, Request, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, StrictInt
from PIL import Image, ImageOps
from db import db,init,now,today,TZ,STEPS,DONE,UPLOADS,next_number,hash_password,verify_password,validate_user,log,tag

BASE=Path(__file__).parent
COOKIE="mp_session"
SECURE=os.environ.get("MP_SECURE_COOKIE","0")=="1"
LIMIT=20*1024*1024
DUMMY_HASH=hash_password(secrets.token_hex(24))
@asynccontextmanager
async def lifespan(app):
    init()
    v7.init()
    yield
app=FastAPI(title="MP Produção", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")
@app.middleware("http")
async def headers(req,call_next):
    try: length=int(req.headers.get("content-length","0"))
    except ValueError: return JSONResponse({"detail":"Requisição inválida."},400)
    if length>LIMIT+1024*1024: return JSONResponse({"detail":"Arquivo acima de 20 MB."},413)
    res=await call_next(req)
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["X-Frame-Options"]="DENY"
    res.headers["Referrer-Policy"]="same-origin"
    res.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if req.url.path.startswith("/api") or req.url.path=="/": res.headers["Cache-Control"]="no-store"
    return res

@app.exception_handler(sqlite3.IntegrityError)
async def conflict(req,exc): return JSONResponse({"detail":"Registro duplicado ou dados inválidos."},409)
@app.exception_handler(ValueError)
async def invalid(req,exc): return JSONResponse({"detail":str(exc)},422)

def error(msg,code=400): raise HTTPException(code,msg)
def digest(t): return hashlib.sha256(t.encode()).hexdigest()
def auth(req:Request):
    token=req.cookies.get(COOKIE,"")
    with db() as c:
        user=c.execute("""SELECT u.id,u.name,u.email,u.role,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND expires_at>? AND active=1""",(digest(token),int(time.time()))).fetchone()
    if not user: error("Sessão expirada. Entre novamente.",401)
    if req.method not in ("GET","HEAD","OPTIONS") and not secrets.compare_digest(req.headers.get("x-csrf-token",""),user["csrf"]):
        error("Sessão inválida. Atualize a página.",403)
    return dict(user)
def admin(u=Depends(auth)):
    if u["role"]!="admin": error("Acesso exclusivo do administrador.",403)
    return u
class Model(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class Login(Model):
    email:str=Field(max_length=254); password:str=Field(max_length=128)
class Size(Model):
    grade:Literal["male","baby","child","custom"]|None=None
    size:str=Field(min_length=1,max_length=30)
    quantity:StrictInt=Field(ge=0,le=1000000)
    stock_id:int|None=None
class Img(Model):
    id:str=Field(pattern=r"^[a-f0-9]{32}$"); label:str=Field(default="",max_length=80)
class Item(Model):
    id:int|None=None
    grade:Literal["male","baby","child","custom","mixed"]="custom"
    model:str=Field(min_length=1,max_length=150)
    fabric:str=Field(default="",max_length=150); color:str=Field(default="",max_length=100)
    printing:str=Field(default="",max_length=150); finishing:str=Field(default="",max_length=1000)
    notes:str=Field(default="",max_length=4000)
    unit_cents:StrictInt=Field(default=0,ge=0,le=100000000)
    sizes:list[Size]=Field(min_length=1,max_length=100)
    images:list[Img]=Field(default_factory=list,max_length=20)
class Document(Model):
    kind:Literal["quote","order"]
    customer_name:str=Field(min_length=1,max_length=200)
    customer_company:str=Field(default="",max_length=200)
    customer_phone:str=Field(default="",max_length=60)
    delivery_date:date
    valid_until:date|None=None
    notes:str=Field(default="",max_length=5000)
    items:list[Item]=Field(min_length=1,max_length=100)
    discount_cents:StrictInt=Field(default=0,ge=0,le=100000000)
    version:int|None=None
    spreadsheet_ids:list[Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]]=Field(default_factory=list,max_length=30)
    request_id:str=Field(min_length=16,max_length=80)
    payment_terms:str|None=Field(default=None,max_length=300)
    payment_due:date|None=None
class Step(Model): completed:bool
class Separation(Model): separated:StrictInt=Field(ge=0)
class Payment(Model):
    stage:Literal["entry","delivery"]
    amount_cents:StrictInt=Field(gt=0)
    method:str=Field(min_length=1,max_length=80)
    reference:str=Field(default="",max_length=200)
    received_date:date|None=None
class UserIn(Model):
    name:str; email:str; role:Literal["admin","colaborador"]="colaborador"
    active:bool=True; password:str|None=None
class Password(Model):
    old:str=Field(max_length=128); new:str=Field(min_length=10,max_length=128)
class Duplicate(Model):
    delivery_date:date; request_id:str=Field(min_length=16,max_length=80)
class Settings(Model):
    company:str=Field(min_length=1,max_length=150)
    phone:str=Field(max_length=80); email:str=Field(max_length=254); address:str=Field(max_length=400)
    quote_terms:str=Field(max_length=3000)
@app.get("/health")
def health(): return {"status":"ok"}

@app.get("/")
@app.get("/pedidos/{number:int}")
def index(number:int|None=None): return FileResponse(BASE/"static/index.html")
@app.post("/api/login")
def login(x:Login,req:Request):
    if req.headers.get("sec-fetch-site")=="cross-site": error("Origem inválida.",403)
    email=x.email.lower()
    key=digest((req.client.host if req.client else "unknown")+"|"+email)
    t=int(time.time())
    with db(True) as c:
        c.execute("DELETE FROM attempts WHERE until_ts<=?",(t,))
        a=c.execute("SELECT * FROM attempts WHERE key=?",(key,)).fetchone()
        if a and a["count"]>=8: error("Muitas tentativas. Aguarde 15 minutos.",429)
        row=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        ok=verify_password(x.password,row["password_hash"] if row else DUMMY_HASH) and row and row["active"]
        if not ok:
            c.execute("INSERT INTO attempts VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1",(key,t+900))
        else:
            c.execute("DELETE FROM attempts WHERE key=?",(key,))
            c.execute("DELETE FROM sessions WHERE expires_at<=?",(t,))
            token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
            c.execute("INSERT INTO sessions VALUES(?,?,?,?)",(digest(token),row["id"],csrf,t+43200))
            c.execute("UPDATE users SET last_login_at=? WHERE id=?",(now(),row["id"]))
    if not ok: error("E-mail ou senha incorretos.",401)
    result=JSONResponse({"id":row["id"],"name":row["name"],"role":row["role"],"csrf":csrf})
    result.set_cookie(COOKIE,token,max_age=43200,httponly=True,secure=SECURE,samesite="lax",path="/")
    return result

@app.get("/api/me")
def me(u=Depends(auth)): return u
@app.post("/api/logout")
def logout(req:Request,u=Depends(auth)):
    with db(True) as c: c.execute("DELETE FROM sessions WHERE token_hash=?",(digest(req.cookies[COOKIE]),))
    res=JSONResponse({"ok":True}); res.delete_cookie(COOKIE,path="/",secure=SECURE,httponly=True,samesite="lax"); return res

def doc(c,id):
    row=c.execute("SELECT * FROM documents WHERE id=?",(id,)).fetchone()
    if not row: error("Registro não encontrado.",404)
    return dict(row)

def payment_summary(c,quote):
    """As parcelas são calculadas em centavos sobre o valor contratado."""
    total=quote["total_cents"]
    entry=(total+1)//2
    delivery=total-entry
    records={r["stage"]:dict(r) for r in c.execute("SELECT * FROM quote_payments WHERE quote_id=?",(quote["id"],))}
    # V1 registrava um pagamento integral em uma única baixa. Preserve-o,
    # apresentando as duas parcelas quitadas sem lançar novos recebimentos.
    legacy=not records and quote["status"]=="Pago"
    parcels=[]
    for key,label,amount in (("entry","Entrada (50%)",entry),("delivery","Entrega (50%)",delivery)):
        rec=records.get(key)
        paid=bool(rec) or legacy or amount==0
        parcels.append({"stage":key,"label":label,"amount_cents":amount,"paid":paid,
            "paid_at":rec["paid_at"] if rec else quote["payment_at"] if legacy else None,
            "method":rec["method"] if rec else quote["payment_method"] if legacy else None,
            "reference":rec["reference"] if rec else quote["payment_reference"] if legacy else None})
    received=sum(p["amount_cents"] for p in parcels if p["paid"])
    return {"quote_id":quote["id"],"quote_number":quote["number"],
        "total_cents":total,"received_cents":received,"remaining_cents":total-received,
        "status":"Pago" if received==total else "Entrada paga" if parcels[0]["paid"] else "Aguardando entrada",
        "parcels":parcels,"legacy":legacy,"archived":bool(quote["archived"])}

def read_document(c,id,with_history=True):
    d=doc(c,id)
    d["items"]=[]
    for r in c.execute("SELECT * FROM items WHERE document_id=? ORDER BY position",(id,)):
        i=dict(r)
        i["sizes"]=[dict(s) for s in c.execute("SELECT * FROM sizes WHERE item_id=? ORDER BY position",(i["id"],))]
        i["images"]=[dict(s) for s in c.execute("SELECT im.id,im.original_name,ii.label FROM item_images ii JOIN images im ON im.id=ii.image_id WHERE item_id=? ORDER BY position",(i["id"],))]
        d["items"].append(i)
    d["spreadsheets"]=[dict(r) for r in c.execute("""SELECT f.id,f.original_name,f.byte_size,f.created_at,ds.attached_at,u.name AS user_name
      FROM document_spreadsheets ds JOIN spreadsheet_files f ON f.id=ds.spreadsheet_id JOIN users u ON u.id=f.created_by
      WHERE ds.document_id=? ORDER BY ds.attached_at DESC,f.id""",(id,))]
    d["steps"]=[dict(s) for s in c.execute("SELECT s.*,u.name AS user_name FROM steps s LEFT JOIN users u ON u.id=s.completed_by WHERE document_id=? ORDER BY number",(id,))]
    d["progress"]=sum(s["completed"] for s in d["steps"])
    d["separated"]=sum(s["separated"] for i in d["items"] for s in i["sizes"])
    d["converted_order"]=None
    d["payment"]=payment_summary(c,d) if d["kind"]=="quote" else payment_summary(c,doc(c,d["quote_id"])) if d["quote_id"] else None
    if d["kind"]=="order" and not d["quote_id"]:
        d["order_payment"]=v8_finance.direct_summary(c,d)
    if d["kind"]=="quote":
        r=c.execute("SELECT id,number FROM documents WHERE quote_id=?",(id,)).fetchone()
        if r: d["converted_order"]=dict(r)
    if with_history:
        d["history"]=[dict(s) for s in c.execute("SELECT l.*,u.name AS user_name FROM logs l JOIN users u ON u.id=l.user_id WHERE document_id=? ORDER BY l.id DESC LIMIT 500",(id,))]
    return d

def permitted(d,u):
    if d["archived"] and u["role"]!="admin": error("Registro arquivado.",403)
def editable(d,u):
    permitted(d,u)
    if d["deleted_at"]: error("Registro excluído das listas, somente consulta.",409)
    if d["archived"]: error("Restaure o registro antes de editar.",409)
    if d["kind"]=="quote" and d["status"] in ("Pago","Entrada paga"): error("Orçamento com pagamento registrado não pode ser editado. Preserve o valor contratado.",409)

GRADE_ALLOWED={
    "male":set("P M G GG XG G1 G2 G3 G4".split()),
    "baby":set("P M G GG XG".split()),
    "child":set("02 04 06 08 10 12 14 16".split()),
}
GRADE_LABELS={"male":"Masculino","baby":"Babylook","child":"Infantil","custom":"Personalizada"}
def size_grade(item,size):
    if size.grade: return size.grade
    if item.grade=="mixed": error("Informe a grade de cada tamanho em itens mistos.",422)
    return item.grade
def item_grade(item):
    groups={size_grade(item,s) for s in item.sizes}
    return next(iter(groups)) if len(groups)==1 else "mixed"
def totals(x):
    q=0; cents=0
    for item in x.items:
        keys=[(size_grade(item,s),s.size.upper()) for s in item.sizes]
        if len(set(keys))!=len(keys): error("Há tamanhos repetidos dentro da mesma grade.",422)
        for grade,size in keys:
            if grade in GRADE_ALLOWED and size not in GRADE_ALLOWED[grade]:
                error("Há um tamanho fora da grade escolhida. Selecione a grade Personalizada para outros tamanhos.",422)
        qty=sum(s.quantity for s in item.sizes)
        if qty<1: error("Cada item precisa de pelo menos uma peça.",422)
        if len({im.id for im in item.images})!=len(item.images): error("Imagem duplicada.",422)
        if x.kind=="quote" and item.unit_cents<=0: error("Informe o preço unitário de cada item.",422)
        q+=qty; cents+=qty*item.unit_cents
    if x.discount_cents>cents or (x.kind=="quote" and cents-x.discount_cents<=0): error("Desconto inválido.",422)
    return q,cents-x.discount_cents

def write_items(c,id,items,u,editing=False):
    old={r["id"]:dict(r) for r in c.execute("SELECT * FROM items WHERE document_id=?",(id,))}
    used=set()
    kind=doc(c,id)["kind"]
    before=v9_ops.allocations(c,id) if kind=="order" else {}
    products={r["id"]:dict(r) for r in c.execute("SELECT * FROM v9_stock")}
    c.execute("UPDATE items SET position=-position-1 WHERE document_id=?",(id,))
    for pos,item in enumerate(items):
        vals=(pos,item.model,item.fabric,item.color,item.printing,item.finishing,item.notes,item.unit_cents,item_grade(item))
        if item.id and editing:
            if item.id not in old or item.id in used: error("Item inválido ou duplicado.",422)
            iid=item.id; used.add(iid)
            c.execute("UPDATE items SET position=?,model=?,fabric=?,color=?,printing=?,finishing=?,notes=?,unit_cents=?,grade=? WHERE id=?",(*vals,iid))
        else:
            iid=c.execute("INSERT INTO items(document_id,position,model,fabric,color,printing,finishing,notes,unit_cents,grade) VALUES(?,?,?,?,?,?,?,?,?,?)",(id,*vals)).lastrowid
        previous={(r["grade"],r["size"].upper()):dict(r) for r in c.execute("SELECT * FROM sizes WHERE item_id=?",(iid,))}
        c.execute("DELETE FROM sizes WHERE item_id=?",(iid,))
        for j,s in enumerate(item.sizes):
            grade=size_grade(item,s)
            prior=previous.get((grade,s.size.upper()))
            stock_id,ignored=v9_ops.resolve_size(c,products,item,s,prior,old.get(iid),kind)
            c.execute("INSERT INTO sizes(item_id,size,quantity,separated,grade,position,stock_id,stock_ignored_qty) VALUES(?,?,?,?,?,?,?,?)",(iid,s.size.upper(),s.quantity,min(s.quantity,prior["separated"] if prior else 0),grade,j,stock_id,ignored))
        c.execute("DELETE FROM item_images WHERE item_id=?",(iid,))
        for j,im in enumerate(item.images):
            r=c.execute("SELECT * FROM images WHERE id=?",(im.id,)).fetchone()
            if not r or (r["created_by"]!=u["id"] and not c.execute("SELECT 1 FROM item_images WHERE image_id=?",(im.id,)).fetchone() and not editing):
                error("Imagem não disponível.",422)
            c.execute("INSERT INTO item_images VALUES(?,?,?,?)",(iid,im.id,j,im.label))
    for iid in old.keys()-used:
        c.execute("DELETE FROM sizes WHERE item_id=?",(iid,)); c.execute("DELETE FROM item_images WHERE item_id=?",(iid,)); c.execute("DELETE FROM items WHERE id=?",(iid,))
    if kind=="order": v9_ops.apply_order_delta(c,id,before,u)
def create_doc(c,x,u,quote_id=None):
    existing=c.execute("SELECT id,created_by FROM documents WHERE request_id=?",(x.request_id,)).fetchone()
    if existing:
        if existing["created_by"]!=u["id"]: error("Solicitação duplicada.",409)
        return existing["id"]
    q,price=totals(x)
    number=next_number(c,x.kind); ts=now()
    status="Aguardando entrada" if x.kind=="quote" else STEPS[0]
    id=c.execute("""INSERT INTO documents(kind,number,customer_name,customer_company,customer_phone,delivery_date,valid_until,notes,status,total_quantity,total_cents,discount_cents,created_by,created_at,updated_at,quote_id,request_id)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(x.kind,number,x.customer_name,x.customer_company,x.customer_phone,str(x.delivery_date),str(x.valid_until) if x.valid_until else None,x.notes,status,q,price,x.discount_cents,u["id"],ts,ts,quote_id,x.request_id)).lastrowid
    write_items(c,id,x.items,u)
    if u["role"]=="admin" and x.kind=="order" and not quote_id and (x.payment_terms is not None or x.payment_due is not None):
        v8_finance.set_terms(c,id,x.payment_terms or "",x.payment_due)
    if x.kind=="order":
        c.executemany("INSERT INTO steps(document_id,number,name,updated_at) VALUES(?,?,?,?)",[(id,n,s,ts) for n,s in enumerate(STEPS,1)])
    log(c,id,u["id"],"criação",f"{tag(x.kind,number)} criado.",new={"quantidade":q,"total_centavos":price})
    return id

@app.post("/api/documents")
def create(x:Document,u=Depends(auth)):
    with db(True) as c:
        id=create_doc(c,x,u)
        link_pending_spreadsheets(c,id,x.spreadsheet_ids,u)
        return read_document(c,id)
@app.get("/api/documents/{id}")
def detail(id:int,u=Depends(auth)):
    with db() as c:
        d=read_document(c,id); permitted(d,u); return d
@app.put("/api/documents/{id}")
def edit(id:int,x:Document,u=Depends(auth)):
    with db(True) as c:
        old=read_document(c,id,False); editable(old,u)
        if old["kind"]!=x.kind: error("Tipo de registro inválido.")
        if old["version"]!=x.version: error("Outro colaborador alterou este registro. Revise os dados antes de salvar.",409)
        q,price=totals(x)
        if old["kind"]=="order" and not old["quote_id"] and price<old["order_payment"]["received_cents"]:
            error("O valor do pedido não pode ser menor que o total já recebido.",409)
        # Em pedidos originados de pagamento, dados comerciais são preservados no orçamento.
        c.execute("""UPDATE documents SET customer_name=?,customer_company=?,customer_phone=?,delivery_date=?,valid_until=?,notes=?,total_quantity=?,total_cents=?,discount_cents=?,version=version+1,updated_at=? WHERE id=?""",(x.customer_name,x.customer_company,x.customer_phone,str(x.delivery_date),str(x.valid_until) if x.valid_until else None,x.notes,q,price,x.discount_cents,now(),id))
        write_items(c,id,x.items,u,True)
        if u["role"]=="admin" and old["kind"]=="order" and not old["quote_id"] and x.payment_terms is not None:
            v8_finance.set_terms(c,id,x.payment_terms,x.payment_due)
        link_pending_spreadsheets(c,id,x.spreadsheet_ids,u)
        new=read_document(c,id,False)
        log(c,id,u["id"],"edição","Dados, grade e/ou imagens alterados.",old,new)
        return read_document(c,id)

def update_status(c,id,u):
    d=doc(c,id)
    pending=c.execute("SELECT name FROM steps WHERE document_id=? AND completed=0 ORDER BY number LIMIT 1",(id,)).fetchone()
    status=pending["name"] if pending else DONE
    completed_at=(d["completed_at"] or now()) if status==DONE else None
    c.execute("UPDATE documents SET status=?,completed_at=?,version=version+1,updated_at=? WHERE id=?",(status,completed_at,now(),id))
    if status==DONE and d["status"]!=DONE: log(c,id,u["id"],"conclusão","Pedido concluído e entregue.")
    if d["status"]==DONE and status!=DONE: log(c,id,u["id"],"reabertura","Pedido retornou à produção.")
    return status

@app.put("/api/documents/{id}/steps/{n}")
def step(id:int,n:int,x:Step,u=Depends(auth)):
    with db(True) as c:
        d=doc(c,id); editable(d,u)
        s=c.execute("SELECT * FROM steps WHERE document_id=? AND number=?",(id,n)).fetchone()
        if not s: error("Etapa inexistente.",404)
        if bool(s["completed"])!=x.completed:
            c.execute("UPDATE steps SET completed=?,completed_by=?,completed_at=?,updated_at=? WHERE document_id=? AND number=?",(int(x.completed),u["id"] if x.completed else None,now() if x.completed else None,now(),id,n))
            log(c,id,u["id"],"etapa concluída" if x.completed else "etapa reaberta",f'{s["name"]}: '+("concluída." if x.completed else "reaberta."),dict(s),{"completed":x.completed})
            update_status(c,id,u)
        return read_document(c,id)

@app.put("/api/documents/{id}/sizes/{sid}/separate")
def separate(id:int,sid:int,x:Separation,u=Depends(auth)):
    with db(True) as c:
        d=doc(c,id); editable(d,u)
        if d["kind"]!="order": error("A separação ocorre na produção.")
        s=c.execute("SELECT s.*,i.model FROM sizes s JOIN items i ON i.id=s.item_id WHERE i.document_id=? AND s.id=?",(id,sid)).fetchone()
        if not s: error("Tamanho não encontrado.",404)
        if x.separated>s["quantity"]: error("A quantidade separada não pode superar a solicitada.",422)
        if x.separated!=s["separated"]:
            c.execute("UPDATE sizes SET separated=? WHERE id=?",(x.separated,sid))
            c.execute("UPDATE documents SET updated_at=?,version=version+1 WHERE id=?",(now(),id))
            log(c,id,u["id"],"separação",f'{s["model"]} — {GRADE_LABELS[s["grade"]]} / {s["size"]}: {x.separated}/{s["quantity"]} peças separadas.',s["separated"],x.separated)
        return read_document(c,id)

def copy_doc(d,kind,delivery,request_id):
    return Document(kind=kind,customer_name=d["customer_name"],customer_company=d["customer_company"],customer_phone=d["customer_phone"],delivery_date=delivery,valid_until=d["valid_until"] if kind=="quote" else None,notes=d["notes"],discount_cents=d["discount_cents"],request_id=request_id,items=[Item(model=i["model"],grade=i["grade"],fabric=i["fabric"],color=i["color"],printing=i["printing"],finishing=i["finishing"],notes=i["notes"],unit_cents=i["unit_cents"],sizes=[Size(grade=s["grade"],size=s["size"],quantity=s["quantity"],stock_id=s.get("stock_id")) for s in i["sizes"]],images=[Img(id=im["id"],label=im["label"]) for im in i["images"]]) for i in d["items"]])

@app.post("/api/documents/{id}/duplicate")
def duplicate(id:int,x:Duplicate,u=Depends(auth)):
    with db(True) as c:
        d=read_document(c,id,False); permitted(d,u)
        new=create_doc(c,copy_doc(d,d["kind"],x.delivery_date,x.request_id),u)
        return read_document(c,new)

@app.post("/api/quotes/{id}/pay")
def pay(id:int,x:Payment,u=Depends(admin)):
    with db(True) as c:
        d=read_document(c,id,False)
        if d["kind"]!="quote": error("Registro não é um orçamento.")
        if d["archived"]: error("Restaure o orçamento antes de registrar pagamento.",409)
        payment=d["payment"]
        parcel=next(p for p in payment["parcels"] if p["stage"]==x.stage)
        if x.amount_cents!=parcel["amount_cents"]: error("O valor informado deve corresponder ao valor da parcela.",422)
        if x.stage=="delivery" and not payment["parcels"][0]["paid"]:
            error("Registre a entrada antes da parcela de entrega.",409)
        order=d["converted_order"]["id"] if d["converted_order"] else None
        if parcel["paid"]:
            # Reenvio da mesma etapa não gera outro recebimento nem pedido.
            return read_document(c,order if order else id)
        if x.received_date and x.received_date>today(): error("A data do recebimento não pode estar no futuro.",422)
        ts=now()
        received_at=datetime.combine(x.received_date,clocktime(12),tzinfo=TZ).astimezone(timezone.utc).isoformat(timespec="seconds") if x.received_date and x.received_date!=today() else ts
        c.execute("INSERT INTO quote_payments VALUES(?,?,?,?,?,?,?)",
            (id,x.stage,x.amount_cents,x.method,x.reference,received_at,u["id"]))
        received=payment["received_cents"]+x.amount_cents
        status="Pago" if received==d["total_cents"] else "Entrada paga"
        c.execute("UPDATE documents SET status=?,payment_method=?,payment_at=?,payment_reference=?,payment_cents=?,paid_by=?,updated_at=?,version=version+1 WHERE id=?",
            (status,x.method,received_at,x.reference,received,u["id"],ts,id))
        if order is None and x.stage=="entry":
            order=create_doc(c,copy_doc(d,"order",d["delivery_date"],"entry-"+uuid.uuid4().hex),u,quote_id=id)
            c.execute("""INSERT INTO document_spreadsheets(document_id,spreadsheet_id,attached_at)
                SELECT ?,spreadsheet_id,? FROM document_spreadsheets WHERE document_id=?""",(order,ts,id))
            log(c,order,u["id"],"conversão",f"Gerado a partir de {tag('quote',d['number'])} após confirmação da entrada.")
        log(c,id,u["id"],"pagamento",f"{parcel['label']} confirmada. {status}.",new=x.model_dump(mode="json"))
        if order:
            log(c,order,u["id"],"pagamento",f"{parcel['label']} confirmada no orçamento {tag('quote',d['number'])}.",new=x.model_dump(mode="json"))
            c.execute("UPDATE documents SET updated_at=?,version=version+1 WHERE id=?",(ts,order))
        return read_document(c,order if order else id)

@app.put("/api/documents/{id}/archive")
def archive(id:int,x:Step,u=Depends(admin)):
    with db(True) as c:
        d=doc(c,id)
        if d["deleted_at"]: error("Registro excluído das listas.",409)
        if bool(d["archived"])!=x.completed:
            c.execute("UPDATE documents SET archived=?,updated_at=?,version=version+1 WHERE id=?",(int(x.completed),now(),id))
            log(c,id,u["id"],"arquivamento" if x.completed else "restauração","Registro arquivado." if x.completed else "Registro restaurado.")
        return {"ok":True}

def norm(x): return "".join(ch for ch in unicodedata.normalize("NFD",x.casefold()) if not unicodedata.combining(ch))
def listing(c,kind,mode,search,status,due,sort,start,end,payment_status=""):
    rows=[dict(r) for r in c.execute("""SELECT d.*,COALESCE((SELECT group_concat(model,' · ') FROM items WHERE document_id=d.id),'') AS product,
      (SELECT count(*) FROM steps WHERE document_id=d.id AND completed=1) AS progress, (SELECT ii.image_id FROM items i JOIN item_images ii ON ii.item_id=i.id WHERE i.document_id=d.id ORDER BY i.position,ii.position LIMIT 1) AS thumbnail FROM documents d WHERE kind=? AND deleted_at IS NULL""",(kind,))]
    if kind=="order":
        # Compute status for all rows before pagination; do not calculate using only the displayed page.
        quote_totals={r["id"]:r["total_cents"] for r in c.execute("SELECT id,total_cents FROM documents WHERE kind='quote'")}
        legacy={r["id"] for r in c.execute("SELECT id FROM documents WHERE kind='quote' AND status='Pago'")}
        qp={r["quote_id"]:r["amount"] for r in c.execute("SELECT quote_id,sum(amount_cents) amount FROM quote_payments GROUP BY quote_id")}
        direct={r["document_id"]:r["amount"] for r in c.execute("SELECT document_id,sum(amount_cents) amount FROM v8_receipts WHERE voided_at IS NULL GROUP BY document_id")}
        for r in rows:
            qid=r["quote_id"]
            total=quote_totals.get(qid,r["total_cents"])
            received=qp.get(qid,total if qid in legacy else 0) if qid else direct.get(r["id"],0)
            summary={"total_cents":total,"received_cents":received,"remaining_cents":max(0,total-received)}
            r["finance"]={**summary,"status":v9_ops.payment_status(summary)}
    active=[r for r in rows if not r["archived"] and r["status"]!=DONE]
    t=today().isoformat(); near=(today()+timedelta(days=2)).isoformat(); week=(today()+timedelta(days=7)).isoformat()
    stats={"active":len(active),"in_production":sum(0<r["progress"]<8 for r in active),"urgent":sum(t<=r["delivery_date"]<=near for r in active),"late":sum(r["delivery_date"]<t for r in active),"completed":sum(not r["archived"] and r["status"]==DONE for r in rows)}
    def match(r):
        if mode=="archived": base=r["archived"]
        elif kind=="quote": base=not r["archived"]
        elif mode=="completed": base=not r["archived"] and r["status"]==DONE
        else: base=not r["archived"] and r["status"]!=DONE
        if not base: return False
        s=norm(search.strip()); num=s.removeprefix("#").removeprefix("orc-")
        if s and not ((num.isdigit() and int(num)==r["number"]) or s in norm(r["customer_name"]+" "+r["product"]+" "+r["customer_company"])): return False
        if status and r["status"]!=status: return False
        if kind=="order" and payment_status and r["finance"]["status"]!=payment_status: return False
        if due=="progress" and not 0<r["progress"]<8: return False
        if due=="late" and not r["delivery_date"]<t: return False
        if due=="today" and r["delivery_date"]!=t: return False
        if due=="urgent" and not t<=r["delivery_date"]<=near: return False
        if due=="week" and not t<=r["delivery_date"]<=week: return False
        compared=(r["completed_at"] or "")[:10] if mode=="completed" else r["delivery_date"]
        if start and compared<start or end and compared>end: return False
        return True
    filtered=[r for r in rows if match(r)]
    key={"due":lambda r:(r["delivery_date"],r["number"]),"recent":lambda r:-r["number"],"old":lambda r:r["number"],"number":lambda r:r["number"],"customer":lambda r:norm(r["customer_name"])}.get(sort,lambda r:r["delivery_date"])
    return sorted(filtered,key=key),stats

@app.get("/api/documents")
def list_docs(kind:Literal["order","quote"]="order",mode:str="active",search:str="",status:str="",due:str="",sort:str="due",start:str="",end:str="",page:int=1,payment_status:Literal["","Pendente","Parcial","Pago"]="",u=Depends(auth)):
    if mode=="archived" and u["role"]!="admin": error("Acesso exclusivo do administrador.",403)
    with db() as c:
        rows,stats=listing(c,kind,mode,search,status,due,sort,start,end,payment_status)
        p=max(1,page); subset=rows[(p-1)*30:p*30]
        if kind=="order" and u["role"]!="admin":
            for r in subset: r["finance"]={"status":r["finance"]["status"]}
        archived_count=c.execute("SELECT count(*) FROM documents WHERE archived=1 AND deleted_at IS NULL").fetchone()[0] if u["role"]=="admin" and mode=="archived" else 0
        return {"rows":subset,"total":len(rows),"stats":stats,"page":p,"archived_count":archived_count}

@app.get("/api/export")
def export(kind:Literal["order","quote"]="order",mode:str="active",search:str="",status:str="",due:str="",sort:str="due",start:str="",end:str="",payment_status:Literal["","Pendente","Parcial","Pago"]="",u=Depends(admin)):
    with db() as c: rows,_=listing(c,kind,mode,search,status,due,sort,start,end,payment_status)
    def safe(x):
        s=str(x or "")
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    out=io.StringIO(); w=csv.writer(out,delimiter=";")
    w.writerow(["Número","Cliente","Produto","Quantidade","Prazo","Status","Pagamento","Cadastro","Conclusão"])
    for r in rows: w.writerow([tag(kind,r["number"]),safe(r["customer_name"]),safe(r["product"]),r["total_quantity"],r["delivery_date"],r["status"],r.get("finance",{}).get("status",""),r["created_at"],r["completed_at"] or ""])
    return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=mp_pedidos.csv"})

def prepare_spreadsheet(file):
    from excel_attachment import validate_xlsx
    name=Path((file.filename or "").replace(chr(92),"/")).name
    if not name.lower().endswith(".xlsx"): error("Selecione uma planilha Excel .xlsx.",422)
    name=re.sub(r"[\x00-\x1f\x7f]","",name)
    name=name[:-5][:175]+".xlsx"
    content=file.file.read(LIMIT+1)
    if not content or len(content)>LIMIT: error("Planilha deve ter até 20 MB e não pode estar vazia.",422)
    validate_xlsx(content)
    ident=uuid.uuid4().hex
    return ident,name,content

def insert_spreadsheet(c,ident,name,content,u):
    c.execute("INSERT INTO spreadsheet_files VALUES(?,?,?,?,?,?)",(ident,ident+".xlsx",name,len(content),u["id"],now()))

def link_sheet(c,id,ident,u,name):
    d=doc(c,id);permitted(d,u)
    if d["archived"]: error("Registro arquivado.",409)
    if c.execute("SELECT 1 FROM document_spreadsheets WHERE document_id=? AND spreadsheet_id=?",(id,ident)).fetchone():
        return # Reenvio de uma criação já concluída não duplica anexos.
    if c.execute("SELECT count(*) FROM document_spreadsheets WHERE document_id=?",(id,)).fetchone()[0]>=30:
        error("Limite de 30 planilhas por registro.",409)
    ts=now()
    c.execute("INSERT INTO document_spreadsheets VALUES(?,?,?)",(id,ident,ts))
    c.execute("UPDATE documents SET updated_at=?,version=version+1 WHERE id=?",(ts,id))
    log(c,id,u["id"],"planilha anexada",f"Planilha anexada: {name}.")
    if d["kind"]=="quote":
        linked=c.execute("SELECT id FROM documents WHERE quote_id=?",(id,)).fetchone()
        if linked:
            oid=linked["id"]
            if c.execute("SELECT count(*) FROM document_spreadsheets WHERE document_id=?",(oid,)).fetchone()[0]>=30:
                error("O pedido vinculado já atingiu o limite de 30 planilhas.",409)
            c.execute("INSERT INTO document_spreadsheets VALUES(?,?,?)",(oid,ident,ts))
            c.execute("UPDATE documents SET updated_at=?,version=version+1 WHERE id=?",(ts,oid))
            log(c,oid,u["id"],"planilha anexada",f"Planilha recebida do orçamento: {name}.")

def link_pending_spreadsheets(c,id,ids,u):
    if len(ids)!=len(set(ids)): error("Planilha duplicada.",422)
    for ident in ids:
        f=c.execute("SELECT * FROM spreadsheet_files WHERE id=? AND created_by=?",(ident,u["id"])).fetchone()
        if not f: error("Planilha pendente não disponível.",422)
        if c.execute("SELECT 1 FROM document_spreadsheets WHERE document_id=? AND spreadsheet_id=?",(id,ident)).fetchone(): continue
        if c.execute("SELECT 1 FROM document_spreadsheets WHERE spreadsheet_id=?",(ident,)).fetchone():
            error("Esta planilha já pertence a outro registro.",409)
        if not (UPLOADS/f["filename"]).is_file(): error("Planilha pendente não encontrada.",422)
        link_sheet(c,id,ident,u,f["original_name"])

@app.post("/api/spreadsheets/stage")
def stage_spreadsheet(file:UploadFile=File(...),u=Depends(auth)):
    """Valida e guarda um arquivo do formulário; vinculação ocorre no salvar."""
    ident,name,content=prepare_spreadsheet(file)
    target=UPLOADS/(ident+".xlsx")
    try:
        target.write_bytes(content)
        with db(True) as c:
            insert_spreadsheet(c,ident,name,content,u)
        return {"id":ident,"original_name":name,"byte_size":len(content)}
    except BaseException:
        target.unlink(missing_ok=True)
        raise

@app.post("/api/documents/{id}/spreadsheets")
def attach_spreadsheet(id:int,file:UploadFile=File(...),u=Depends(auth)):
    # Também permite anexar ao orçamento já pago, sem alterar valores comerciais.
    with db() as c:
        d=doc(c,id);permitted(d,u)
        if d["archived"]: error("Registro arquivado.",409)
    ident,name,content=prepare_spreadsheet(file)
    target=UPLOADS/(ident+".xlsx")
    try:
        target.write_bytes(content)
        with db(True) as c:
            insert_spreadsheet(c,ident,name,content,u)
            link_sheet(c,id,ident,u,name)
            return read_document(c,id)
    except BaseException:
        target.unlink(missing_ok=True)
        raise

def get_spreadsheet(c,id,sid,u):
    d=doc(c,id);permitted(d,u)
    r=c.execute("""SELECT f.* FROM document_spreadsheets ds JOIN spreadsheet_files f ON f.id=ds.spreadsheet_id
                  WHERE ds.document_id=? AND ds.spreadsheet_id=?""",(id,sid)).fetchone()
    if not r: error("Planilha não encontrada neste registro.",404)
    return dict(r)

@app.get("/api/documents/{id}/spreadsheets/{sid}/download")
def download_spreadsheet(id:int,sid:str,u=Depends(auth)):
    with db() as c: f=get_spreadsheet(c,id,sid,u)
    path=UPLOADS/f["filename"]
    if not path.is_file(): error("Arquivo não encontrado no armazenamento.",404)
    return FileResponse(path,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",filename=f["original_name"])

@app.get("/api/documents/{id}/spreadsheets/{sid}/preview")
def preview_spreadsheet(id:int,sid:str,sheet:int=0,page:int=1,colpage:int=1,u=Depends(auth)):
    from excel_attachment import preview
    with db() as c: f=get_spreadsheet(c,id,sid,u)
    path=UPLOADS/f["filename"]
    if not path.is_file(): error("Arquivo não encontrado no armazenamento.",404)
    return preview(path,sheet,page,colpage)

@app.delete("/api/documents/{id}/spreadsheets/{sid}")
def unlink_spreadsheet(id:int,sid:str,u=Depends(admin)):
    with db(True) as c:
        f=get_spreadsheet(c,id,sid,u);d=doc(c,id)
        if d["archived"]: error("Registro arquivado.",409)
        c.execute("DELETE FROM document_spreadsheets WHERE document_id=? AND spreadsheet_id=?",(id,sid))
        # Mantém o original e eventuais vínculos em outros registros.
        c.execute("UPDATE documents SET updated_at=?,version=version+1 WHERE id=?",(now(),id))
        log(c,id,u["id"],"planilha desvinculada",f"Planilha removida deste registro: {f['original_name']}.")
        return read_document(c,id)

@app.post("/api/images")
def upload(file:UploadFile=File(...),u=Depends(auth)):
    content=file.file.read(LIMIT+1)
    if len(content)>LIMIT: error("Imagem deve ter até 20 MB.",413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            im=Image.open(io.BytesIO(content))
            fmt=im.format
            if fmt not in ("JPEG","PNG","WEBP"): raise ValueError()
            im.verify()
            im=ImageOps.exif_transpose(Image.open(io.BytesIO(content)))
            im.thumbnail((600,600))
            im=im.convert("RGBA" if "A" in im.getbands() else "RGB")
    except Exception: error("Imagem inválida. Use JPG, PNG ou WEBP.",422)
    id=uuid.uuid4().hex; ext={"JPEG":"jpg","PNG":"png","WEBP":"webp"}[fmt]
    fname=id+"."+ext; thumb=id+"_thumb.webp"
    try:
        (UPLOADS/fname).write_bytes(content); im.save(UPLOADS/thumb,"WEBP",quality=85)
        with db(True) as c:
            c.execute("INSERT INTO images VALUES(?,?,?,?,?,?,?)",(id,fname,thumb,"image/"+("jpeg" if ext=="jpg" else ext),Path(file.filename or "imagem").name[:180],u["id"],now()))
    except Exception:
        (UPLOADS/fname).unlink(missing_ok=True); (UPLOADS/thumb).unlink(missing_ok=True); raise
    return {"id":id,"label":"","original_name":file.filename}
@app.get("/api/images/{id}")
def image(id:str,thumb:bool=False,u=Depends(auth)):
    with db() as c:
        r=c.execute("SELECT * FROM images WHERE id=?",(id,)).fetchone()
        if not r: error("Imagem não encontrada.",404)
        attached=c.execute("SELECT 1 FROM item_images ii JOIN items i ON i.id=ii.item_id JOIN documents d ON d.id=i.document_id WHERE ii.image_id=? AND (d.archived=0 OR ?='admin')",(id,u["role"])).fetchone()
        if not attached and r["created_by"]!=u["id"]: error("Imagem não disponível.",403)
    return FileResponse(UPLOADS/(r["thumb"] if thumb else r["filename"]),media_type="image/webp" if thumb else r["mime"])

@app.get("/api/history")
def history(search:str="",user_id:int|None=None,action:str="",start:str="",end:str="",page:int=1,u=Depends(auth)):
    with db() as c:
        sql="""SELECT l.*,u.name AS user_name,d.number,d.kind FROM logs l JOIN users u ON u.id=l.user_id LEFT JOIN documents d ON d.id=l.document_id WHERE (d.archived=0 OR d.id IS NULL OR ?='admin')"""
        args=[u["role"]]
        if user_id: sql+=" AND l.user_id=?"; args.append(user_id)
        if action: sql+=" AND l.action=?"; args.append(action)
        if search:
            num=search.strip().removeprefix("#").removeprefix("ORC-")
            if not num.isdigit(): return []
            sql+=" AND d.number=?"; args.append(int(num))
        if start: sql+=" AND substr(l.created_at,1,10)>=?"; args.append(start)
        if end: sql+=" AND substr(l.created_at,1,10)<=?"; args.append(end)
        return [dict(x) for x in c.execute(sql+" ORDER BY l.id DESC LIMIT 100 OFFSET ?",(*args,max(0,page-1)*100))]
@app.get("/api/users")
def users(u=Depends(admin)):
    with db() as c: return [dict(r) for r in c.execute("SELECT id,name,email,role,active,last_login_at FROM users ORDER BY name")]
@app.get("/api/people")
def people(u=Depends(auth)):
    with db() as c: return [dict(r) for r in c.execute("SELECT id,name FROM users ORDER BY name")]
@app.post("/api/users")
def add_user(x:UserIn,u=Depends(admin)):
    if not x.password: error("Informe a senha inicial.",422)
    name,email=validate_user(x.name,x.email,x.password)
    with db(True) as c:
        id=c.execute("INSERT INTO users(name,email,password_hash,role,active,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(name,email,hash_password(x.password),x.role,x.active,now(),now())).lastrowid
        log(c,None,u["id"],"colaborador",f"Conta cadastrada: {name}.")
        return {"id":id}
@app.put("/api/users/{id}")
def edit_user(id:int,x:UserIn,u=Depends(admin)):
    name,email=validate_user(x.name,x.email,x.password if x.password else None)
    with db(True) as c:
        r=c.execute("SELECT * FROM users WHERE id=?",(id,)).fetchone()
        if not r: error("Usuário não encontrado.",404)
        if r["role"]=="admin" and r["active"] and (not x.active or x.role!="admin"):
            if c.execute("SELECT count(*) FROM users WHERE active=1 AND role='admin'").fetchone()[0]<=1: error("Não é possível desativar o último administrador.",409)
        c.execute("UPDATE users SET name=?,email=?,role=?,active=?,updated_at=? WHERE id=?",(name,email,x.role,x.active,now(),id))
        if x.password:
            c.execute("UPDATE users SET password_hash=? WHERE id=?",(hash_password(x.password),id))
        if x.password or not x.active: c.execute("DELETE FROM sessions WHERE user_id=?",(id,))
        log(c,None,u["id"],"colaborador",f"Conta atualizada: {name}.")
    return {"ok":True}
@app.post("/api/password")
def password(x:Password,u=Depends(auth)):
    with db(True) as c:
        r=c.execute("SELECT password_hash FROM users WHERE id=?",(u["id"],)).fetchone()
        if not verify_password(x.old,r[0]): error("Senha atual incorreta.",422)
        c.execute("UPDATE users SET password_hash=?,updated_at=? WHERE id=?",(hash_password(x.new),now(),u["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?",(u["id"],))
    return {"ok":True}
@app.get("/api/settings")
def settings(u=Depends(auth)):
    with db() as c: return dict(c.execute("SELECT key,value FROM settings").fetchall())
@app.put("/api/settings")
def change_settings(x:Settings,u=Depends(admin)):
    with db(True) as c:
        c.executemany("UPDATE settings SET value=? WHERE key=?",[(v,k) for k,v in x.model_dump().items()])
        log(c,None,u["id"],"configuração","Dados comerciais atualizados.")
    return {"ok":True}

@app.get("/api/quotes/{id}/pdf")
def quote_pdf(id:int,u=Depends(auth)):
    from pdf_quote import generate
    with db() as c:
        d=read_document(c,id,False); permitted(d,u)
        if d["kind"]!="quote": error("Registro não é um orçamento.")
        cfg=dict(c.execute("SELECT key,value FROM settings").fetchall())
        result=generate(d,cfg)
    return Response(result,media_type="application/pdf",headers={"Content-Disposition":f"attachment; filename=ORC-{d['number']:04d}.pdf"})

@app.get("/api/orders/number/{number}")
def by_number(number:int,u=Depends(auth)):
    with db() as c:
        r=c.execute("SELECT * FROM documents WHERE kind='order' AND number=?",(number,)).fetchone()
        if not r: error("Pedido não encontrado.",404)
        permitted(r,u)
        return {"id":r["id"]}

# V7: somente tabelas novas, mantendo as rotas e o arquivo SQLite existentes.
import v7
v7.install(app)
import v8_finance
v8_finance.install(app)

import v9_ops
v9_ops.install(app)
