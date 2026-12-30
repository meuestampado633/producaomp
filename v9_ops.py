"""V9 — estoque, costura e exclusão lógica. Todas as movimentações são transacionais."""
from collections import defaultdict
from datetime import date,timedelta
import csv,io,unicodedata,json
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict,Field,StrictInt
from db import db,now,today,log

def fail(message,code=422): raise HTTPException(code,message)
def norm(v): return " ".join("".join(ch for ch in unicodedata.normalize("NFD",str(v).casefold()) if not unicodedata.combining(ch)).split())
def key(item,model,color,size): return json.dumps([norm(v) for v in (item,model,color,size)],ensure_ascii=False)
def variant(model,color,size): return (norm(model),norm(color),norm(size))
def init(c):
    c.executescript("""
CREATE TABLE IF NOT EXISTS v9_stock(
 id INTEGER PRIMARY KEY,item TEXT NOT NULL,model TEXT NOT NULL,color TEXT NOT NULL,size TEXT NOT NULL,
 key TEXT NOT NULL UNIQUE,quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity>=0),active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v9_stock_moves(
 id INTEGER PRIMARY KEY,stock_id INTEGER NOT NULL REFERENCES v9_stock(id),document_id INTEGER REFERENCES documents(id),
 delta INTEGER NOT NULL CHECK(delta<>0),balance INTEGER NOT NULL CHECK(balance>=0),reason TEXT NOT NULL,
 user_id INTEGER NOT NULL REFERENCES users(id),created_at TEXT NOT NULL,request_id TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS v9_stock_moves_product ON v9_stock_moves(stock_id,id);
CREATE TABLE IF NOT EXISTS v9_sewing_products(
 id INTEGER PRIMARY KEY,item TEXT NOT NULL,model TEXT NOT NULL,color TEXT NOT NULL,size TEXT NOT NULL,
 key TEXT NOT NULL UNIQUE,active INTEGER NOT NULL DEFAULT 1,stock_id INTEGER REFERENCES v9_stock(id),created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v9_sewing_entries(
 id INTEGER PRIMARY KEY,product_id INTEGER NOT NULL REFERENCES v9_sewing_products(id),production_date TEXT NOT NULL,
 quantity INTEGER NOT NULL CHECK(quantity>0),operator TEXT NOT NULL,notes TEXT NOT NULL DEFAULT '',
 user_id INTEGER NOT NULL REFERENCES users(id),created_at TEXT NOT NULL,request_id TEXT NOT NULL UNIQUE,
 stock_id INTEGER REFERENCES v9_stock(id),voided_at TEXT,voided_by INTEGER REFERENCES users(id),void_reason TEXT);
CREATE INDEX IF NOT EXISTS v9_sewing_date ON v9_sewing_entries(production_date,id);
""")
    c.execute("BEGIN IMMEDIATE")
    try:
        cols={r["name"] for r in c.execute("PRAGMA table_info(sizes)")}
        if "stock_id" not in cols: c.execute("ALTER TABLE sizes ADD COLUMN stock_id INTEGER REFERENCES v9_stock(id)")
        if "stock_ignored_qty" not in cols:
            c.execute("ALTER TABLE sizes ADD COLUMN stock_ignored_qty INTEGER NOT NULL DEFAULT 0")
            # Pedidos anteriores à V9 já foram produzidos/registrados: não debitar retroativamente.
            c.execute("UPDATE sizes SET stock_ignored_qty=quantity WHERE item_id IN (SELECT i.id FROM items i JOIN documents d ON d.id=i.document_id WHERE d.kind='order')")
        if "deleted_at" not in {r["name"] for r in c.execute("PRAGMA table_info(documents)")}:
            c.execute("ALTER TABLE documents ADD COLUMN deleted_at TEXT")
        c.commit()
    except BaseException: c.rollback();raise

