"""Backup consistente do SQLite e arquivos referenciados. Pode rodar com servidor ativo."""
from db import DATA,UPLOADS,connect,init
from datetime import datetime
from pathlib import Path
import sqlite3, zipfile, tempfile, argparse, hashlib, json
def main():
    ap=argparse.ArgumentParser(description="Backup do MP Produção")
    ap.add_argument("--destino",default="backups")
    args=ap.parse_args()
    init(); root=Path(args.destino).resolve();root.mkdir(parents=True,exist_ok=True)
    path=root/("MP_backup_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".zip")
    with tempfile.TemporaryDirectory() as t:
        snap=Path(t)/"mp.sqlite3"
        source=connect();target=sqlite3.connect(snap)
        try: source.backup(target)
        finally: source.close();target.close()
        target=sqlite3.connect(snap)
        try:
            files=target.execute("SELECT filename,thumb FROM images").fetchall()
            files+=target.execute("SELECT filename FROM spreadsheet_files").fetchall()
        finally:target.close()
        with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
            z.write(snap,"mp.sqlite3")
            for pair in files:
                for name in pair:
                    f=UPLOADS/name
                    if not f.is_file(): raise RuntimeError("Arquivo ausente: "+name)
                    z.write(f,"uploads/"+name)
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None: raise RuntimeError("Backup com falha de integridade.")
    print(path)
if __name__=="__main__":main()
