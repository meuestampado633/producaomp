"""Olist ERP V3: OAuth, leitura de vendas e NF-e mediante ação manual."""
import os,time,json,hashlib,secrets,threading,io,warnings
from decimal import Decimal, InvalidOperation
from datetime import date,timedelta
from urllib.parse import urlencode,urlparse
import httpx
from cryptography.fernet import Fernet,InvalidToken
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from PIL import Image, ImageOps
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from db import db,now,today
from app import admin,auth,doc,read_document
router=APIRouter(prefix="/api/v7")
BASE="https://api.tiny.com.br/public-api/v3"
OIDC="https://accounts.tiny.com.br/realms/tiny/protocol/openid-connect"
ACCOUNTS=("Meu Estampado Vânia","Meu Estampado Claudete")
STAGES=("A conferir","A produzir","Impressão","Estampa","Costura","Separação","Pronto","Concluído","Não produzir")
REMOTE={8:"Dados incompletos",0:"Aberta",3:"Aprovada",4:"Preparando envio",1:"Faturada",7:"Pronto envio",5:"Enviada",6:"Entregue",10:"Em devolução",2:"Cancelada",9:"Não entregue"}
ELIGIBLE={3,4,1,7}
TOKEN_LOCK=threading.Lock()
SYNC_LOCK=threading.Lock()
FISCAL_LOCK=threading.Lock()
def fail(msg,code=422): raise HTTPException(code,msg)
def init(c):
    c.executescript("""
CREATE TABLE IF NOT EXISTS v7_olist_token(id INTEGER PRIMARY KEY CHECK(id=1), encrypted TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v7_olist_state(state_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v7_channels(channel_id INTEGER PRIMARY KEY, account TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS v7_market_orders(remote_id INTEGER PRIMARY KEY,channel_id INTEGER NOT NULL, payload TEXT NOT NULL, source_status INTEGER NOT NULL, local_status TEXT NOT NULL DEFAULT 'A conferir', responsible TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_products(id INTEGER PRIMARY KEY, name TEXT NOT NULL, size TEXT NOT NULL DEFAULT '', internal_sku TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS v7_product_images(product_id INTEGER PRIMARY KEY REFERENCES v7_products(id), image BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS v7_product_links(source_key TEXT PRIMARY KEY,product_id INTEGER NOT NULL REFERENCES v7_products(id));
CREATE TABLE IF NOT EXISTS v7_fiscal(document_id INTEGER PRIMARY KEY REFERENCES documents(id),remote_id INTEGER NOT NULL UNIQUE,note_id INTEGER UNIQUE, phase TEXT NOT NULL DEFAULT 'linked', updated_at TEXT NOT NULL, updated_by INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS v7_fiscal_events(id INTEGER PRIMARY KEY,document_id INTEGER NOT NULL REFERENCES documents(id),action TEXT NOT NULL,created_by INTEGER NOT NULL REFERENCES users(id),created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_olist_owner(id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL);
""")
def env_ready():
    try:
        redirect=os.environ["OLIST_REDIRECT_URI"]
        p=urlparse(redirect)
        Fernet(os.environ["OLIST_TOKEN_KEY"].encode())
        return bool(os.environ["OLIST_CLIENT_ID"] and os.environ["OLIST_CLIENT_SECRET"] and p.scheme=="https" and p.hostname and p.path=="/api/v7/olist/callback" and not p.query and not p.fragment)
    except (KeyError,ValueError): return False
def cipher(): 
    if not env_ready(): fail("Configure as variáveis Olist no servidor.",503)
    return Fernet(os.environ["OLIST_TOKEN_KEY"].encode())
def token_request(payload):
    try:
        r=httpx.post(OIDC+"/token",data={**payload,"client_id":os.environ["OLIST_CLIENT_ID"],"client_secret":os.environ["OLIST_CLIENT_SECRET"]},timeout=25)
        if r.status_code!=200: fail("Olist recusou a autenticação; reconecte o aplicativo.",502)
        data=r.json()
        if not data.get("access_token") or not data.get("refresh_token"): raise ValueError()
        return data
    except (httpx.HTTPError,ValueError): fail("Autenticação Olist indisponível.",502)