def stock(c,id):
    r=c.execute("SELECT * FROM v9_stock WHERE id=?",(id,)).fetchone()
    if not r: fail("Produto de estoque não encontrado.",404)
    return dict(r)
def move(c,id,delta,reason,u,document_id=None,request_id=None,allow_inactive=False):
    p=stock(c,id)
    if not p["active"] and not allow_inactive: fail("Produto de estoque inativo.",409)
    if not delta: return p["quantity"]
    balance=p["quantity"]+delta
    if balance<0:
        fail(f'Estoque insuficiente: {p["item"]} · {p["model"]} · {p["color"]} · {p["size"]}. Disponível: {p["quantity"]}; necessário: {-delta}.',409)
    if balance>10**9: fail("Saldo acima do limite de 1 bilhão de peças.")
    c.execute("UPDATE v9_stock SET quantity=?,updated_at=? WHERE id=?",(balance,now(),id))
    c.execute("INSERT INTO v9_stock_moves(stock_id,document_id,delta,balance,reason,user_id,created_at,request_id) VALUES(?,?,?,?,?,?,?,?)",(id,document_id,delta,balance,reason,u["id"],now(),request_id))
    return balance

def allocations(c,doc_id):
    return {r["stock_id"]:r["q"] for r in c.execute("""SELECT s.stock_id,SUM(s.quantity-s.stock_ignored_qty) q FROM sizes s JOIN items i ON i.id=s.item_id WHERE i.document_id=? AND s.stock_id IS NOT NULL GROUP BY s.stock_id""",(doc_id,))}
def resolve_size(c,products,item,size,previous,old_item,kind):
    """Preserva a parcela histórica não movimentada; só movimenta a diferença."""
    if size.quantity==0: return None,0
    ident=variant(item.model,item.color,size.size)
    old_same=old_item and variant(old_item["model"],old_item["color"],size.size)==ident
    prior=previous if old_same else None
    # Se a interface não manda um ID, preserve o vínculo existente se a variante não mudou.
    chosen=size.stock_id or (prior["stock_id"] if prior else None)
    if chosen:
        p=products.get(chosen)
        if not p or variant(p["model"],p["color"],p["size"])!=ident: fail("O produto vinculado não corresponde ao modelo, cor e tamanho. Selecione novamente o produto de estoque.",409)
        if not p["active"] and not (prior and prior["stock_id"]==chosen and size.quantity<=prior["quantity"]):
            fail(f'Produto inativo: {p["model"]} {p["color"]} {p["size"]}.',409)
    else:
        candidates=[p["id"] for p in products.values() if p["active"] and variant(p["model"],p["color"],p["size"])==ident]
        if len(candidates)>1: fail(f'Mais de um produto de estoque corresponde a {item.model} / {item.color} / {size.size}. Use Adicionar do estoque para selecionar o item exato.',409)
        chosen=candidates[0] if candidates else None
    if kind=="quote": return chosen,0
    ignored=min(size.quantity,prior["stock_ignored_qty"]) if prior else 0
    return chosen,ignored if chosen else size.quantity

def apply_order_delta(c,id,before,u):
    after=allocations(c,id)
    # Libere as reduções antes de aplicar novos débitos.
    changes={k:before.get(k,0)-after.get(k,0) for k in before.keys()|after.keys()}
    for k,delta in sorted(changes.items(),key=lambda x:-x[1]):
        if delta: move(c,k,delta,"Retorno por ajuste de pedido" if delta>0 else "Baixa de pedido",u,id,allow_inactive=delta>0)
def payment_status(summary):
    if summary["total_cents"]>0 and summary["received_cents"]>=summary["total_cents"]: return "Pago"
    if summary["received_cents"]>0: return "Parcial"
    return "Pendente"

class Base(BaseModel): model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class Product(Base):
    item:str=Field(min_length=1,max_length=150)
    model:str=Field(min_length=1,max_length=150)
    color:str=Field(max_length=100)
    size:str=Field(min_length=1,max_length=30)
