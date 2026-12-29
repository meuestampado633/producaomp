"""Rotas complementares, instaladas sobre a aplicação V6."""
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from db import connect,db
from app import auth,admin,payment_summary
import v7_ai,v7_bids,v7_olist

router=APIRouter(prefix="/api/v7")
def init():
    c=connect()
    try:
        v7_bids.init(c); v7_olist.init(c)
    finally: c.close()
@router.get("/features")
def features(u=Depends(auth)): return {"ai":v7_ai.configured()}
@router.post("/extract")
def extract(mode:str=Form(...),text:str=Form(""),file:UploadFile|None=File(None),u=Depends(auth)):
    if mode=="bid" and u["role"]!="admin": raise HTTPException(403,"Acesso exclusivo do administrador.")
    return v7_ai.extract(mode,text,file)
@router.get("/dashboard")
def dashboard(u=Depends(admin)):
    with db() as c:
        rows=[dict(r) for r in c.execute("SELECT * FROM documents WHERE kind='quote' AND archived=0")]
        ps=[payment_summary(c,r) for r in rows]
        return {"quotes":len(rows),"total_cents":sum(p["total_cents"] for p in ps),"received_cents":sum(p["received_cents"] for p in ps),"remaining_confirmed_cents":sum(p["remaining_cents"] for p in ps if p["status"]=="Entrada paga"),"pending_quotes":sum(p["status"]=="Aguardando entrada" for p in ps),"orders":c.execute("SELECT COUNT(*) FROM documents WHERE kind='order' AND archived=0 AND completed_at IS NULL").fetchone()[0],"bids":c.execute("SELECT COUNT(*) FROM v7_bids").fetchone()[0],"market":c.execute("SELECT COUNT(*) FROM v7_market_orders WHERE source_status IN (1,3,4,7) AND local_status NOT IN ('Concluído','Não produzir')").fetchone()[0]}
def install(app):
    app.include_router(router); app.include_router(v7_bids.router); app.include_router(v7_olist.router)