def store_token(data):
    encrypted=cipher().encrypt(json.dumps(data).encode()).decode()
    with db(True) as c:
        c.execute("INSERT INTO v7_olist_token VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET encrypted=excluded.encrypted,expires=excluded.expires",(encrypted,int(time.time())+int(data.get("expires_in",3600))))
def access_token():
    with TOKEN_LOCK:
        f=cipher()
        with db() as c: row=c.execute("SELECT * FROM v7_olist_token WHERE id=1").fetchone()
        if not row: fail("Conecte o Olist em Integrações.",503)
        try: data=json.loads(f.decrypt(row["encrypted"].encode()))
        except (InvalidToken,ValueError): fail("Credenciais ilegíveis. Reconecte com a chave correta.",503)
        if row["expires"]<=int(time.time())+120:
            data=token_request({"grant_type":"refresh_token","refresh_token":data["refresh_token"]}); store_token(data)
        return data["access_token"]
def request(method,path,raw=False,**kwargs):
    token=access_token()
    try: r=httpx.request(method,BASE+path,headers={"Authorization":"Bearer "+token},timeout=30,**kwargs)
    except httpx.HTTPError: fail("Olist indisponível. Se houve envio fiscal, confira no ERP antes de repetir.",502)
    if r.status_code==429: fail("Limite de requisições Olist. Aguarde um minuto e retome.",429)
    if r.status_code not in (200,201,204): fail("Olist respondeu HTTP "+str(r.status_code)+". Verifique permissões, dados e situação no ERP.",502)
    if raw: return r.content
    if r.status_code==204: return {}
    try: return r.json()
    except ValueError: fail("Resposta inválida do Olist.",502)
def fiscal_enabled(): return os.getenv("OLIST_FISCAL_ENABLED")=="1"
@router.get("/olist/status")
def status(u=Depends(admin)):
    with db() as c:
        linked=bool(c.execute("SELECT 1 FROM v7_olist_token").fetchone())
        channels=[dict(r) for r in c.execute("SELECT * FROM v7_channels")]
    return {"configured":env_ready(),"connected":linked and env_ready(),"fiscal_enabled":fiscal_enabled(),"channels":channels,"redirect_uri":os.getenv("OLIST_REDIRECT_URI",""),"ai_configured":bool(os.getenv("OPENAI_API_KEY"))}
@router.post("/olist/connect")
def connect(u=Depends(admin)):
    cipher()
    state=secrets.token_urlsafe(32); ts=int(time.time())
    with db(True) as c:
        c.execute("DELETE FROM v7_olist_state WHERE expires<? OR user_id=?",(ts,u["id"]))
        c.execute("INSERT INTO v7_olist_state VALUES(?,?,?)",(hashlib.sha256(state.encode()).hexdigest(),u["id"],ts+600))
    return {"url":OIDC+"/auth?"+urlencode({"client_id":os.environ["OLIST_CLIENT_ID"],"redirect_uri":os.environ["OLIST_REDIRECT_URI"],"response_type":"code","scope":"openid","state":state})}
