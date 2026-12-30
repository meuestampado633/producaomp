"""Testes isolados V7; nenhum acesso externo, nenhuma NF-e real."""
import os, tempfile, unittest, uuid, io
from unittest.mock import patch
from fastapi.testclient import TestClient
# Reutiliza a base temporária do teste V6 quando discover importa todos.
from test_system import tmp, payload
from db import init,db,setup_admin
from app import app
import v7,v7_olist,v7_ai
from PIL import Image
class V7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init()
        # A suíte V6 pode já ter criado um administrador.
        with db() as c: admin=c.execute("SELECT 1 FROM users WHERE email='admin@test.local'").fetchone()
        if not admin: setup_admin("Admin Teste","admin@test.local","SenhaTeste123")
        cls.c=TestClient(app);cls.c.__enter__()
        r=cls.c.post("/api/login",json={"email":"admin@test.local","password":"SenhaTeste123"})
        assert r.status_code==200,r.text
        cls.h={"x-csrf-token":r.json()["csrf"]}
    @classmethod
    def tearDownClass(cls): cls.c.__exit__(None,None,None)
    def post(self,path,data):
        r=self.c.post("/api/v7"+path,json=data,headers=self.h)
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def put(self,path,data):
        r=self.c.put("/api/v7"+path,json=data,headers=self.h)
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_migration_and_dashboard(self):
        d=self.c.post("/api/documents",headers=self.h,json=payload("quote")).json()
        v7.init();v7.init()
        self.assertEqual(self.c.get("/api/documents/"+str(d["id"])).json()["customer_name"],d["customer_name"])
        self.assertGreaterEqual(self.c.get("/api/v7/dashboard").json()["quotes"],1)
        self.assertEqual(TestClient(app).get("/api/v7/bids").status_code,401)
    def test_bid_rounding_exports_and_conversion(self):
        key=uuid.uuid4().hex
        b=self.post("/bids",{"title":"Teste edital","agency":"Órgão teste","status":"Autorizada","authorization":"Empenho 42","items":[{"key":key,"code":"9","description":"Camiseta & manga","unit":"UN","quantity":10,"source":"Página 4","selected":True,"awarded":True,"tissue":1000,"printing":200,"labor":300,"costs_reviewed":True,"offered_cents":2000}]})
        self.assertEqual(b["items"][0]["target_cents"],1949)
        id=b["id"]
        self.assertTrue(self.c.get(f"/api/v7/bids/{id}/pdf").content.startswith(b"%PDF"))
        self.assertTrue(self.c.get(f"/api/v7/bids/{id}/xlsx").content.startswith(b"PK"))
        f=io.BytesIO();Image.new("RGB",(100,100),"green").save(f,"PNG")
        with patch.object(v7_ai,"mockup",return_value=f.getvalue()):
            self.post(f"/bids/{id}/items/{key}/mockup",{})
        self.assertEqual(self.c.get(f"/api/v7/bids/{id}/items/{key}/image").status_code,200)
        r=self.post(f"/bids/{id}/convert",{"confirmation":"AUTORIZAR PRODUÇÃO","delivery_date":"2027-01-05","version":b["version"]})
        again=self.post(f"/bids/{id}/convert",{"confirmation":"AUTORIZAR PRODUÇÃO","delivery_date":"2027-01-05","version":b["version"]})
        self.assertEqual(r,again)
        o=self.c.get("/api/documents/"+str(r["order_id"])).json()
        self.assertEqual(o["total_quantity"],10);self.assertEqual(o["total_cents"],20000);self.assertIsNone(o["payment"])
    def test_market_routes_retired(self):
        self.assertEqual(self.c.get("/api/v7/market").status_code,404)
        self.assertEqual(self.c.post("/api/v7/market/sync",headers=self.h,json={"days":30}).status_code,404)
        self.assertEqual(self.c.put("/api/v7/olist/channels",headers=self.h,json={"account":"Conta","channel_id":987}).status_code,404)
        self.assertNotIn("channels",self.c.get("/api/v7/olist/status").json())
    def test_fiscal_manual_and_no_duplicate(self):
        p=payload();p["items"][0]["unit_cents"]=1000
        d=self.c.post("/api/documents",headers=self.h,json=p).json();id=d["id"]
        o={"id":54321,"numeroPedido":100,"situacao":3,"valorTotalPedido":150,"cliente":{"nome":d["customer_name"]},"itens":[]}
        calls=[]
        def remote(method,path,**kwargs):
            calls.append((method,path))
            if method=="GET":
                if path.startswith("/notas/"):return {"id":4321,"tipo":"S","situacao":1,"valor":150}
                return o
            if path.endswith("gerar-nota-fiscal"):
                self.assertEqual(kwargs["json"],{"modelo":55});o["idNotaFiscal"]=4321;return {"id":4321}
            if path.endswith("emitir"):return {"situacao":6}
            raise AssertionError(path)
        with patch.object(v7_olist,"request",side_effect=remote),patch.dict(os.environ,{"OLIST_FISCAL_ENABLED":"0"}):
            self.post(f"/fiscal/{id}/inspect",{"remote_id":54321})
            self.post(f"/fiscal/{id}/link",{"remote_id":54321,"confirmation":"VINCULAR PEDIDO"})
            r=self.c.post(f"/api/v7/fiscal/{id}/generate",headers=self.h,json={"confirmation":"GERAR NF-E"})
            self.assertEqual(r.status_code,403)
            self.assertTrue(all(m=="GET" for m,_ in calls))
            with patch.dict(os.environ,{"OLIST_FISCAL_ENABLED":"1"}):
                self.post(f"/fiscal/{id}/generate",{"confirmation":"GERAR NF-E"})
                self.assertEqual(self.c.post(f"/api/v7/fiscal/{id}/generate",headers=self.h,json={"confirmation":"GERAR NF-E"}).status_code,409)
                self.post(f"/fiscal/{id}/emit",{"confirmation":"EMITIR NF-E"})
                self.assertEqual(self.c.post(f"/api/v7/fiscal/{id}/emit",headers=self.h,json={"confirmation":"EMITIR NF-E"}).status_code,409)
            self.assertEqual(sum(m=="POST" for m,_ in calls),2)
    def test_ai_without_key_and_mock(self):
        with patch.dict(os.environ,{"OPENAI_API_KEY":""}):
            r=self.c.post("/api/v7/extract",headers=self.h,data={"mode":"commercial","text":"3 camisetas G"})
            self.assertEqual(r.status_code,503)
        r={"customer_name":"","items":[{"model":"Camiseta","sizes":[{"grade":"custom","size":"G","quantity":3}]}],"warnings":["Preço ausente"]}
        with patch.object(v7_ai,"extract",return_value=r):
            result=self.c.post("/api/v7/extract",headers=self.h,data={"mode":"commercial","text":"3 camisetas G"})
            self.assertEqual(result.json(),r)
if __name__=="__main__":unittest.main()
