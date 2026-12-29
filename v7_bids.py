"""Licitações: custos em centavos e autorização explícita para produção."""
import io, json, uuid
from decimal import Decimal, ROUND_CEILING
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from db import db, now
from app import admin, auth, Document, create_doc, read_document
import v7_ai
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, PageBreak
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from xml.sax.saxutils import escape
from PIL import Image

router=APIRouter(prefix="/api/v7/bids")
class Base(BaseModel): model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class BidItem(Base):
    key:str=Field(pattern="^[a-f0-9]{32}$")
    code:str=Field(max_length=80)
    description:str=Field(min_length=1,max_length=7000)
    unit:str=Field(default="UN",max_length=60)
    quantity:StrictInt=Field(ge=0,le=1000000)
    reference_cents:StrictInt|None=Field(default=None,ge=0,le=1000000000)
    source:str=Field(default="",max_length=300)
    selected:bool=False
    awarded:bool=False
    # Todos são custos por unidade, inclusive frete rateado.
    tissue:StrictInt=Field(default=0,ge=0,le=1000000000)
    printing:StrictInt=Field(default=0,ge=0,le=1000000000)
    labor:StrictInt=Field(default=0,ge=0,le=1000000000)
    finishing:StrictInt=Field(default=0,ge=0,le=1000000000)
    packaging:StrictInt=Field(default=0,ge=0,le=1000000000)
    freight:StrictInt=Field(default=0,ge=0,le=1000000000)
    other:StrictInt=Field(default=0,ge=0,le=1000000000)
    costs_reviewed:bool=False
    offered_cents:StrictInt|None=Field(default=None,ge=0,le=1000000000)
class Bid(Base):
    title:str=Field(min_length=1,max_length=250)
    agency:str=Field(default="",max_length=250)
    reference:str=Field(default="",max_length=150)
    status:Literal["Em análise","Proposta preparada","Proposta enviada","Adjudicada","Empenho recebido","Autorizada","Não vencida"]="Em análise"
    authorization:str=Field(default="",max_length=2000)
    tax_bp:StrictInt=Field(default=600,ge=0,le=9900)
    commission_bp:StrictInt=Field(default=200,ge=0,le=9900)
    margin_bp:StrictInt=Field(default=1500,ge=0,le=9900)
    items:list[BidItem]=Field(default_factory=list,max_length=100)
    version:int|None=None
class Convert(Base):
    delivery_date:date
    confirmation:Literal["AUTORIZAR PRODUÇÃO"]
    version:int
def init(c):
    c.executescript("""
CREATE TABLE IF NOT EXISTS v7_bids(id INTEGER PRIMARY KEY, payload TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_by INTEGER NOT NULL REFERENCES users(id), updated_at TEXT NOT NULL, order_id INTEGER UNIQUE REFERENCES documents(id));
CREATE TABLE IF NOT EXISTS v7_bid_images(bid_id INTEGER NOT NULL REFERENCES v7_bids(id), item_key TEXT NOT NULL, image BLOB NOT NULL, content_type TEXT NOT NULL, PRIMARY KEY(bid_id,item_key));
""")
def validate(x):
    if x.tax_bp+x.commission_bp+x.margin_bp>=10000: raise HTTPException(422,"Imposto + comissão + margem devem ser inferiores a 100%.")
    if len(set(i.key for i in x.items))!=len(x.items): raise HTTPException(422,"Itens duplicados.")
    if any(i.awarded and not i.selected for i in x.items): raise HTTPException(422,"Selecione o item antes de marcar adjudicação.")
def get(c,id):
    row=c.execute("SELECT * FROM v7_bids WHERE id=?",(id,)).fetchone()
    if not row: raise HTTPException(404,"Licitação não encontrada.")
    return row,Bid.model_validate_json(row["payload"])
def calc(i,x):
    cost=sum(getattr(i,k) for k in ("tissue","printing","labor","finishing","packaging","freight","other"))
    denom=10000-x.tax_bp-x.commission_bp-x.margin_bp
    price=int((Decimal(cost)*10000/denom).to_integral_value(rounding=ROUND_CEILING)) if i.costs_reviewed and cost>0 else None
    offered=i.offered_cents if i.offered_cents is not None else price
    profit=(Decimal(offered)*(10000-x.tax_bp-x.commission_bp)/10000-cost) if offered is not None else None
    return {"cost_cents":cost,"target_cents":price,"sale_total_cents":offered*i.quantity if offered is not None else None,
            "profit_cents":int(profit*i.quantity) if profit is not None else None}