@router.get("/olist/callback")
def callback(code:str="",state:str="",u=Depends(admin)):
    digest=hashlib.sha256(state.encode()).hexdigest()
    with db(True) as c:
        r=c.execute("SELECT * FROM v7_olist_state WHERE state_hash=? AND user_id=? AND expires>?",(digest,u["id"],int(time.time()))).fetchone()
        if not r or not code: fail("Autorização inválida ou expirada.",403)
        c.execute("DELETE FROM v7_olist_state WHERE state_hash=?",(digest,))
    # Impede substituir a conexão por outra empresa silenciosamente. Fingerprint do cliente da integração.
    with TOKEN_LOCK:
        data=token_request({"grant_type":"authorization_code","code":code,"redirect_uri":os.environ["OLIST_REDIRECT_URI"]})
        # Vincula esta instalação ao mesmo usuário/aplicativo Olist.
        try:
            import base64
            claims=json.loads(base64.urlsafe_b64decode(data["access_token"].split(".")[1]+"==="))
            sub=str(claims["sub"])
        except Exception: fail("Não foi possível identificar a conta Olist.",502)
        fingerprint=hashlib.sha256((os.environ["OLIST_CLIENT_ID"]+"|"+sub).encode()).hexdigest()
        with db(True) as c:
            prev=c.execute("SELECT fingerprint FROM v7_olist_owner WHERE id=1").fetchone()
            if prev and prev[0]!=fingerprint: fail("Conexão pertence a outro usuário Olist. Utilize o administrador original.",409)
            c.execute("INSERT OR IGNORE INTO v7_olist_owner VALUES(1,?)",(fingerprint,))
        store_token(data)
    return RedirectResponse("/?integracoes=1",303)
class Base(BaseModel): model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class Channel(Base):
    account:Literal["Meu Estampado Vânia","Meu Estampado Claudete"]
    channel_id:int=Field(gt=0)
@router.put("/olist/channels")
def channel(x:Channel,u=Depends(admin)):
    with db(True) as c:
        current=c.execute("SELECT * FROM v7_channels WHERE account=?",(x.account,)).fetchone()
        if current and current["channel_id"]!=x.channel_id and c.execute("SELECT 1 FROM v7_market_orders WHERE channel_id=?",(current["channel_id"],)).fetchone():
            fail("Conta já possui pedidos. Não altere o ID sem revisão de migração.",409)
        if c.execute("SELECT 1 FROM v7_channels WHERE channel_id=? AND account<>?",(x.channel_id,x.account)).fetchone(): fail("Canal associado a outra conta.",409)
        c.execute("DELETE FROM v7_channels WHERE account=?",(x.account,));c.execute("INSERT INTO v7_channels VALUES(?,?)",(x.channel_id,x.account))
    return {"ok":True}
def integer(v):
    try: return int(v)
    except (ValueError,TypeError): return None
def clean(v,n=500): return str(v or "")[:n]
def cents(v):
    try: return int((Decimal(str(v))*100).quantize(Decimal("1")))
    except (ValueError,InvalidOperation,TypeError): return None
def source_summary(o):
    e=o.get("ecommerce") or {}
    return {"id":integer(e.get("id")),"name":clean(e.get("nome")),"channel":clean(e.get("canalVenda"))}
def normalize_order(o,channel_id):
    items=[]
    for it in o.get("itens") or []:
        p=it.get("produto") or {}; pid=integer(p.get("id")); sku=clean(p.get("sku"),150); desc=clean(p.get("descricao"),1000); extra=clean(it.get("infoAdicional"),1000)
        # Identidade conservadora: não agrupa produtos sem identificador estável.
        key=hashlib.sha256(json.dumps([channel_id,pid,sku,desc,extra],ensure_ascii=False).encode()).hexdigest() if pid or sku else ""
        items.append({"product_id":pid,"sku":sku,"description":desc,"additional":extra,"quantity":clean(it.get("quantidade"),40),"unit_cents":cents(it.get("valorUnitario")),"source_key":key})
    e=o.get("ecommerce") or {}; tr=o.get("transportador") or {}
    shipping=" ".join(clean((tr.get(k) or {}).get("nome")) for k in ("formaEnvio","formaFrete"))
    full=any(word in shipping.casefold() for word in ("full","fulfillment"))
    return {"number":clean(o.get("numeroPedido")),"external":clean(e.get("numeroPedidoEcommerce") or e.get("numeroPedidoCanalVenda")),"deadline":clean(o.get("dataLimiteDespacho"),40),"date":clean(o.get("data"),40),"total_cents":cents(o.get("valorTotalPedido")),"shipping":shipping,"full":full,"items":items}
