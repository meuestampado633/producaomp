import os,tempfile,unittest,io,uuid,concurrent.futures,re
from pathlib import Path
from datetime import date,timedelta
from PIL import Image
from fastapi.testclient import TestClient
# Isolated data directory: never uses production database.
tmp=tempfile.TemporaryDirectory()
os.environ["MP_DATA_DIR"]=tmp.name
from db import init,setup_admin,db,DONE
from app import app

def uid(): return uuid.uuid4().hex
def payload(kind="order",**kw):
    d={"kind":kind,"customer_name":"Ácademia Teste","delivery_date":str(date.today()+timedelta(days=3)),"request_id":uid(),"items":[{"model":"Dryfit","fabric":"Poliéster","unit_cents":3900 if kind=="quote" else 0,"sizes":[{"size":"P","quantity":5},{"size":"M","quantity":10}],"images":[]},{"model":"Regata","unit_cents":3000 if kind=="quote" else 0,"sizes":[{"size":"G","quantity":2}],"images":[]}]}
    d.update(kw);return d
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init();setup_admin("Admin Teste","admin@test.local","SenhaTeste123")
        cls.client=TestClient(app);cls.client.__enter__()
        r=cls.client.post("/api/login",json={"email":"admin@test.local","password":"SenhaTeste123"})
        assert r.status_code==200,r.text
        cls.headers={"x-csrf-token":r.json()["csrf"]}
        r=cls.client.post("/api/users",headers=cls.headers,json={"name":"Equipe Teste","email":"equipe@test.local","password":"SenhaTeste456","role":"colaborador"});assert r.status_code==200,r.text
        cls.worker=TestClient(app);r=cls.worker.post("/api/login",json={"email":"equipe@test.local","password":"SenhaTeste456"});assert r.status_code==200,r.text
        cls.wh={"x-csrf-token":r.json()["csrf"]}
    @classmethod
    def tearDownClass(cls): cls.client.__exit__(None,None,None)
    def create(self,p=None):
        r=self.client.post("/api/documents",headers=self.headers,json=p or payload());self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_workflow(self):
        d=self.create();id=d["id"];self.assertEqual(d["total_quantity"],17);self.assertEqual(len(d["steps"]),8);self.assertEqual(d["status"],"Atendimento")
        for n in (1,2,5):
            r=self.client.put(f"/api/documents/{id}/steps/{n}",headers=self.headers,json={"completed":True});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["status"],"Impressão");self.assertEqual(r.json()["progress"],3)
        for n in (3,4,6,7,8):r=self.worker.put(f"/api/documents/{id}/steps/{n}",headers=self.wh,json={"completed":True})
        self.assertEqual(r.json()["status"],DONE);self.assertEqual(r.json()["progress"],8)
        r=self.client.put(f"/api/documents/{id}/steps/3",headers=self.headers,json={"completed":False})
        self.assertEqual(r.json()["status"],"Impressão");self.assertIsNone(r.json()["completed_at"]);self.assertEqual(r.json()["progress"],7)
        self.assertTrue(any(l["action"]=="etapa reaberta" for l in r.json()["history"]))
    def test_quote_payment_image_separation(self):
        buf=io.BytesIO();Image.new("RGB",(100,70),"blue").save(buf,"PNG")
        im=self.client.post("/api/images",headers=self.headers,files={"file":("mockup.png",buf.getvalue(),"image/png")});self.assertEqual(im.status_code,200,im.text)
        p=payload("quote");p["items"][0]["images"]=[{"id":im.json()["id"],"label":"Frente"}];p["discount_cents"]=1001; p["items"][0]["grade"]="male"; p["items"][1]["grade"]="baby"
        q=self.create(p);self.assertEqual(q["total_cents"],63499);self.assertEqual(q["payment"]["status"],"Aguardando entrada");self.assertEqual([x["amount_cents"] for x in q["payment"]["parcels"]],[31750,31749])
        pdf=self.client.get(f"/api/quotes/{q['id']}/pdf");self.assertEqual(pdf.status_code,200,pdf.text[:200]);self.assertTrue(pdf.content.startswith(b"%PDF"))
        pay={"stage":"entry","amount_cents":31750,"method":"PIX","reference":"teste"}
        self.assertEqual(self.client.post(f"/api/quotes/{q['id']}/pay",headers=self.headers,json={**pay,"stage":"delivery","amount_cents":31749}).status_code,409)
        self.assertEqual(self.worker.post(f"/api/quotes/{q['id']}/pay",headers=self.wh,json=pay).status_code,403)
        self.assertEqual(self.client.post(f"/api/quotes/{q['id']}/pay",headers=self.headers,json={**pay,"amount_cents":1}).status_code,422)
        r=self.client.post(f"/api/quotes/{q['id']}/pay",headers=self.headers,json=pay);self.assertEqual(r.status_code,200,r.text);o=r.json()
        r2=self.client.post(f"/api/quotes/{q['id']}/pay",headers=self.headers,json=pay);self.assertEqual(r2.json()["id"],o["id"]);self.assertEqual(o["status"],"Atendimento");self.assertEqual(o["items"][0]["images"][0]["id"],im.json()["id"])
        self.assertEqual(o["payment"]["status"],"Entrada paga")
        self.assertEqual(o["payment"]["remaining_cents"],31749)
        self.assertEqual([i["grade"] for i in o["items"]],["male","baby"])
        current=self.client.get(f"/api/documents/{q['id']}").json()
        self.assertEqual(current["status"],"Entrada paga")
        self.assertEqual(current["converted_order"]["id"],o["id"])
        p["version"]=current["version"]
        self.assertEqual(self.client.put(f"/api/documents/{q['id']}",headers=self.headers,json=p).status_code,409)
        delivery={**pay,"stage":"delivery","amount_cents":31749}
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results=[pool.submit(self.client.post,f"/api/quotes/{q['id']}/pay",headers=self.headers,json=delivery) for _ in range(2)]
            for result in results:
                r=result.result();self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["id"],o["id"]);self.assertEqual(r.json()["payment"]["remaining_cents"],0)
        with db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM quote_payments WHERE quote_id=?",(q["id"],)).fetchone()[0],2)
            self.assertEqual(c.execute("SELECT count(*) FROM documents WHERE quote_id=?",(q["id"],)).fetchone()[0],1)
        self.assertEqual(self.client.get(f"/api/documents/{q['id']}").json()["status"],"Pago")
        self.assertEqual(self.worker.get(f"/api/images/{im.json()['id']}?thumb=true").status_code,200)
        s=o["items"][0]["sizes"][0]
        self.assertEqual(self.worker.put(f"/api/documents/{o['id']}/sizes/{s['id']}/separate",headers=self.wh,json={"separated":6}).status_code,422)
        r=self.worker.put(f"/api/documents/{o['id']}/sizes/{s['id']}/separate",headers=self.wh,json={"separated":5});self.assertEqual(r.json()["separated"],5)
    def test_concurrency_and_idempotence(self):
        p=payload()
        def create(client,headers,data):return client.post("/api/documents",headers=headers,json=data).json()
        with concurrent.futures.ThreadPoolExecutor(2) as e:
            a=e.submit(create,self.client,self.headers,p); b=e.submit(create,self.worker,self.wh,payload());a,b=a.result(),b.result()
        self.assertNotEqual(a["number"],b["number"])
        self.assertEqual(self.create(p)["id"],a["id"])
        id=a["id"]
        with concurrent.futures.ThreadPoolExecutor(2) as e:
            jobs=[e.submit(client.put,f"/api/documents/{id}/steps/{n}",headers=h,json={"completed":True}) for n,client,h in [(1,self.client,self.headers),(2,self.worker,self.wh)]]
            for j in jobs:self.assertEqual(j.result().status_code,200)
        r=self.client.get(f"/api/documents/{id}").json();self.assertEqual(r["progress"],2);self.assertEqual(r["status"],"Impressão")
    def test_filters_permissions_validation(self):
        d=self.create(payload(delivery_date=str(date.today()-timedelta(days=2))))
        for search in [str(d["number"]),f'{d["number"]:04d}',f'#{d["number"]:04d}',"academia"]:
            r=self.client.get("/api/documents",params={"search":search});self.assertIn(d["id"],[x["id"] for x in r.json()["rows"]])
        self.assertIn(d["id"],[x["id"] for x in self.client.get("/api/documents?due=late").json()["rows"]])
        self.assertEqual(self.worker.get("/api/users").status_code,403)
        self.assertEqual(self.worker.put(f"/api/documents/{d['id']}/archive",headers=self.wh,json={"completed":True}).status_code,403)
        self.assertEqual(self.client.put(f"/api/documents/{d['id']}/archive",json={"completed":True}).status_code,403)
        p=payload();p["items"][0]["sizes"][0]["quantity"]=-1
        self.assertEqual(self.client.post("/api/documents",headers=self.headers,json=p).status_code,422)
        p["items"][0]["sizes"][0]["quantity"]=1.5
        self.assertEqual(self.client.post("/api/documents",headers=self.headers,json=p).status_code,422)
        self.assertEqual(self.client.put(f"/api/documents/{d['id']}/archive",headers=self.headers,json={"completed":True}).status_code,200)
        self.assertEqual(self.worker.get(f"/api/documents/{d['id']}").status_code,403)
        self.assertEqual(self.client.put(f"/api/documents/{d['id']}/archive",headers=self.headers,json={"completed":False}).status_code,200)
    def test_edit_duplicate_persistence(self):
        p=payload();d=self.create(p);id=d["id"]
        p["version"]=d["version"];p["items"][0]["id"]=d["items"][0]["id"];p["items"][1]["id"]=d["items"][1]["id"];p["items"][0]["sizes"][0]["quantity"]=11
        r=self.client.put(f"/api/documents/{id}",headers=self.headers,json=p);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["total_quantity"],23)
        self.assertEqual(self.client.put(f"/api/documents/{id}",headers=self.headers,json=p).status_code,409)
        dupe=self.client.post(f"/api/documents/{id}/duplicate",headers=self.headers,json={"delivery_date":str(date.today()),"request_id":uid()});self.assertEqual(dupe.status_code,200,dupe.text);self.assertEqual(dupe.json()["progress"],0)
        with db() as c:self.assertEqual(c.execute("SELECT total_quantity FROM documents WHERE id=?",(id,)).fetchone()[0],23)
    def test_child_grade_and_legacy_paid(self):
        p=payload("quote")
        p["items"][0]["grade"]="child"
        p["items"][0]["sizes"]=[{"size":"02","quantity":2},{"size":"04","quantity":3},{"size":"16","quantity":1}]
        q=self.create(p)
        self.assertEqual([s["size"] for s in q["items"][0]["sizes"]],["02","04","16"])
        # Representação do pagamento integral realizado na versão 1.
        with db(True) as c:
            c.execute("UPDATE documents SET status='Pago',payment_cents=total_cents,payment_method='PIX' WHERE id=?",(q["id"],))
        result=self.client.get(f"/api/documents/{q['id']}").json()
        self.assertTrue(result["payment"]["legacy"])
        self.assertEqual(result["payment"]["remaining_cents"],0)
        self.assertTrue(all(p["paid"] for p in result["payment"]["parcels"]))
    def test_mixed_grades_same_product(self):
        p=payload("quote")
        p["items"]=[{"model":"Camiseta Dryfit","grade":"mixed","unit_cents":4500,"sizes":[
            {"grade":"male","size":"P","quantity":5},{"grade":"male","size":"M","quantity":3},
            {"grade":"baby","size":"P","quantity":2},{"grade":"baby","size":"M","quantity":4},
            {"grade":"child","size":"06","quantity":6}],"images":[]}]
        q=self.create(p); self.assertEqual(q["total_quantity"],20)
        self.assertEqual(q["total_cents"],90000); self.assertEqual(q["items"][0]["grade"],"mixed")
        self.assertEqual({(s["grade"],s["size"]):s["quantity"] for s in q["items"][0]["sizes"]},
            {("male","P"):5,("male","M"):3,("baby","P"):2,("baby","M"):4,("child","06"):6})
        # Duplicatas dentro da mesma grade ainda são inválidas.
        bad=payload("quote");bad["items"]=[dict(p["items"][0])]
        bad["items"][0]["sizes"]=p["items"][0]["sizes"]+[{"grade":"male","size":"P","quantity":1}]
        self.assertEqual(self.client.post("/api/documents",headers=self.headers,json=bad).status_code,422)
        pdf=self.client.get(f"/api/quotes/{q['id']}/pdf");self.assertEqual(pdf.status_code,200);self.assertTrue(pdf.content.startswith(b"%PDF"))
        result=self.client.post(f"/api/quotes/{q['id']}/pay",headers=self.headers,json={"stage":"entry","amount_cents":45000,"method":"PIX"})
        self.assertEqual(result.status_code,200,result.text);o=result.json()
        self.assertEqual(o["total_quantity"],20);self.assertEqual(o["items"][0]["grade"],"mixed")
        sizes=o["items"][0]["sizes"];male_p=next(s for s in sizes if s["grade"]=="male" and s["size"]=="P");baby_p=next(s for s in sizes if s["grade"]=="baby" and s["size"]=="P")
        r=self.worker.put(f"/api/documents/{o['id']}/sizes/{male_p['id']}/separate",headers=self.wh,json={"separated":3});self.assertEqual(r.status_code,200)
        self.assertEqual(next(s for s in r.json()["items"][0]["sizes"] if s["id"]==baby_p["id"])["separated"],0)
        # Edição não mistura as separações de P masculino com P Babylook.
        p2=payload();p2["items"]=p["items"];p2["items"][0]["id"]=o["items"][0]["id"];p2["version"]=r.json()["version"]
        edit=self.client.put(f"/api/documents/{o['id']}",headers=self.headers,json=p2)
        self.assertEqual(edit.status_code,200,edit.text)
        self.assertEqual({(s["grade"],s["size"]):s["separated"] for s in edit.json()["items"][0]["sizes"]}[("male","P")],3)
        self.assertEqual({(s["grade"],s["size"]):s["separated"] for s in edit.json()["items"][0]["sizes"]}[("baby","P")],0)
        dup=self.client.post(f"/api/documents/{o['id']}/duplicate",headers=self.headers,json={"delivery_date":str(date.today()),"request_id":uid()})
        self.assertEqual(dup.status_code,200,dup.text);self.assertEqual(dup.json()["items"][0]["grade"],"mixed");self.assertEqual(dup.json()["separated"],0)
    def test_quote_pdf_art_pages(self):
        p=payload("quote")
        p["items"]=[{"model":"Camiseta Dryfit","grade":"mixed","unit_cents":4500,"sizes":[
            {"grade":"male","size":"P","quantity":5},{"grade":"baby","size":"P","quantity":3},
            {"grade":"child","size":"06","quantity":2}],"images":[]},
            {"model":"Painel","grade":"custom","unit_cents":9000,"sizes":[{"size":"180 x 120","quantity":2}],"images":[]}]
        for idx,(dim,color) in enumerate([((800,400),"blue"),((400,800),"red"),((500,500),"green")]):
            buf=io.BytesIO();Image.new("RGB",dim,color).save(buf,"PNG")
            im=self.client.post("/api/images",headers=self.headers,files={"file":(f"arte{idx}.png",buf.getvalue(),"image/png")})
            self.assertEqual(im.status_code,200,im.text)
            p["items"][0 if idx<2 else 1]["images"].append({"id":im.json()["id"],"label":f"Arte {idx+1}"})
        q=self.create(p)
        pdf=self.client.get(f"/api/quotes/{q['id']}/pdf")
        self.assertEqual(pdf.status_code,200,pdf.text[:100])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        # Três páginas de arte/detalhes e uma página final comercial com rodapé.
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b",pdf.content)),4)
        self.assertEqual(len(re.findall(rb"/Subtype\s*/Image\b",pdf.content)),3)
    def test_excel_attachment_workflow(self):
        from openpyxl import Workbook
        from fastapi.testclient import TestClient
        wb=Workbook(); ws=wb.active;ws.title="Grade"
        ws.append(["Nome","Tamanho","Quantidade"])
        for n in range(1,62):ws.append([f"Pessoa {n:02d}","M",n])
        extra=wb.create_sheet("Observações");extra.append(["Arte","Frente"]);extra["Z2"]="Coluna distante"
        buf=io.BytesIO();wb.save(buf);wb.close();content=buf.getvalue()
        q=self.create(payload("quote"));qid=q["id"];url=f"/api/documents/{qid}/spreadsheets"
        r=self.worker.post(url,headers=self.wh,files={"file":("Detalhes.xlsx",content,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        self.assertEqual(r.status_code,200,r.text);sid=r.json()["spreadsheets"][0]["id"]
        pv=self.client.get(url+f"/{sid}/preview");self.assertEqual(pv.status_code,200,pv.text)
        self.assertEqual(pv.json()["sheets"],["Grade","Observações"])
        self.assertEqual(pv.json()["rows"][0],["Nome","Tamanho","Quantidade"]);self.assertEqual(len(pv.json()["rows"]),50)
        self.assertTrue(pv.json()["more_rows"])
        pv=self.client.get(url+f"/{sid}/preview",params={"sheet":0,"page":2});self.assertEqual(pv.json()["row_start"],51);self.assertEqual(len(pv.json()["rows"]),12)
        pv=self.client.get(url+f"/{sid}/preview",params={"sheet":1,"colpage":2});self.assertEqual(pv.json()["headers"],["Z"]);self.assertEqual(pv.json()["rows"][1],["Coluna distante"])
        self.assertEqual(self.worker.get(url+f"/{sid}/download").content,content)
        self.assertEqual(TestClient(app).get(url+f"/{sid}/download").status_code,401)
        order=self.create();self.assertEqual(self.client.get(f"/api/documents/{order['id']}/spreadsheets/{sid}/download").status_code,404)
        result=self.client.post(f"/api/quotes/{qid}/pay",headers=self.headers,json={"stage":"entry","amount_cents":q["payment"]["parcels"][0]["amount_cents"],"method":"PIX"})
        self.assertEqual(result.status_code,200,result.text);o=result.json();self.assertEqual(o["spreadsheets"][0]["id"],sid);oid=o["id"]
        self.assertEqual(self.worker.get(f"/api/documents/{oid}/spreadsheets/{sid}/preview").status_code,200)
        r=self.client.post(url,headers=self.headers,files={"file":("Posterior.xlsx",content,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(self.client.get(f"/api/documents/{oid}").json()["spreadsheets"]),2)
        self.assertEqual(self.worker.delete(url+f"/{sid}",headers=self.wh).status_code,403)
        self.assertEqual(self.client.delete(url+f"/{sid}",headers=self.headers).status_code,200)
        self.assertEqual(self.client.get(url+f"/{sid}/download").status_code,404)
        self.assertEqual(self.client.get(f"/api/documents/{oid}/spreadsheets/{sid}/download").content,content)
        self.assertEqual(self.client.post(url,headers=self.headers,files={"file":("fake.xlsx",b"not excel","application/octet-stream")}).status_code,422)
        self.assertEqual(self.client.post(url,headers=self.headers,files={"file":("fake.xls",content,"application/octet-stream")}).status_code,422)
        # Backup real deve conter o arquivo original e o SQLite.
        import subprocess,sys,zipfile
        dest=Path(tmp.name)/"backup_test"
        result=subprocess.run([sys.executable,"backup.py","--destino",str(dest)],cwd=Path(__file__).parents[1],env=os.environ,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        with zipfile.ZipFile(next(dest.glob("*.zip"))) as z:
            self.assertIn("mp.sqlite3",z.namelist());self.assertEqual(z.read(f"uploads/{sid}.xlsx"),content)
    def test_spreadsheets_from_create_and_edit_form(self):
        from openpyxl import Workbook
        wb=Workbook();wb.active.append(["Nome","Tamanho"]);wb.active.append(["Ana","P"])
        buf=io.BytesIO();wb.save(buf);wb.close();content=buf.getvalue()
        def stage(client,headers,name="Grade.xlsx"):
            r=client.post("/api/spreadsheets/stage",headers=headers,files={"file":(name,content,"application/octet-stream")})
            self.assertEqual(r.status_code,200,r.text)
            return r.json()["id"]
        self.assertEqual(TestClient(app).post("/api/spreadsheets/stage",files={"file":("Grade.xlsx",content)}).status_code,401)
        self.assertEqual(self.client.post("/api/spreadsheets/stage",headers=self.headers,files={"file":("Grade.xlsx",b"invalid")}).status_code,422)
        a=stage(self.client,self.headers,"Grade.xlsx")
        b=stage(self.client,self.headers,"Nomes.xlsx")
        foreign=stage(self.worker,self.wh,"Equipe.xlsx")
        req=payload("quote",spreadsheet_ids=[a,b])
        # Uma planilha inválida/pertencente a outro usuário não cria orçamento parcial.
        invalid={**req,"spreadsheet_ids":[a,foreign]}
        self.assertEqual(self.client.post("/api/documents",headers=self.headers,json=invalid).status_code,422)
        with db() as c:
            self.assertIsNone(c.execute("SELECT id FROM documents WHERE request_id=?",(req["request_id"],)).fetchone())
            self.assertEqual(c.execute("SELECT count(*) FROM document_spreadsheets WHERE spreadsheet_id=?",(a,)).fetchone()[0],0)
        q=self.create(req);qid=q["id"]
        self.assertEqual({f["id"] for f in q["spreadsheets"]},{a,b})
        repeat=self.create(req);self.assertEqual(repeat["id"],qid);self.assertEqual(len(repeat["spreadsheets"]),2)
        self.assertEqual(self.client.post("/api/documents",headers=self.headers,json=payload(spreadsheet_ids=[a])).status_code,409)
        # Acrescentar um novo arquivo dentro da edição preserva os anteriores.
        extra=stage(self.client,self.headers,"Extra.xlsx")
        edit=payload("quote",version=q["version"],spreadsheet_ids=[extra])
        edit["items"]=[{**i,"id":qi["id"]} for i,qi in zip(edit["items"],q["items"])]
        edit["customer_name"]="Cliente atualizado"
        r=self.client.put(f"/api/documents/{qid}",headers=self.headers,json=edit)
        self.assertEqual(r.status_code,200,r.text);q=r.json()
        self.assertEqual(q["customer_name"],"Cliente atualizado")
        self.assertEqual({f["id"] for f in q["spreadsheets"]},{a,b,extra})
        self.assertEqual(self.client.get(f"/api/documents/{qid}/spreadsheets/{extra}/download").content,content)
        pay=self.client.post(f"/api/quotes/{qid}/pay",headers=self.headers,json={"stage":"entry","amount_cents":q["payment"]["parcels"][0]["amount_cents"],"method":"PIX"})
        self.assertEqual(pay.status_code,200,pay.text)
        self.assertEqual({f["id"] for f in pay.json()["spreadsheets"]},{a,b,extra})
        # Pedido manual também aceita o anexo no próprio cadastro.
        order_file=stage(self.client,self.headers,"Pedido.xlsx")
        order=self.create(payload("order",spreadsheet_ids=[order_file]))
        self.assertEqual(order["spreadsheets"][0]["id"],order_file)
        self.assertEqual(self.client.get(f"/api/documents/{order['id']}/spreadsheets/{order_file}/preview").json()["rows"][1],["Ana","P"])
        newer=stage(self.worker,self.wh,"Complemento.xlsx")
        edit_order=payload("order",version=order["version"],spreadsheet_ids=[newer])
        edit_order["items"]=[{**i,"id":oi["id"]} for i,oi in zip(edit_order["items"],order["items"])]
        r=self.worker.put(f"/api/documents/{order['id']}",headers=self.wh,json=edit_order)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual({f["id"] for f in r.json()["spreadsheets"]},{order_file,newer})
    def test_bad_upload(self):
        r=self.client.post("/api/images",headers=self.headers,files={"file":("fake.png",b"not image","image/png")})
        self.assertEqual(r.status_code,422)
if __name__=="__main__":unittest.main(verbosity=2)
