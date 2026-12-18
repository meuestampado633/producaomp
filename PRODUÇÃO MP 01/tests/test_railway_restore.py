import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from railway_restore import restore_initial

BASE = Path(__file__).resolve().parents[1]
def run_python(source, data, *args):
    env={**os.environ,"MP_DATA_DIR":str(data),"MP_SECURE_COOKIE":"1"}
    return subprocess.run([sys.executable,"-c",source,*map(str,args)],cwd=BASE,env=env,check=True,capture_output=True,text=True)

class TestRailwayMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.old=cls.root/"local"
        run_python("""
from db import init,setup_admin
from app import app
from fastapi.testclient import TestClient
from PIL import Image
from openpyxl import Workbook
from datetime import date,timedelta
import io,uuid
init()
setup_admin('Admin','admin@test.local','SenhaTeste123')
with TestClient(app,base_url='https://test.local') as c:
 login=c.post('/api/login',json={'email':'admin@test.local','password':'SenhaTeste123'})
 assert login.status_code==200
 h={'x-csrf-token':login.json()['csrf']}
 b=io.BytesIO();Image.new('RGB',(100,80),'blue').save(b,'PNG')
 r=c.post('/api/images',headers=h,files={'file':('camiseta.png',b.getvalue(),'image/png')});assert r.status_code==200,r.text
 image=r.json()['id']
 wb=Workbook();wb.active.append(['Nome','Tamanho']);wb.active.append(['Ana','P'])
 b=io.BytesIO();wb.save(b);wb.close()
 r=c.post('/api/spreadsheets/stage',headers=h,files={'file':('Grade.xlsx',b.getvalue())});assert r.status_code==200,r.text
 sheet=r.json()['id']
 p={'kind':'quote','customer_name':'Cliente de teste','delivery_date':str(date.today()+timedelta(days=7)),
 'request_id':uuid.uuid4().hex,'spreadsheet_ids':[sheet],
 'items':[{'model':'Dryfit','unit_cents':4000,'sizes':[{'grade':'male','size':'P','quantity':3},{'grade':'baby','size':'M','quantity':5}],'images':[{'id':image}]}]}
 q=c.post('/api/documents',json=p,headers=h);assert q.status_code==200,q.text
 q=q.json();r=c.post(f"/api/quotes/{q['id']}/pay",headers=h,json={'stage':'entry','amount_cents':16000,'method':'PIX'})
 assert r.status_code==200,r.text
 assert r.json()['spreadsheets'][0]['id']==sheet
 """,cls.old)
        env={**os.environ,"MP_DATA_DIR":str(cls.old)}
        p=subprocess.run([sys.executable,"backup.py","--destino",str(cls.root/"backups")],env=env,cwd=BASE,check=True,capture_output=True,text=True)
        cls.archive=Path(p.stdout.strip().splitlines()[-1])
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
    def test_restore_full_existing_documents_and_restart(self):
        volume=self.root/"volume-success";volume.mkdir()
        active=volume/"mp_producao"
        restore_initial(volume,active,self.archive)
        test="""
from app import app
from db import db
from fastapi.testclient import TestClient
with db() as c:
 assert c.execute('SELECT count(*) FROM users').fetchone()[0]==1
 assert c.execute('SELECT count(*) FROM documents').fetchone()[0]==2
 assert c.execute('SELECT count(*) FROM quote_payments').fetchone()[0]==1
 # Sessões antigas não podem ser utilizadas; elas são removidas durante a importação.
with TestClient(app,base_url='https://test.local') as c:
 assert c.get('/health').status_code==200
 pre=c.post('/api/login',json={'email':'admin@test.local','password':'SenhaTeste123'})
 assert pre.status_code==200,pre.text
 assert 'Secure' in pre.headers['set-cookie'] and 'HttpOnly' in pre.headers['set-cookie']
 q=c.get('/api/documents/1').json();o=c.get('/api/documents/2').json()
 assert q['total_quantity']==8 and o['total_quantity']==8
 assert q['payment']['status']=='Entrada paga'
 assert len(o['items'][0]['sizes'])==2
 sid=q['spreadsheets'][0]['id'];assert o['spreadsheets'][0]['id']==sid
 p=c.get(f'/api/documents/2/spreadsheets/{sid}/preview')
 assert p.status_code==200,p.text
 assert p.json()['rows'][1]==['Ana','P']
 assert c.get(f'/api/documents/1/spreadsheets/{sid}/download').content.startswith(b'PK')
 im=o['items'][0]['images'][0]['id'];assert c.get(f'/api/images/{im}').status_code==200
 assert c.get('/api/quotes/1/pdf').content.startswith(b'%PDF')
 """
        # A base sobrevive a processos independentes, como reinicializações.
        import sqlite3
        with sqlite3.connect(active/"mp.sqlite3") as c:
            self.assertEqual(c.execute("SELECT count(*) FROM sessions").fetchone()[0],0)
        run_python(test,active)
        run_python(test,active)
        with self.assertRaises(FileExistsError):
            restore_initial(volume,active,self.archive)
        self.assertTrue((active/"mp.sqlite3").exists())
    def test_reject_missing_files_and_zip_traversal(self):
        volume=self.root/"volume-invalid";volume.mkdir()
        active=volume/"mp_producao"
        bad=self.root/"bad.zip"
        with zipfile.ZipFile(self.archive) as source,zipfile.ZipFile(bad,"w") as dest:
            dest.writestr("mp.sqlite3",source.read("mp.sqlite3"))
        with self.assertRaises(ValueError):
            restore_initial(volume,active,bad)
        self.assertFalse(active.exists())
        bad2=self.root/"evil.zip"
        with zipfile.ZipFile(bad2,"w") as z:
            z.writestr("../outside.txt","unsafe")
            z.writestr("mp.sqlite3",b"fake")
        with self.assertRaises(ValueError):
            restore_initial(volume,active,bad2)
        self.assertFalse(active.exists())
        self.assertFalse((volume.parent/"outside.txt").exists())
    def test_start_refuses_missing_volume(self):
        env={**os.environ}
        env.pop("RAILWAY_VOLUME_MOUNT_PATH",None)
        p=subprocess.run([sys.executable,"start_railway.py"],env=env,cwd=BASE,capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("volume Railway",p.stderr)

if __name__=="__main__":
    unittest.main()