def render(c,row,x):
    imgs={r[0] for r in c.execute("SELECT item_key FROM v7_bid_images WHERE bid_id=?",(row["id"],))}
    data=x.model_dump(exclude={"version"}); data.update(id=row["id"],version=row["version"],order_id=row["order_id"],updated_at=row["updated_at"])
    for d,i in zip(data["items"],x.items):
        d.update(calc(i,x),has_image=i.key in imgs)
    return data
@router.get("")
def listing(u=Depends(admin)):
    with db() as c:
        return [render(c,r,Bid.model_validate_json(r["payload"])) for r in c.execute("SELECT * FROM v7_bids ORDER BY updated_at DESC,id DESC LIMIT 500")]
@router.get("/{id}")
def detail(id:int,u=Depends(admin)):
    with db() as c:
        r,x=get(c,id); return render(c,r,x)
@router.post("")
def add(x:Bid,u=Depends(admin)):
    validate(x)
    with db(True) as c:
        id=c.execute("INSERT INTO v7_bids(payload,created_by,updated_at) VALUES(?,?,?)",(x.model_dump_json(exclude={"version"}),u["id"],now())).lastrowid
        r,y=get(c,id); return render(c,r,y)
@router.put("/{id}")
def edit(id:int,x:Bid,u=Depends(admin)):
    validate(x)
    with db(True) as c:
        r,old=get(c,id)
        if r["order_id"]: raise HTTPException(409,"Licitação já convertida; preserve a proposta contratada.")
        if r["version"]!=x.version: raise HTTPException(409,"Registro alterado. Reabra a licitação.")
        c.execute("UPDATE v7_bids SET payload=?,version=version+1,updated_at=? WHERE id=?",(x.model_dump_json(exclude={"version"}),now(),id))
        # Imagens de itens removidos/trocados não podem ser confundidas com novos.
        old_desc={i.key:i.description for i in old.items}
        valid={i.key for i in x.items if old_desc.get(i.key)==i.description}
        for im in c.execute("SELECT item_key FROM v7_bid_images WHERE bid_id=?",(id,)).fetchall():
            if im[0] not in valid: c.execute("DELETE FROM v7_bid_images WHERE bid_id=? AND item_key=?",(id,im[0]))
        r,y=get(c,id); return render(c,r,y)
@router.post("/{id}/items/{key}/mockup")
def generate(id:int,key:str,u=Depends(admin)):
    with db() as c:
        r,x=get(c,id); ver=r["version"]
        i=next((i for i in x.items if i.key==key),None)
        if not i: raise HTTPException(404,"Item não encontrado.")
        if r["order_id"]: raise HTTPException(409,"Licitação já convertida.")
    raw=v7_ai.mockup(i.description)
    # Normaliza imagem: segura e portátil no backup SQLite.
    with Image.open(io.BytesIO(raw)) as im:
        b=io.BytesIO(); im.convert("RGB").save(b,"JPEG",quality=90); raw=b.getvalue()
    with db(True) as c:
        r,x=get(c,id)
        if r["version"]!=ver or r["order_id"]: raise HTTPException(409,"Registro alterado; imagem não foi vinculada.")
        c.execute("INSERT INTO v7_bid_images VALUES(?,?,?,?) ON CONFLICT(bid_id,item_key) DO UPDATE SET image=excluded.image,content_type=excluded.content_type",(id,key,raw,"image/jpeg"))
        return {"ok":True}
@router.get("/{id}/items/{key}/image")
def get_image(id:int,key:str,u=Depends(admin)):
    with db() as c: r=c.execute("SELECT image,content_type FROM v7_bid_images WHERE bid_id=? AND item_key=?",(id,key)).fetchone()
    if not r: raise HTTPException(404,"Mockup não encontrado.")
    return Response(r[0],media_type=r[1])
@router.post("/{id}/convert")
def convert(id:int,x:Convert,u=Depends(admin)):
    with db(True) as c:
        r,b=get(c,id)
        if r["order_id"]: return {"order_id":r["order_id"]}
        if r["version"]!=x.version: raise HTTPException(409,"Registro alterado. Reabra a licitação.")
        if b.status!="Autorizada" or not b.authorization.strip() or not b.agency: raise HTTPException(422,"Informe órgão e autorização/empenho; marque Autorizada.")
        selected=[i for i in b.items if i.selected and i.awarded]
        if not selected or any(i.quantity<=0 or not i.costs_reviewed or not i.offered_cents for i in selected):
            raise HTTPException(422,"Confira quantidade, custo e preço contratado de todos os itens adjudicados.")
        d=Document(kind="order",customer_name=b.agency[:200],delivery_date=x.delivery_date,notes=("Licitação "+b.title+" | "+b.reference+"\nAutorização: "+b.authorization)[:5000],
            request_id="licitacao-"+str(id).zfill(16),items=[{"model":("Item "+i.code+" - "+i.description)[:150],"notes":i.description[:3800]+"\nFonte: "+i.source[:180],"grade":"custom","sizes":[{"grade":"custom","size":i.unit[:30] or "UN","quantity":i.quantity}],"unit_cents":i.offered_cents} for i in selected])
        order_id=create_doc(c,d,u)
        c.execute("UPDATE v7_bids SET order_id=?,version=version+1,updated_at=? WHERE id=?",(order_id,now(),id))
        return {"order_id":order_id}
