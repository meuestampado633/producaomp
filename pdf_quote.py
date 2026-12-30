"""Orçamento A4: imagem e detalhes por item; resumo e rodapé somente no fim."""
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, PageBreak, NextPageTemplate,
    Paragraph, Spacer, Table, TableStyle, Image as PDFImage,
)
from PIL import Image, ImageOps
from db import UPLOADS
from reportlab.lib.enums import TA_RIGHT, TA_CENTER

# Texto comercial fornecido pelo responsável pela Estamparia MP.
FOOTNOTES=(
    ("Aprovação de Arte:", "É de inteira responsabilidade do cliente a conferência de textos, medidas, cores e posicionamento antes da aprovação final. Após o aceite da arte, não nos responsabilizamos por eventuais erros ou alterações solicitadas posteriormente."),
    ("Desistência/Arrependimento:", "Por se tratar de produto personalizado e confeccionado exclusivamente sob encomenda (sem possibilidade de revenda a terceiros), em caso de desistência após o início da produção ou compra de insumos, não haverá devolução do valor pago a título de entrada/sinal — procedimento amparado pelos princípios da boa-fé objetiva e do equilíbrio contratual (art. 422 do Código Civil e art. 4º, III, do Código de Defesa do Consumidor), que afastam a aplicação irrestrita do direito de arrependimento (art. 49 do CDC) para itens personalíssimos."),
    ("Variação de Tonalidade:", "Em pedidos de reposição ou reimpressão realizados após o período de 90 dias, não garantimos fidelidade exata de cor nem nos responsabilizamos por eventuais diferenças de tonalidade decorrentes de variações de lotes de insumos (tintas, filmes, papéis ou tecidos)."),
)
GRADE_NAMES={"male":"Masculino","baby":"Babylook","child":"Infantil","custom":"Personalizada"}

def money(c): return "R$ "+f"{c/100:,.2f}".replace(",","X").replace(".",",").replace("X",".")
def datebr(d): return "/".join(str(d).split("-")[::-1]) if d else "A combinar"

def artwork(im_info,max_width,max_height):
    """Prioriza a imagem original; mantém proporção e transparência sobre branco."""
    ident=im_info["id"]
    # Os IDs de anexos são gerados pelo servidor e os arquivos usam estes nomes.
    candidates=[UPLOADS/(ident+"."+ext) for ext in ("jpg","png","webp")]
    candidates.append(UPLOADS/(ident+"_thumb.webp"))
    for source in candidates:
        if not source.is_file(): continue
        try:
            with Image.open(source) as image:
                image=ImageOps.exif_transpose(image).convert("RGBA")
                # Reduz somente para a resolução de impressão do A4 (~300 dpi).
                image.thumbnail((2300,3000), Image.Resampling.LANCZOS)
                canvas=Image.new("RGB",image.size,"white")
                canvas.paste(image,mask=image.getchannel("A"))
                width,height=canvas.size
                data=BytesIO(); canvas.save(data,"JPEG",quality=94,subsampling=0); data.seek(0)
                scale=min(max_width/width,max_height/height)
                return PDFImage(data,width=width*scale,height=height*scale,hAlign="CENTER")
        except (OSError,ValueError): continue
    return None