class Sync(Base):
    days:int=Field(default=14,ge=1,le=90)
    offset:int=Field(default=0,ge=0,le=100000)
@router.post("/market/sync")
def sync(x:Sync,u=Depends(admin)):
    if not SYNC_LOCK.acquire(blocking=False): fail("Sincronização em andamento.",409)
    try:
        # Limite 1 listagem + até 15 detalhes por clique; sem leitura/escrita automática.
        data=request("GET","/pedidos",params={"dataInicial":str(today()-timedelta(days=x.days)),"dataFinal":str(today()),"limit":15,"offset":x.offset,"orderBy":"desc"})
        rows=data.get("itens")
        if not isinstance(rows,list): fail("Formato de listagem inesperado; consulte a documentação da conta.",502)
        with db() as c: mapped={r["channel_id"]:r["account"] for r in c.execute("SELECT * FROM v7_channels")}
        found={}; updated=0
        for o in rows:
            src=source_summary(o); cid=src["id"]; rid=integer(o.get("id"))
            if cid: found[cid]=src
            if not rid or cid not in mapped: continue
            detail=request("GET",f"/pedidos/{rid}")
            if source_summary(detail)["id"]!=cid: continue
            remote=integer(detail.get("situacao"))
            if remote not in REMOTE: continue
            payload=normalize_order(detail,cid)
            with db(True) as c:
                old=c.execute("SELECT * FROM v7_market_orders WHERE remote_id=?",(rid,)).fetchone()
                stage="A conferir"
                if old:
                    if old["channel_id"]!=cid: fail("Pedido mudou de canal; revise a associação.",409)
                    stage=old["local_status"]
                    if json.loads(old["payload"])["items"]!=payload["items"] and stage not in ("Não produzir","Concluído"): stage="A conferir"
                c.execute("""INSERT INTO v7_market_orders(remote_id,channel_id,payload,source_status,local_status,updated_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(remote_id) DO UPDATE SET payload=excluded.payload,source_status=excluded.source_status,local_status=excluded.local_status,updated_at=excluded.updated_at""",(rid,cid,json.dumps(payload,ensure_ascii=False),remote,stage,now()))
            updated+=1
        return {"updated":updated,"channels":list(found.values()),"next_offset":x.offset+len(rows) if len(rows)==15 else None}
    finally: SYNC_LOCK.release()
@router.get("/market")
def market(u=Depends(auth)):
    with db() as c:
        orders=[]
        products=[dict(r) for r in c.execute("SELECT p.*,EXISTS(SELECT 1 FROM v7_product_images im WHERE im.product_id=p.id) AS has_image FROM v7_products p ORDER BY name")]
        links={r["source_key"]:r["product_id"] for r in c.execute("SELECT * FROM v7_product_links")}
        for r in c.execute("SELECT o.*,c.account FROM v7_market_orders o JOIN v7_channels c USING(channel_id) ORDER BY updated_at DESC LIMIT 2000"):
            d=dict(r); p=json.loads(d.pop("payload")); d.update(p,remote_label=REMOTE.get(d["source_status"],"Desconhecido"))
            d["eligible"]=d["source_status"] in ELIGIBLE and not d["full"]
            for i in d["items"]: i["mapped_product"]=links.get(i["source_key"])
            orders.append(d)
        return {"orders":orders,"products":products,"stages":STAGES}
class MarketUpdate(Base):
    stage:str
    responsible:str=Field(default="",max_length=150)
@router.put("/market/{id}")
def stage(id:int,x:MarketUpdate,u=Depends(auth)):
    if x.stage not in STAGES: fail("Etapa inválida.")
    with db(True) as c:
        r=c.execute("SELECT * FROM v7_market_orders WHERE remote_id=?",(id,)).fetchone()
        if not r: fail("Pedido não encontrado.",404)
        if x.stage not in ("A conferir","Não produzir") and (r["source_status"] not in ELIGIBLE or json.loads(r["payload"])["full"]):
            fail("Venda não elegível para produção interna. Confira no Olist.",409)
        c.execute("UPDATE v7_market_orders SET local_status=?,responsible=? WHERE remote_id=?",(x.stage,x.responsible,id))
    return {"ok":True}