def reais(c): return "Não informado" if c is None else "R$ "+f"{c/100:,.2f}".replace(",","X").replace(".",",").replace("X",".")
def safe_cell(value): return "'"+value if isinstance(value,str) and value.startswith(("=","+","-","@","\t","\r")) else value
@router.get("/{id}/xlsx")
def xlsx(id:int,u=Depends(admin)):
    with db() as c: r,b=get(c,id)
    wb=Workbook(); ws=wb.active; ws.title="Cotação"
    ws.append(["Licitação",safe_cell(b.title),"Órgão",safe_cell(b.agency)])
    ws.append(["Imposto",b.tax_bp/10000,"Comissão",b.commission_bp/10000,"Margem",b.margin_bp/10000])
    for k in (2,4,6): ws.cell(2,k).number_format="0.00%"
    ws.append(["Item","Descrição","Fonte","Unidade","Qtd","Participar","Adjudicado","Referência R$","Tecido","Impressão","Mão de obra","Acabamento","Embalagem","Frete","Outros","Custo/un","Preço-alvo/un","Proposta/un","Total proposta","Lucro estimado"])
    for i in b.items:
        a=calc(i,b); vals=[i.code,i.description,i.source,i.unit,i.quantity,"SIM" if i.selected else "NÃO","SIM" if i.awarded else "NÃO"]
        vals += [v/100 if v is not None else None for v in [i.reference_cents,i.tissue,i.printing,i.labor,i.finishing,i.packaging,i.freight,i.other,a["cost_cents"],a["target_cents"],i.offered_cents,a["sale_total_cents"],a["profit_cents"]]]
        ws.append([safe_cell(v) for v in vals])
    for cell in ws[3]: cell.font=Font(bold=True,color="FFFFFF"); cell.fill=PatternFill("solid",fgColor="162A45")
    for column in ws.columns:
        ws.column_dimensions[column[0].column_letter].width=42 if column[0].column==2 else 18
    ws.freeze_panes="F4"; ws.auto_filter.ref=f"A3:T{ws.max_row}"
    for row in ws.iter_rows(min_row=4,min_col=8,max_col=20):
        for cell in row: cell.number_format='"R$" #,##0.00'
    f=io.BytesIO(); wb.save(f)
    return Response(f.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":f'attachment; filename="licitacao-{id}.xlsx"'})
@router.get("/{id}/pdf")
def pdf(id:int,u=Depends(admin)):
    with db() as c:
        r,b=get(c,id)
        imgs={r[0]:r[1] for r in c.execute("SELECT item_key,image FROM v7_bid_images WHERE bid_id=?",(id,))}
    f=io.BytesIO(); styles=getSampleStyleSheet()
    p=lambda s,style="BodyText": Paragraph(escape(str(s)).replace("\n","<br/>"),styles[style])
    story=[p("ESTAMPARIA MP • Catálogo de proposta","Title"),p(b.title,"Heading1"),p("Órgão: "+b.agency),p("Referência: "+b.reference),p("Mockups ilustrativos. As especificações contratuais prevalecem."),Spacer(1,16)]
    selected=[i for i in b.items if i.selected]
    if not selected: story.append(p("Nenhum item selecionado."))
    for i in selected:
        story += [PageBreak(),p("Item "+i.code,"Heading1")]
        if i.key in imgs:
            im=RLImage(io.BytesIO(imgs[i.key]),width=340,height=340); story.append(im); story.append(p("Imagem ilustrativa gerada por IA."))
        story += [p(i.description),p("Fonte: "+i.source),p(f"Quantidade: {i.quantity} {i.unit}"),p("Preço unitário proposto: "+reais(i.offered_cents))]
    SimpleDocTemplate(f,pagesize=A4,title="Catálogo Estamparia MP").build(story)
    return Response(f.getvalue(),media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="licitacao-{id}.pdf"'})