def generate(d,cfg):
    buff=BytesIO(); page_w,page_h=A4
    margin=38; width=page_w-2*margin; top=page_h-margin; bottom=35
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name="SmallMP",fontSize=9,leading=12,textColor=colors.HexColor("#334155")))
    styles.add(ParagraphStyle(name="TotalMP",fontSize=18,leading=24,alignment=TA_RIGHT,textColor=colors.HexColor("#10243b")))
    styles.add(ParagraphStyle(name="RedNote",fontName="Helvetica",fontSize=8.5,leading=11.4,textColor=colors.HexColor("#B91C1C"),spaceAfter=5))
    styles.add(ParagraphStyle(name="ArtTitle",fontName="Helvetica-Bold",fontSize=19,leading=23,textColor=colors.HexColor("#10243b")))
    styles.add(ParagraphStyle(name="ArtMeta",fontSize=10,leading=14,textColor=colors.HexColor("#475569")))
    styles.add(ParagraphStyle(name="TableHead",fontName="Helvetica-Bold",fontSize=9,leading=12,textColor=colors.HexColor("#1e3a5f")))
    styles.add(ParagraphStyle(name="ArtUnavailable",fontSize=13,leading=17,alignment=TA_CENTER,textColor=colors.HexColor("#64748b")))
    def p(s,typ="Normal"): return Paragraph(escape(str(s)).replace("\n","<br/>"),styles[typ])
    def height(parts):
        # Estimate includes all spacing; conservative margin prevents image pushing item details.
        return sum(part.wrap(width,top-bottom)[1]+part.getSpaceBefore()+part.getSpaceAfter() for part in parts)
    def standard_table(rows,col_widths):
        t=Table(rows,colWidths=col_widths,hAlign="LEFT",repeatRows=1,splitInRow=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#e2e8f0")),
            ("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,-1),.5,colors.HexColor("#cbd5e1")),
            ("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4)]))
        return t
    code=d.get("quote_code") or "ORC-"+str(d["number"]).zfill(4)
    notes=[Paragraph(f"<b>{j}. {escape(title)}</b> {escape(body)}",styles["RedNote"]) for j,(title,body) in enumerate(FOOTNOTES,1)]
    note_heights=[note.wrap(width,page_h)[1] for note in notes]
    footer_height=sum(note_heights)+5*(len(notes)-1)
    final_bottom=bottom+footer_height+20
    def page_number(canvas,doc):
        canvas.saveState();canvas.setFillColor(colors.HexColor("#64748b"));canvas.setFont("Helvetica",8)
        canvas.drawString(margin,17,code)
        canvas.drawRightString(page_w-margin,17,f"Página {doc.page}")
        canvas.restoreState()
    def draw_footer(canvas,doc):
        page_number(canvas,doc)
        canvas.saveState()
        y=bottom+footer_height
        canvas.setStrokeColor(colors.HexColor("#B91C1C"));canvas.setLineWidth(.65)
        canvas.line(margin,y+9,page_w-margin,y+9)
        for note,h in zip(notes,note_heights):
            y-=h;note.drawOn(canvas,margin,y);y-=5
        canvas.restoreState()
    doc=BaseDocTemplate(buff,pagesize=A4,leftMargin=margin,rightMargin=margin,topMargin=margin,bottomMargin=margin,title=f"Orçamento {code}",author=cfg["company"])
    doc.addPageTemplates([
        PageTemplate(id="items",frames=[Frame(margin,bottom,width,top-bottom,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=page_number),
        PageTemplate(id="final",frames=[Frame(margin,final_bottom,width,top-final_bottom,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=draw_footer),
    ])
    def header(title,subtitle=None):
        parts=[p(cfg["company"]+" • "+code,"ArtMeta"),Spacer(1,7),p(title,"ArtTitle"),Spacer(1,7)]
        if subtitle: parts.append(p(subtitle,"ArtMeta"))
        parts.append(p("Cliente: "+d["customer_name"]+(" · "+d["customer_company"] if d["customer_company"] else ""),"ArtMeta"))
        parts.append(p("Emissão: "+datebr(d["created_at"][:10])+"  •  Validade: "+datebr(d["valid_until"])+"  •  Entrega: "+datebr(d["delivery_date"]),"ArtMeta"))
        parts.append(Spacer(1,12))
        return parts
    def item_details(i,complementary=False):
        qty=sum(s["quantity"] for s in i["sizes"])
        specs=[f"{label}: {i[key]}" for label,key in [("Tecido","fabric"),("Cor","color"),("Impressão","printing"),("Acabamento","finishing")] if i[key]]
        parts=[Spacer(1,10),p("Informações do item"+(" — referência da arte complementar" if complementary else ""),"Heading3")]
        if specs: parts.extend([p(" | ".join(specs),"SmallMP"),Spacer(1,6)])
        columns=[]
        for key,label in GRADE_NAMES.items():
            sizes=[s for s in i["sizes"] if s["quantity"] and (s.get("grade") or i.get("grade","custom"))==key]
            if sizes:
                columns.append((f"{label} ({sum(s['quantity'] for s in sizes)})",sizes))
        if columns:
            rows=[[p(label,"TableHead") for label,_ in columns]]
            for index in range(max(len(sizes) for _,sizes in columns)):
                rows.append([p(f"{sizes[index]['size']} — {sizes[index]['quantity']} pç.","SmallMP") if index<len(sizes) else p("","SmallMP") for _,sizes in columns])
            parts += [standard_table(rows,[width/len(columns)]*len(columns)),Spacer(1,8)]
        if complementary:
            parts.append(p(f"Quantidade do item: {qty} peças. Arte complementar, não representa um novo produto.","SmallMP"))
        else:
            parts.append(p(f"Quantidade: {qty} peças  •  Unitário: {money(i['unit_cents'])}  •  Subtotal: {money(qty*i['unit_cents'])}","TableHead"))
        return parts
    content=[];subtotal=0
    for j,i in enumerate(d["items"],1):
        subtotal+=sum(s["quantity"] for s in i["sizes"])*i["unit_cents"]
        images=i["images"] or [None]
        for k,im in enumerate(images,1):
            if content: content.append(PageBreak())
            complementary=k>1
            label=(im.get("label") if im else None) or ("Arte principal" if k==1 else f"Arte complementar {k-1}")
            sub=f"{label} • Imagem {k} de {len(images)}" if im else "Produto sem imagem anexada"
            head=header(f"Item {j} — {i['model']}",sub)
            details=item_details(i,complementary)
            content.extend(head)
            if im is not None:
                # Use all available area while reserving space for the item's list and pricing.
                fit=max(180,top-bottom-height(head)-height(details)-20)
                image=artwork(im,width-4,min(fit,510))
                if image is not None: content.append(image)
                else: content.append(p("Imagem indisponível no armazenamento.","ArtUnavailable"))
            content.extend(details)
    # General comments may be lengthy; keep them on an ordinary page if needed,
    # so the only page template with the red footer is guaranteed to be last.
    general=[]
    if d["notes"]: general += [p("Observações","Heading3"),p(d["notes"],"SmallMP")]
    if cfg["quote_terms"]: general += [p("Condições comerciais","Heading3"),p(cfg["quote_terms"],"SmallMP")]
    final=header("Resumo do orçamento")
    contact=" | ".join(v for v in [cfg["phone"],cfg["email"],cfg["address"]] if v)
    if contact:final += [p(contact,"SmallMP"),Spacer(1,12)]
    final += [p(f"Quantidade total: {d['total_quantity']} peças"),p(f"Subtotal: {money(subtotal)}  |  Desconto: {money(d['discount_cents'])}","SmallMP"),
        p("TOTAL: "+money(d["total_cents"]),"TotalMP"),Spacer(1,12)]
    payment=d.get("payment")
    if payment:
        final.append(p("CONDIÇÕES DE PAGAMENTO — 50% NA ENTRADA / 50% NA ENTREGA","Heading3"))
        rows=[[p("Parcela","TableHead"),p("Valor","TableHead"),p("Situação","TableHead")]]
        for part in payment["parcels"]:
            rows.append([p(part["label"]),p(money(part["amount_cents"])),p("Pago" if part["paid"] else "Pendente")])
        rows += [[p("Total recebido"),p(money(payment["received_cents"])),p(payment["status"])],
                 [p("Saldo a receber"),p(money(payment["remaining_cents"])),p("")]]
        final.extend([standard_table(rows,[215,145,width-360]),Spacer(1,8)])
    direct=d.get("order_payment")
    if direct:
        final.extend([p("Condições de pagamento","Heading3"),p(direct.get("terms") or "A combinar","SmallMP"),
            p("Vencimento: "+datebr(direct.get("due_date")),"SmallMP"),p("Recebido: "+money(direct["received_cents"])+"  |  Saldo: "+money(direct["remaining_cents"]),"SmallMP")])
    if general and height(final+general)>top-final_bottom-30:
        if content:content.append(PageBreak())
        content+=header("Observações e condições comerciais")+general
    else: final+=general
    if content:content.extend([NextPageTemplate("final"),PageBreak()])
    else:doc._firstPageTemplateIndex=1
    content.extend(final)
    doc.build(content); return buff.getvalue()
