"""Financeiro V8: recebimentos informados pelo administrador, sem integração bancária."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from db import db, today, now, TZ, log
import json

def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS v8_order_terms(
      document_id INTEGER PRIMARY KEY REFERENCES documents(id),
      terms TEXT NOT NULL DEFAULT '', due_date TEXT
    );
    CREATE TABLE IF NOT EXISTS v8_receipts(
      id INTEGER PRIMARY KEY,
      document_id INTEGER NOT NULL REFERENCES documents(id),
      amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
      method TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
      received_date TEXT NOT NULL, created_at TEXT NOT NULL,
      created_by INTEGER NOT NULL REFERENCES users(id),
      request_id TEXT NOT NULL UNIQUE,
      voided_at TEXT, voided_by INTEGER REFERENCES users(id), void_reason TEXT
    );
    CREATE INDEX IF NOT EXISTS v8_receipts_doc ON v8_receipts(document_id,received_date);
    """)

def err(message, code=422): raise HTTPException(code,message)
def local_day(value):
    if not value: return None
    try:
        dt=datetime.fromisoformat(value)
        return dt.astimezone(TZ).date() if dt.tzinfo else dt.date()
    except (ValueError,TypeError): return None

def direct_summary(c,d):
    terms=c.execute("SELECT * FROM v8_order_terms WHERE document_id=?",(d["id"],)).fetchone()
    receipts=[dict(r) for r in c.execute("SELECT id,amount_cents,method,reference,received_date,voided_at,void_reason FROM v8_receipts WHERE document_id=? ORDER BY received_date DESC,id DESC",(d["id"],))]
    total=d["total_cents"]; paid=sum(r["amount_cents"] for r in receipts if not r["voided_at"])
    # Pedido sem valor registrado não deve ser classificado como quitado.
    status="Sem valor" if total==0 else "Pago" if paid>=total else "Parcial" if paid else "Pendente"
    due=terms["due_date"] if terms else None
    return {"total_cents":total,"received_cents":paid,"remaining_cents":max(0,total-paid),
            "status":status,"terms":terms["terms"] if terms else "", "due_date":due,
            "overdue":bool(total>paid and due and due<str(today())), "receipts":receipts}

def set_terms(c,id,terms,due):
    c.execute("""INSERT INTO v8_order_terms VALUES(?,?,?) ON CONFLICT(document_id)
      DO UPDATE SET terms=excluded.terms,due_date=excluded.due_date""",(id,terms,str(due) if due else None))

class Model(BaseModel): model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class Receipt(Model):
    amount_cents:StrictInt=Field(gt=0,le=10**15)
    method:str=Field(min_length=1,max_length=80)
    reference:str=Field(default="",max_length=200)
    received_date:date
    request_id:str=Field(min_length=16,max_length=80)
class Void(Model): reason:str=Field(min_length=4,max_length=300)
class Terms(Model):
    terms:str=Field(max_length=300)
    due_date:date|None=None

