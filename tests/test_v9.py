"""V9 — estoque, costura, pagamentos, arquivos e PDF, com SQLite temporário."""
import io, unittest
from datetime import timedelta
from PIL import Image
from fastapi.testclient import TestClient
from test_system import tmp,payload,uid
from db import db,init,today,setup_admin
from app import app
class V9Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init()
        with db() as c: exists=c.execute("SELECT 1 FROM users WHERE email='admin@test.local'").fetchone()
        if not exists: setup_admin("Admin Teste","admin@test.local","SenhaTeste123")
        cls.c=TestClient(app); cls.c.__enter__()
        cls.h={"x-csrf-token":cls.c.post("/api/login",json={"email":"admin@test.local","password":"SenhaTeste123"}).json()["csrf"]}
    @classmethod
    def tearDownClass(cls): cls.c.__exit__(None,None,None)
    def request(self,method,path,body=None,status=200):
        r=self.c.request(method,"/api"+path,headers=self.h,json=body)
        self.assertEqual(r.status_code,status,r.text);return r.json()
    def stock(self,qty=10):
        return self.request("POST","/v9/stock",{"item":"Camiseta","model":"V9-"+uid(),"color":"Azul","size":"M","quantity":qty})
    def order(self,p,qty,kind="order",**kw):
        return payload(kind,items=[{"model":p["model"],"color":p["color"],"unit_cents":1000,"sizes":[{"size":p["size"],"quantity":qty}],"images":[]}],**kw)
    def balance(self,id):return next(p["quantity"] for p in self.c.get("/api/v9/stock").json() if p["id"]==id)
    def test_stock_transaction_edits_idempotence_and_persistence(self):
        p=self.stock();id=p["id"];body=self.order(p,6)
        d=self.request("POST","/documents",body)
        self.assertEqual(self.balance(id),4)
        self.assertEqual(self.request("POST","/documents",body)["id"],d["id"])
        self.assertEqual(self.balance(id),4)
        # Insufficient stock must roll back the order, including sequence and any other stock movement.
        other=self.stock();invalid=self.order(other,5)
        invalid["items"]+=self.order(p,5)["items"]
        self.request("POST","/documents",invalid,409);self.assertEqual(self.balance(id),4);self.assertEqual(self.balance(other["id"]),10)
        body["version"]=d["version"];body["items"][0]["id"]=d["items"][0]["id"];body["items"][0]["sizes"][0]["quantity"]=8
        d=self.request("PUT","/documents/"+str(d["id"]),body);self.assertEqual(self.balance(id),2)
        body["version"]=d["version"];body["items"][0]["sizes"][0]["quantity"]=3
        d=self.request("PUT","/documents/"+str(d["id"]),body);self.assertEqual(self.balance(id),7)
        init();self.assertEqual(self.balance(id),7)
        self.assertEqual(len(self.c.get(f"/api/v9/stock/{id}/moves").json()),4)
    def test_quote_conversion_stock_and_pdf(self):
        p=self.stock();body=self.order(p,4,"quote")
        raw=io.BytesIO();Image.new("RGB",(70,50),"blue").save(raw,"PNG")
        im=self.c.post("/api/images",headers=self.h,files={"file":("art.png",raw.getvalue(),"image/png")}).json()
        body["items"][0]["images"]=[{"id":im["id"],"label":"Frente"}]
        q=self.request("POST","/documents",body);self.assertEqual(self.balance(p["id"]),10)
        o=self.request("POST",f"/quotes/{q['id']}/pay",{"stage":"entry","amount_cents":2000,"method":"PIX"})
        self.assertEqual(self.balance(p["id"]),6)
        rows=self.c.get("/api/documents",params={"search":str(o["number"]),"payment_status":"Parcial"}).json()["rows"]
        self.assertEqual(rows[0]["thumbnail"],im["id"])
        pdf=self.c.get(f"/api/v9/orders/{o['id']}/quote.pdf");self.assertEqual(pdf.status_code,200,pdf.text[:200]);self.assertTrue(pdf.content.startswith(b"%PDF"))
        direct=self.request("POST","/documents",self.order(p,1,payment_terms="PIX"))
        pdf=self.c.get(f"/api/v9/orders/{direct['id']}/quote.pdf");self.assertEqual(pdf.status_code,200,pdf.text[:200])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.request("POST",f"/v8/orders/{direct['id']}/receipts",{"request_id":uid(),"amount_cents":1000,"method":"PIX","received_date":str(today())})
        self.assertIn(direct["id"],[r["id"] for r in self.c.get("/api/documents",params={"search":str(direct["number"]),"payment_status":"Pago"}).json()["rows"]])
    def test_sewing_reporting_stock_and_void(self):
        p=self.stock(0);product=self.request("POST","/v9/sewing/products",{k:p[k] for k in ("item","model","color","size")}|{"stock_id":p["id"]})
        e={"product_id":product["id"],"production_date":str(today()),"quantity":7,"operator":"Costureira V9","notes":"Teste","request_id":uid()}
        one=self.request("POST","/v9/sewing/entries",e)
        self.assertEqual(self.request("POST","/v9/sewing/entries",e),one)
        self.assertEqual(self.balance(p["id"]),7)
        r=self.c.get("/api/v9/sewing/report",params={"start":str(today()-timedelta(days=6)),"end":str(today())}).json()
        self.assertEqual(next(z["quantity"] for z in r["products"] if z["model"]==p["model"]),7)
        self.assertEqual(self.c.get("/api/v9/sewing/report/csv",params={"start":str(today()),"end":str(today())}).status_code,200)
        self.request("POST",f"/v9/sewing/entries/{one['id']}/void",{"reason":"Correção de contagem"})
        self.assertEqual(self.balance(p["id"]),0)
        self.request("POST","/v9/sewing/entries",{**e,"request_id":uid(),"production_date":str(today()+timedelta(days=1))},422)
    def test_archived_removal_keeps_money_and_stock(self):
        p=self.stock();o=self.request("POST","/documents",self.order(p,3))
        self.request("POST",f"/archived/{o['id']}/delete",{"confirmation":"EXCLUIR"},404)
        self.request("POST",f"/v9/archived/{o['id']}/delete",{"confirmation":"EXCLUIR"},409)
        self.request("PUT",f"/documents/{o['id']}/archive",{"completed":True})
        before=self.c.get("/api/v8/dashboard",params={"start":str(today()),"end":str(today())}).json()["period"]["sales_cents"]
        self.request("POST",f"/v9/archived/{o['id']}/delete",{"confirmation":"EXCLUIR"})
        self.assertNotIn(o["id"],[r["id"] for r in self.c.get("/api/documents?mode=archived").json()["rows"]])
        self.assertEqual(self.balance(p["id"]),7)
        self.assertEqual(self.c.get("/api/v8/dashboard",params={"start":str(today()),"end":str(today())}).json()["period"]["sales_cents"],before)
        self.request("PUT",f"/documents/{o['id']}/archive",{"completed":False},409)
        q=self.request("POST","/documents",self.order(p,1,"quote"))
        self.request("PUT",f"/documents/{q['id']}/archive",{"completed":True})
        count=self.c.get("/api/documents?mode=archived").json()["archived_count"]
        self.request("POST","/v9/archived/delete-all",{"confirmation":"EXCLUIR TODOS","expected_count":count+1},409)
        self.assertEqual(self.request("POST","/v9/archived/delete-all",{"confirmation":"EXCLUIR TODOS","expected_count":count})["deleted"],count)
        self.assertEqual(self.c.get("/api/documents?mode=archived").json()["archived_count"],0)
    def test_old_order_no_retroactive_debit(self):
        p={"model":"Pré-V9-"+uid(),"color":"Branco","size":"M"}
        body=self.order(p,5);o=self.request("POST","/documents",body)
        p=self.request("POST","/v9/stock",{**p,"item":"Camiseta","quantity":10})
        body["version"]=o["version"];body["items"][0]["id"]=o["items"][0]["id"]
        body["items"][0]["sizes"][0]["quantity"]=7
        self.request("PUT",f"/documents/{o['id']}",body)
        self.assertEqual(self.balance(p["id"]),8)
if __name__=="__main__":unittest.main()