class Product(Base):
    name:str=Field(min_length=1,max_length=200)
    size:str=Field(default="",max_length=100)
@router.post("/market/products")
def product(x:Product,u=Depends(admin)):
    with db(True) as c:
        sku="MP-"+secrets.token_hex(5).upper()
        id=c.execute("INSERT INTO v7_products(name,size,internal_sku) VALUES(?,?,?)",(x.name,x.size,sku)).lastrowid
    return {"id":id,"sku":sku}

@router.post("/market/products/{id}/image")
def product_image(id:int,file:UploadFile=File(...),u=Depends(admin)):
    raw=file.file.read(10*1024*1024+1)
    if not raw or len(raw)>10*1024*1024: fail("Imagem vazia ou maior que 10 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as src:
                if src.format not in ("JPEG","PNG","WEBP"): raise ValueError()
                im=ImageOps.exif_transpose(src).convert("RGB");im.thumbnail((700,700))
                b=io.BytesIO(); im.save(b,"JPEG",quality=85)
    except Exception: fail("Imagem inválida.")
    with db(True) as c:
        if not c.execute("SELECT 1 FROM v7_products WHERE id=?",(id,)).fetchone(): fail("Produto não encontrado.",404)
        c.execute("INSERT INTO v7_product_images VALUES(?,?) ON CONFLICT(product_id) DO UPDATE SET image=excluded.image",(id,b.getvalue()))
    return {"ok":True}
@router.get("/market/products/{id}/image")
def product_image_get(id:int,u=Depends(auth)):
    with db() as c: r=c.execute("SELECT image FROM v7_product_images WHERE product_id=?",(id,)).fetchone()
    if not r: fail("Imagem não encontrada.",404)
    return Response(r[0],media_type="image/jpeg")
class Link(Base):
    source_key:str=Field(pattern="^[a-f0-9]{64}$")
    product_id:int=Field(gt=0)
@router.put("/market/products/link")
def link(x:Link,u=Depends(admin)):
    with db(True) as c:
        if not c.execute("SELECT 1 FROM v7_products WHERE id=?",(x.product_id,)).fetchone(): fail("Produto não encontrado.",404)
        if not any(i["source_key"]==x.source_key for r in c.execute("SELECT payload FROM v7_market_orders") for i in json.loads(r[0])["items"]): fail("Origem não encontrada.",404)
        c.execute("INSERT INTO v7_product_links VALUES(?,?) ON CONFLICT(source_key) DO UPDATE SET product_id=excluded.product_id",(x.source_key,x.product_id))
    return {"ok":True}

# Fiscal: nenhuma função é chamada pela baixa, criação, duplicação ou etapas.
def order_local(id):
    with db() as c:
        d=read_document(c,id,False)
    if d["kind"]!="order" or d["archived"]: fail("A emissão exige pedido de produção ativo.",409)
    return d
def order_remote(id): return request("GET",f"/pedidos/{id}")
def note_id(o): return integer((o.get("notaFiscal") or {}).get("id") or o.get("idNotaFiscal")) or None
def fiscal_row(id):
    with db() as c: r=c.execute("SELECT * FROM v7_fiscal WHERE document_id=?",(id,)).fetchone()
    if not r: fail("Vincule primeiro o pedido de venda do Olist.",409)
    return dict(r)
def fiscal_event(id,action,u,phase=None,nid=None):
    with db(True) as c:
        c.execute("INSERT INTO v7_fiscal_events(document_id,action,created_by,created_at) VALUES(?,?,?,?)",(id,action,u["id"],now()))
        if phase:
            c.execute("UPDATE v7_fiscal SET phase=?,note_id=COALESCE(?,note_id),updated_at=?,updated_by=? WHERE document_id=?",(phase,nid,now(),u["id"],id))
def summary_order(o):
    return {"id":o.get("id"),"number":o.get("numeroPedido"),"customer":clean((o.get("cliente") or {}).get("nome")),
        "total_cents":cents(o.get("valorTotalPedido")),"status":o.get("situacao"),"market":source_summary(o),"note_id":note_id(o),
        "items":[{"description":clean((i.get("produto") or {}).get("descricao")),"quantity":i.get("quantidade"),"unit_cents":cents(i.get("valorUnitario"))} for i in o.get("itens") or []]}
class RemoteOrder(Base): remote_id:int=Field(gt=0)
@router.post("/fiscal/{id}/inspect")
def inspect(id:int,x:RemoteOrder,u=Depends(admin)):
    d=order_local(id)
    o=order_remote(x.remote_id)
    return {"local":{"customer":d["customer_name"],"total_cents":d["total_cents"],"quantity":d["total_quantity"],"items":[{"description":i["model"],"quantity":sum(s["quantity"] for s in i["sizes"]),"unit_cents":i["unit_cents"]} for i in d["items"]]},"remote":summary_order(o)}
class FiscalLink(RemoteOrder):
    confirmation:Literal["VINCULAR PEDIDO"]
@router.post("/fiscal/{id}/link")
def fiscal_link(id:int,x:FiscalLink,u=Depends(admin)):
    d=order_local(id); o=order_remote(x.remote_id)
    if integer(o.get("id"))!=x.remote_id: fail("ID divergente.")
    if d["total_cents"]<=0 or cents(o.get("valorTotalPedido"))!=d["total_cents"]: fail("Valor do pedido local deve coincidir com Olist e ser positivo.",409)
    if integer(o.get("situacao")) in (2,8,10,9): fail("Pedido Olist sem situação válida para faturamento.",409)
    with db(True) as c:
        r=c.execute("SELECT * FROM v7_fiscal WHERE document_id=?",(id,)).fetchone()
        if r and r["remote_id"]!=x.remote_id: fail("Pedido já vinculado. Não será substituído.",409)
        c.execute("INSERT OR IGNORE INTO v7_fiscal(document_id,remote_id,note_id,phase,updated_at,updated_by) VALUES(?,?,?,?,?,?)",(id,x.remote_id,note_id(o),"linked",now(),u["id"]))
        r=c.execute("SELECT * FROM v7_fiscal WHERE document_id=?",(id,)).fetchone()
        if not r or r["remote_id"]!=x.remote_id: fail("Venda ou nota já vinculada a outro pedido.",409)
    fiscal_event(id,"vinculado",u)
    return {"ok":True}
def note_summary(n):
    return {k:n.get(k) for k in ("id","numero","serie","situacao","tipo","chaveAcesso","dataEmissao","valor","idNaturezaOperacao","cliente","itens")}
@router.get("/fiscal/{id}")
def fiscal_status(id:int,u=Depends(admin)):
    order_local(id)
    with db() as c: r=c.execute("SELECT * FROM v7_fiscal WHERE document_id=?",(id,)).fetchone()
    if not r: return {"linked":False,"enabled":fiscal_enabled()}
    r=dict(r); o=order_remote(r["remote_id"]); nid=note_id(o)
    if r["note_id"] and nid!=r["note_id"]: fail("Nota vinculada no Olist mudou. Confira manualmente.",409)
    if nid and not r["note_id"]:
        fiscal_event(id,"nota encontrada no ERP",u,"external",nid); r=fiscal_row(id)
    n=request("GET",f"/notas/{nid}") if nid else None
    return {"linked":True,"enabled":fiscal_enabled(),"remote":summary_order(o),"phase":r["phase"],"note_id":nid,"note":note_summary(n) if n else None}
class FiscalConfirm(Base):
    confirmation:Literal["GERAR NF-E","EMITIR NF-E"]
def check_totals(id,o):
    d=order_local(id)
    if not d["total_cents"] or cents(o.get("valorTotalPedido"))!=d["total_cents"]: fail("Valores divergentes; revise o pedido.",409)
    if source_summary(o)["id"]: fail("Venda de marketplace: use a rotina fiscal do Olist, evitando duplicidade.",409)
    if integer(o.get("situacao")) not in ELIGIBLE: fail("Situação de venda não elegível.",409)
@router.post("/fiscal/{id}/generate")
def generate(id:int,x:FiscalConfirm,u=Depends(admin)):
    if not fiscal_enabled(): fail("Emissão fiscal desativada no servidor.",403)
    if x.confirmation!="GERAR NF-E": fail("Confirmação inválida.")
    with FISCAL_LOCK:
        r=fiscal_row(id); o=order_remote(r["remote_id"]); check_totals(id,o)
        if note_id(o) or r["note_id"]: fail("Já há nota vinculada; atualize a consulta.",409)
        if r["phase"]!="linked": fail("Tentativa anterior registrada. Confira no ERP; não reenviamos automaticamente.",409)
        fiscal_event(id,"solicitação de geração",u,"generation_pending")
        n=request("POST",f"/pedidos/{r['remote_id']}/gerar-nota-fiscal",json={"modelo":55})
        nid=integer(n.get("id"))
        if nid: fiscal_event(id,"geração retornou ID",u,"draft",nid)
        return {"ok":True,"message":"Solicitação realizada. Consulte a nota antes de autorizar."}
@router.post("/fiscal/{id}/emit")
def emit(id:int,x:FiscalConfirm,u=Depends(admin)):
    if not fiscal_enabled(): fail("Emissão fiscal desativada no servidor.",403)
    if x.confirmation!="EMITIR NF-E": fail("Confirmação inválida.")
    with FISCAL_LOCK:
        r=fiscal_row(id); o=order_remote(r["remote_id"]); check_totals(id,o); nid=note_id(o)
        if not nid or r["note_id"]!=nid or r["phase"]!="draft": fail("Nota não conferida ou tentativa prévia. Consulte o ERP.",409)
        n=request("GET",f"/notas/{nid}")
        if str(n.get("situacao"))!="1" or n.get("tipo")!="S": fail("Somente NF-e de saída pendente pode ser autorizada.",409)
        fiscal_event(id,"autorização solicitada",u,"emit_pending")
        n=request("POST",f"/notas/{nid}/emitir",json={"enviarEmail":False})
        fiscal_event(id,"resultado Olist "+str(n.get("situacao"))[:20],u,"submitted")
        return {"status":n.get("situacao"),"message":"Solicitação realizada. Confira a situação da SEFAZ no Olist."}
@router.get("/fiscal/{id}/xml")
def xml(id:int,u=Depends(admin)):
    order_local(id); r=fiscal_row(id); o=order_remote(r["remote_id"]); nid=note_id(o)
    if not nid or r["note_id"]!=nid: fail("Nota não vinculada.",409)
    n=request("GET",f"/notas/{nid}/xml"); raw=n.get("xmlNfe")
    if not isinstance(raw,str) or not raw.strip(): fail("XML ainda não disponível.",409)
    return Response(raw,media_type="application/xml",headers={"Content-Disposition":f'attachment; filename="nfe-{nid}.xml"'})

@router.get("/fiscal/{id}/danfe")
def danfe(id:int,u=Depends(admin)):
    order_local(id); r=fiscal_row(id); o=order_remote(r["remote_id"]); nid=note_id(o)
    if not nid or r["note_id"]!=nid: fail("Nota não vinculada.",409)
    content=request("GET",f"/notas/{nid}/comprovante",raw=True,params={"format":"pdf","layout":"P"})
    if not content.startswith(b"%PDF"): fail("DANFE ainda não disponível.",409)
    return Response(content,media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="danfe-{nid}.pdf"'})
