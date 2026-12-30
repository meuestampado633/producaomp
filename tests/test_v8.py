"""V8: testes reais da API com SQLite temporário, sem dados de produção."""
import io, json, unittest
from datetime import timedelta
from PIL import Image
from fastapi.testclient import TestClient
from test_system import tmp, payload, uid
from db import db, init, today, setup_admin
from app import app
import v7, v8_finance
class V8Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init()
        with db() as c: exists=c.execute("SELECT 1 FROM users WHERE email='admin@test.local'").fetchone()
        if not exists: setup_admin("Admin Teste","admin@test.local","SenhaTeste123")
        cls.c=TestClient(app); cls.c.__enter__()
        cls.h={"x-csrf-token":cls.c.post("/api/login",json={"email":"admin@test.local","password":"SenhaTeste123"}).json()["csrf"]}
    @classmethod
    def tearDownClass(cls): cls.c.__exit__(None,None,None)
    def post(self,path,data,status=200):
        r=self.c.post("/api"+path,json=data,headers=self.h)
        self.assertEqual(r.status_code,status,r.text)
        return r.json()
    def snapshot(self,start=None,end=None):
        r=self.c.get("/api/v8/dashboard",params={"start":str(start or today()),"end":str(end or today())})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def test_direct_payment_migration_idempotent_and_history(self):
        before=self.snapshot()
        p=payload(payment_terms="50% e saldo",payment_due=str(today()+timedelta(days=5)))
        p["items"][0]["unit_cents"]=1000; p["items"][1]["unit_cents"]=500
        order=self.post("/documents",p); id=order["id"]
        self.assertEqual(order["order_payment"]["total_cents"],16000)
        self.assertEqual(order["order_payment"]["terms"],"50% e saldo")
        path=f"/v8/orders/{id}/receipts"
        payment={"request_id":uid(),"amount_cents":8000,"received_date":str(today()),"method":"PIX","reference":"teste"}
        paid=self.post(path,payment)
        self.assertEqual(paid["order_payment"]["status"],"Parcial")
        self.assertEqual(self.post(path,payment)["order_payment"]["received_cents"],8000)
        self.post(path,{**payment,"request_id":uid(),"amount_cents":8001},409)
        self.post(path,{**payment,"request_id":uid(),"received_date":str(today()+timedelta(days=1))},422)
        self.assertEqual(self.c.post("/api"+path,json=payment).status_code,403)
        for it in p["items"]: it["unit_cents"]=0
        p["version"]=paid["version"]
        self.assertEqual(self.c.put(f"/api/documents/{id}",json=p,headers=self.h).status_code,409)
        init();v7.init();init() # repetida: não apaga os recebimentos
        after=self.snapshot()
        self.assertEqual(after["period"]["sales_cents"]-before["period"]["sales_cents"],16000)
        self.assertEqual(after["period"]["received_cents"]-before["period"]["received_cents"],8000)
        self.assertEqual(after["outstanding_cents"]-before["outstanding_cents"],8000)
        rec=paid["order_payment"]["receipts"][0]
        self.post(path+"/"+str(rec["id"])+"/void",{"reason":"Lançamento incorreto"})
        self.assertEqual(self.snapshot()["period"]["received_cents"],before["period"]["received_cents"])
        d=self.c.get(f"/api/documents/{id}").json()
        self.assertEqual(d["order_payment"]["status"],"Pendente")
        self.assertTrue(d["order_payment"]["receipts"][0]["voided_at"])
    def test_quote_conversion_counts_once_and_images(self):
        before=self.snapshot()
        buffer=io.BytesIO(); Image.new("RGB",(80,60),"red").save(buffer,"PNG"); raw=buffer.getvalue()
        response=self.c.post("/api/images",headers=self.h,files={"file":("arte_original.png",raw,"image/png")})
        self.assertEqual(response.status_code,200,response.text)
        im=response.json()
        p=payload("quote");p["items"][0]["images"]=[{"id":im["id"],"label":"Referência IA"}]
        quote=self.post("/documents",p)
        self.assertEqual(self.snapshot()["period"]["sales_cents"],before["period"]["sales_cents"])
        amount=quote["payment"]["parcels"][0]["amount_cents"]
        order=self.post(f"/quotes/{quote['id']}/pay",{"stage":"entry","amount_cents":amount,"method":"PIX"})
        self.assertEqual(order["items"][0]["images"][0]["id"],im["id"])
        self.assertEqual(self.c.get("/api/images/"+im["id"]).content,raw)
        self.post(f"/v8/orders/{order['id']}/receipts",{"request_id":uid(),"amount_cents":1,"method":"PIX","received_date":str(today())},409)
        after=self.snapshot()
        self.assertEqual(after["period"]["sales_cents"]-before["period"]["sales_cents"],quote["total_cents"])
        self.assertEqual(after["period"]["received_cents"]-before["period"]["received_cents"],amount)
        self.assertEqual(after["outstanding_cents"]-before["outstanding_cents"],quote["total_cents"]-amount)
    def test_historical_received_date_and_market_not_in_local_cash(self):
        yesterday=today()-timedelta(days=1)
        before=self.snapshot(yesterday,today())
        p=payload();p["items"][0]["unit_cents"]=2000
        order=self.post("/documents",p)
        self.post(f"/v8/orders/{order['id']}/receipts",{"request_id":uid(),"amount_cents":10000,"received_date":str(yesterday),"method":"Dinheiro"})
        with db(True) as c:
            c.execute("INSERT OR IGNORE INTO v7_channels VALUES(65432,'Teste V8')")
            c.execute("INSERT INTO v7_market_orders(remote_id,channel_id,payload,source_status,updated_at) VALUES(65432,65432,?,3,?)",(json.dumps({"date":str(today()),"total_cents":5000}),str(today())))
        after=self.snapshot(yesterday,today())
        self.assertEqual(after["series"][0]["received_cents"]-before["series"][0]["received_cents"],10000)
        self.assertEqual(after["period"]["received_cents"]-before["period"]["received_cents"],10000)
        self.assertEqual(next(x for x in after["market"] if x["account"]=="Teste V8")["gross_cents"],5000)
        self.assertEqual(TestClient(app).get("/api/v8/dashboard").status_code,401)
if __name__=="__main__":unittest.main()