class StockNew(Product):
    quantity:StrictInt=Field(default=0,ge=0,le=10**9)
class Active(Base): active:bool
class Adjustment(Base):
    delta:StrictInt=Field(ge=-10**9,le=10**9)
    reason:str=Field(min_length=3,max_length=200)
    request_id:str=Field(min_length=16,max_length=80)
class SewingProduct(Product):
    stock_id:int|None=None
class SewingEntry(Base):
    product_id:int
    production_date:date
    quantity:StrictInt=Field(gt=0,le=1000000)
    operator:str=Field(default="",max_length=150)
    notes:str=Field(default="",max_length=500)
    request_id:str=Field(min_length=16,max_length=80)
class Void(Base): reason:str=Field(min_length=4,max_length=200)
class DeleteOne(Base): confirmation:str
class DeleteAll(Base): confirmation:str; expected_count:StrictInt=Field(ge=0)

def sewing_report(c,start,end):
    if start>end or end>today() or (end-start).days>730: fail("Selecione intervalo válido de até 731 dias, sem datas futuras.")
    rows=[dict(r) for r in c.execute("""SELECT e.*,p.item,p.model,p.color,p.size,u.name AS registered_by FROM v9_sewing_entries e
        JOIN v9_sewing_products p ON p.id=e.product_id JOIN users u ON u.id=e.user_id WHERE production_date BETWEEN ? AND ? ORDER BY production_date DESC,e.id DESC""",(str(start),str(end)))]
    valid=[r for r in rows if not r["voided_at"]]
    products={};days=defaultdict(int)
    for r in valid:
        days[r["production_date"]]+=r["quantity"]
        p=products.setdefault(r["product_id"],{k:r[k] for k in ("item","model","color","size")}|{"quantity":0})
        p["quantity"]+=r["quantity"]
    return {"start":str(start),"end":str(end),"total":sum(r["quantity"] for r in valid),"entries":len(valid),
        "products":sorted(products.values(),key=lambda p:-p["quantity"]),"days":[{"date":d,"quantity":q} for d,q in sorted(days.items())],"rows":rows}