def dashboard(c,start,end):
    """Vendas por cadastro/contratação; caixa por data de recebimento. Sem duplicar orçamento convertido."""
    docs=[dict(r) for r in c.execute("SELECT * FROM documents ORDER BY id")]
    quotes={d["id"]:d for d in docs if d["kind"]=="quote"}
    orders=[d for d in docs if d["kind"]=="order"]
    linked={d["quote_id"]:d for d in orders if d["quote_id"]}
    qp=defaultdict(list)
    for r in c.execute("SELECT * FROM quote_payments"): qp[r["quote_id"]].append(dict(r))
    direct=defaultdict(list)
    for r in c.execute("SELECT * FROM v8_receipts WHERE voided_at IS NULL"): direct[r["document_id"]].append(dict(r))
    sales=[]; receipts=[]; unknown_legacy=0
    # Uma venda = pedido direto OU orçamento efetivamente contratado (inclui pago legado sem pedido).
    def add_order(d):
        sales.append({"id":d["id"],"number":d["number"],"kind":d["kind"],"customer":d["customer_name"],"date":local_day(d["created_at"]),"total":d["total_cents"],"archived":bool(d["archived"])})
    for d in orders:
        if not d["quote_id"]:
            add_order(d)
            for r in direct[d["id"]]:
                receipts.append({"id":d["id"],"date":local_day(r["received_date"]),"amount":r["amount_cents"],"method":r["method"]})
    for qid,q in quotes.items():
        records=qp[qid]; o=linked.get(qid)
        legacy=not records and q["status"]=="Pago"
        if not records and not legacy and not o: continue
        paid_dates=[local_day(r["paid_at"]) for r in records]
        sd=min((d for d in paid_dates if d),default=None) or (local_day(q["payment_at"]) if legacy else None) or local_day((o or q)["created_at"])
        d=o or q
        sales.append({"id":d["id"],"number":d["number"],"kind":d["kind"],"customer":q["customer_name"],"date":sd,"total":q["total_cents"],"archived":bool(d["archived"])})
        for r in records:
            receipts.append({"id":d["id"],"date":local_day(r["paid_at"]),"amount":r["amount_cents"],"method":r["method"]})
        if legacy:
            amount=q["total_cents"]
            dt=local_day(q["payment_at"])
            if dt is None: unknown_legacy+=amount
            receipts.append({"id":d["id"],"date":dt,"amount":amount,"method":q["payment_method"] or "Não informado"})
    def metrics(a,b):
        valid=[s for s in sales if s["date"] and a<=s["date"]<=b]
        cash=[r for r in receipts if r["date"] and a<=r["date"]<=b]
        q=[d for d in quotes.values() if (dt:=local_day(d["created_at"])) and a<=dt<=b]
        return {"sales_cents":sum(s["total"] for s in valid),"received_cents":sum(r["amount"] for r in cash),
            "sales_count":len(valid),"unpriced_count":sum(s["total"]==0 for s in valid),
            "quotes_count":len(q),"quotes_cents":sum(d["total_cents"] for d in q)}
    duration=(end-start).days+1
    prev_end=start-timedelta(days=1); prev_start=prev_end-timedelta(days=duration-1)
    buckets={}
    monthly=duration>45
    weekly=16<duration<=45
    def bucket(day):
        if monthly: return day.strftime("%Y-%m")
        if weekly: return (start+timedelta(days=((day-start).days//7)*7)).isoformat()
        return day.isoformat()
    cursor=start
    while cursor<=end:
        buckets.setdefault(bucket(cursor),{"label":bucket(cursor),"sales_cents":0,"received_cents":0})
        cursor+=timedelta(days=1)
    for s in sales:
        if s["date"] and start<=s["date"]<=end: buckets[bucket(s["date"])]["sales_cents"]+=s["total"]
    methods=defaultdict(int); paid_asof=defaultdict(int)
    for r in receipts:
        rd=r["date"]
        # Pagamento legado sem data: reconhecido no saldo atual, não no gráfico/período histórico.
        if (rd and rd<=end) or (not rd and end>=today()): paid_asof[r["id"]]+=r["amount"]
        if rd and start<=rd<=end:
            buckets[bucket(rd)]["received_cents"]+=r["amount"]
            methods[r["method"]]+=r["amount"]
    open_rows=[]
    for s in sales:
        if not s["date"] or s["date"]>end or s["total"]<=0: continue
        remaining=max(0,s["total"]-paid_asof[s["id"]])
        if remaining: open_rows.append({"id":s["id"],"number":s["number"],"kind":s["kind"],"archived":s["archived"],"customer":s["customer"],"date":str(s["date"]),"total_cents":s["total"],"received_cents":paid_asof[s["id"]],"remaining_cents":remaining})
    open_rows.sort(key=lambda r:(-r["remaining_cents"],r["date"]))
    ml=defaultdict(lambda:{"count":0,"gross_cents":0,"missing_price":0})
    for r in c.execute("SELECT o.*,ch.account FROM v7_market_orders o JOIN v7_channels ch USING(channel_id)"):
        try: p=json.loads(r["payload"]); dt=local_day(p.get("date"))
        except (ValueError,TypeError): continue
        if not dt or not start<=dt<=end or r["source_status"] not in (1,3,4,5,6,7): continue
        info=ml[r["account"]]; info["count"]+=1
        gross=p.get("total_cents")
        if type(gross) is int and gross>=0: info["gross_cents"]+=gross
        else: info["missing_price"]+=1
    return {"start":str(start),"end":str(end),"previous_start":str(prev_start),"previous_end":str(prev_end),
            "period":metrics(start,end),"previous":metrics(prev_start,prev_end),"series":list(buckets.values()),"granularity":"monthly" if monthly else "weekly" if weekly else "daily",
            "methods":[{"method":k,"amount_cents":v} for k,v in sorted(methods.items(),key=lambda x:-x[1])],
            "outstanding_cents":sum(r["remaining_cents"] for r in open_rows),"outstanding_count":len(open_rows),
            "outstanding":open_rows[:50],"undated_legacy_cents":unknown_legacy,
            "market":[{"account":k,**v} for k,v in sorted(ml.items())],
            "production_open":sum(not o["archived"] and not o["completed_at"] for o in orders),
            "production_completed":sum(not o["archived"] and bool(o["completed_at"]) for o in orders),
            "pending_quotes":sum(not q["archived"] and q["status"]=="Aguardando entrada" for q in quotes.values()),
            "bids":c.execute("SELECT COUNT(*) FROM v7_bids").fetchone()[0]}

def install(app):
    # Importação tardia evita referência circular com app.py.
    from app import admin,doc,read_document
    router=APIRouter(prefix="/api/v8")
    def order(c,id):
        d=doc(c,id)
        if d["kind"]!="order" or d["quote_id"]: err("Use o pagamento do orçamento vinculado.",409)
        if d["archived"]: err("Restaure o pedido antes de alterar pagamentos.",409)
        return d
    @router.get("/dashboard")
    def get_dashboard(start:date|None=None,end:date|None=None,u=Depends(admin)):
        end=end or today(); start=start or end.replace(day=1)
        if start>end or (end-start).days>730 or end>today(): err("Selecione um intervalo válido de até 731 dias, sem data futura.")
        with db() as c: return dashboard(c,start,end)
    @router.put("/orders/{id}/terms")
    def update_terms(id:int,x:Terms,u=Depends(admin)):
        with db(True) as c:
            d=order(c,id)
            set_terms(c,id,x.terms,x.due_date)
            c.execute("UPDATE documents SET version=version+1,updated_at=? WHERE id=?",(now(),id))
            log(c,id,u["id"],"condições de pagamento","Condições de pagamento atualizadas.")
            return read_document(c,id)
    @router.post("/orders/{id}/receipts")
    def add_receipt(id:int,x:Receipt,u=Depends(admin)):
        with db(True) as c:
            d=order(c,id)
            existing=c.execute("SELECT * FROM v8_receipts WHERE request_id=?",(x.request_id,)).fetchone()
            if existing:
                if existing["document_id"]!=id or existing["created_by"]!=u["id"] or any(existing[k]!=v for k,v in (("amount_cents",x.amount_cents),("method",x.method),("reference",x.reference),("received_date",str(x.received_date)))): err("Identificador do recebimento já utilizado.",409)
                return read_document(c,id)
            if x.received_date>today(): err("A data do recebimento não pode estar no futuro.")
            p=direct_summary(c,d)
            if x.amount_cents>p["remaining_cents"]: err("O valor ultrapassa o saldo. Confira o valor do pedido.",409)
            c.execute("""INSERT INTO v8_receipts(document_id,amount_cents,method,reference,received_date,created_at,created_by,request_id)
              VALUES(?,?,?,?,?,?,?,?)""",(id,x.amount_cents,x.method,x.reference,str(x.received_date),now(),u["id"],x.request_id))
            c.execute("UPDATE documents SET version=version+1,updated_at=? WHERE id=?",(now(),id))
            log(c,id,u["id"],"recebimento","Recebimento manual registrado.",new={"amount_cents":x.amount_cents,"date":str(x.received_date)})
            return read_document(c,id)
    @router.post("/orders/{id}/receipts/{rid}/void")
    def void_receipt(id:int,rid:int,x:Void,u=Depends(admin)):
        with db(True) as c:
            order(c,id)
            r=c.execute("SELECT * FROM v8_receipts WHERE id=? AND document_id=?",(rid,id)).fetchone()
            if not r: err("Recebimento não encontrado.",404)
            if not r["voided_at"]:
                c.execute("UPDATE v8_receipts SET voided_at=?,voided_by=?,void_reason=? WHERE id=?",(now(),u["id"],x.reason,rid))
                c.execute("UPDATE documents SET version=version+1,updated_at=? WHERE id=?",(now(),id))
                log(c,id,u["id"],"correção de recebimento","Registro de recebimento anulado: "+x.reason)
            return read_document(c,id)
    app.include_router(router)