def install(app):
    from app import auth,admin,doc,read_document,permitted
    router=APIRouter(prefix="/api/v9")
    @router.get("/stock")
    def list_stock(u=Depends(auth)):
        with db() as c: return [dict(r) for r in c.execute("SELECT * FROM v9_stock ORDER BY active DESC,item,model,color,size")]
    @router.post("/stock")
    def create_stock(x:StockNew,u=Depends(admin)):
        with db(True) as c:
            id=c.execute("INSERT INTO v9_stock(item,model,color,size,key,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(x.item,x.model,x.color,x.size,key(x.item,x.model,x.color,x.size),now(),now())).lastrowid
            if x.quantity: move(c,id,x.quantity,"Estoque inicial",u)
            return stock(c,id)
    @router.put("/stock/{id}")
    def edit_stock(id:int,x:Product,u=Depends(admin)):
        with db(True) as c:
            p=stock(c,id)
            if variant(p["model"],p["color"],p["size"])!=variant(x.model,x.color,x.size):
                used=c.execute("SELECT 1 FROM sizes WHERE stock_id=? UNION ALL SELECT 1 FROM v9_sewing_products WHERE stock_id=? LIMIT 1",(id,id)).fetchone()
                if used: fail("Variante já utilizada. Cadastre outra variante e inative esta, se necessário.",409)
            c.execute("UPDATE v9_stock SET item=?,model=?,color=?,size=?,key=?,updated_at=? WHERE id=?",(x.item,x.model,x.color,x.size,key(x.item,x.model,x.color,x.size),now(),id))
            return stock(c,id)
    @router.put("/stock/{id}/active")
    def active_stock(id:int,x:Active,u=Depends(admin)):
        with db(True) as c:
            stock(c,id);c.execute("UPDATE v9_stock SET active=?,updated_at=? WHERE id=?",(int(x.active),now(),id));return stock(c,id)
    @router.post("/stock/{id}/adjust")
    def adjust_stock(id:int,x:Adjustment,u=Depends(admin)):
        if not x.delta: fail("Informe uma quantidade diferente de zero.")
        with db(True) as c:
            prior=c.execute("SELECT * FROM v9_stock_moves WHERE request_id=?",(x.request_id,)).fetchone()
            if prior:
                if (prior["stock_id"],prior["delta"],prior["reason"],prior["user_id"])!=(id,x.delta,x.reason,u["id"]): fail("Identificador já utilizado.",409)
            else: move(c,id,x.delta,x.reason,u,request_id=x.request_id,allow_inactive=True)
            return stock(c,id)
    @router.get("/stock/{id}/moves")
    def moves(id:int,u=Depends(auth)):
        with db() as c:
            stock(c,id)
            return [dict(r) for r in c.execute("""SELECT m.*,u.name user_name,d.number order_number FROM v9_stock_moves m JOIN users u ON u.id=m.user_id LEFT JOIN documents d ON d.id=m.document_id WHERE stock_id=? ORDER BY m.id DESC LIMIT 500""",(id,))]
    @router.get("/sewing/products")
    def list_sewing(u=Depends(auth)):
        with db() as c: return [dict(r) for r in c.execute("SELECT * FROM v9_sewing_products ORDER BY active DESC,item,model,color,size")]
    @router.post("/sewing/products")
    def create_sewing(x:SewingProduct,u=Depends(admin)):
        with db(True) as c:
            if x.stock_id:
                p=stock(c,x.stock_id)
                if not p["active"] or variant(p["model"],p["color"],p["size"])!=variant(x.model,x.color,x.size): fail("O estoque vinculado precisa ter o mesmo modelo, cor e tamanho e estar ativo.")
            id=c.execute("INSERT INTO v9_sewing_products(item,model,color,size,key,stock_id,created_at) VALUES(?,?,?,?,?,?,?)",(x.item,x.model,x.color,x.size,key(x.item,x.model,x.color,x.size),x.stock_id,now())).lastrowid
            return {"id":id}
    @router.put("/sewing/products/{id}/active")
    def active_sewing(id:int,x:Active,u=Depends(admin)):
        with db(True) as c:
            if not c.execute("SELECT 1 FROM v9_sewing_products WHERE id=?",(id,)).fetchone(): fail("Produto não encontrado.",404)
            c.execute("UPDATE v9_sewing_products SET active=? WHERE id=?",(int(x.active),id));return {"ok":True}
    @router.post("/sewing/entries")
    def create_entry(x:SewingEntry,u=Depends(auth)):
        if x.production_date>today(): fail("Não é possível lançar produção futura.")
        with db(True) as c:
            existing=c.execute("SELECT * FROM v9_sewing_entries WHERE request_id=?",(x.request_id,)).fetchone()
            if existing:
                if (existing["product_id"],existing["production_date"],existing["quantity"],existing["operator"],existing["notes"],existing["user_id"])!=(x.product_id,str(x.production_date),x.quantity,x.operator or u["name"],x.notes,u["id"]): fail("Identificador de lançamento já utilizado.",409)
                return {"id":existing["id"]}
            p=c.execute("SELECT * FROM v9_sewing_products WHERE id=? AND active=1",(x.product_id,)).fetchone()
            if not p: fail("Produto de costura não cadastrado ou inativo.",409)
            if p["stock_id"]: move(c,p["stock_id"],x.quantity,"Entrada por produção da costura",u)
            id=c.execute("INSERT INTO v9_sewing_entries(product_id,production_date,quantity,operator,notes,user_id,created_at,request_id,stock_id) VALUES(?,?,?,?,?,?,?,?,?)",(x.product_id,str(x.production_date),x.quantity,x.operator or u["name"],x.notes,u["id"],now(),x.request_id,p["stock_id"])).lastrowid
            return {"id":id}
    @router.post("/sewing/entries/{id}/void")
    def void_entry(id:int,x:Void,u=Depends(admin)):
        with db(True) as c:
            r=c.execute("SELECT * FROM v9_sewing_entries WHERE id=?",(id,)).fetchone()
            if not r: fail("Lançamento não encontrado.",404)
            if not r["voided_at"]:
                if r["stock_id"]: move(c,r["stock_id"],-r["quantity"],"Correção de produção: "+x.reason,u,allow_inactive=True)
                c.execute("UPDATE v9_sewing_entries SET voided_at=?,voided_by=?,void_reason=? WHERE id=?",(now(),u["id"],x.reason,id))
            return {"ok":True}
    @router.get("/sewing/report")
    def report(start:date|None=None,end:date|None=None,u=Depends(auth)):
        with db() as c:return sewing_report(c,start or today(),end or today())
    @router.get("/sewing/report/csv")
    def export_report(start:date,end:date,u=Depends(auth)):
        with db() as c: data=sewing_report(c,start,end)
        out=io.StringIO();w=csv.writer(out,delimiter=";")
        w.writerow(["Data","Item","Modelo","Cor","Tamanho","Quantidade","Responsável","Observações","Situação"])
        def safe(v):
            s=str(v or "");return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
        for r in data["rows"]:w.writerow([safe(r["production_date"]),safe(r["item"]),safe(r["model"]),safe(r["color"]),safe(r["size"]),r["quantity"],safe(r["operator"]),safe(r["notes"]),"Anulado" if r["voided_at"] else "Válido"])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=costura.csv"})
    @router.post("/archived/{id}/delete")
    def delete_archived(id:int,x:DeleteOne,u=Depends(admin)):
        if x.confirmation!="EXCLUIR": fail("Confirmação inválida.")
        with db(True) as c:
            d=doc(c,id)
            if not d["archived"]: fail("Somente registros arquivados podem ser excluídos.",409)
            if not d["deleted_at"]:
                c.execute("UPDATE documents SET deleted_at=?,version=version+1,updated_at=? WHERE id=?",(now(),now(),id))
                log(c,id,u["id"],"exclusão lógica","Registro excluído das listas; histórico financeiro e estoque preservados.")
        return {"ok":True}
    @router.post("/archived/delete-all")
    def delete_all(x:DeleteAll,u=Depends(admin)):
        if x.confirmation!="EXCLUIR TODOS": fail("Digite EXCLUIR TODOS.")
        with db(True) as c:
            ids=[r["id"] for r in c.execute("SELECT id FROM documents WHERE archived=1 AND deleted_at IS NULL")]
            if len(ids)!=x.expected_count: fail("A quantidade de arquivados mudou. Atualize a lista e confirme novamente.",409)
            c.executemany("UPDATE documents SET deleted_at=?,version=version+1,updated_at=? WHERE id=?",[(now(),now(),id) for id in ids])
            for id in ids: log(c,id,u["id"],"exclusão lógica","Exclusão em lote dos arquivados; histórico financeiro e estoque preservados.")
        return {"deleted":len(ids)}
    @router.get("/orders/{id}/quote.pdf")
    def order_quote(id:int,u=Depends(auth)):
        from pdf_quote import generate
        with db() as c:
            d=read_document(c,id,False);permitted(d,u)
            if d["kind"]!="order": fail("Registro não é um pedido.")
            # Se veio de orçamento, reusa o valor contratual original; nunca gera outra venda.
            if d["quote_id"]:
                d=read_document(c,d["quote_id"],False)
            else:
                d["quote_code"]="OP-"+str(d["number"]).zfill(4)
                d["payment"]=None
            cfg=dict(c.execute("SELECT key,value FROM settings"))
            content=generate(d,cfg)
        return Response(content,media_type="application/pdf",headers={"Content-Disposition":f"attachment; filename=Orcamento-OP-{id}.pdf"})
    app.include_router(router)
