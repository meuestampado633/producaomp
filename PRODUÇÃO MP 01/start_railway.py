"""Inicializador Railway: dados persistentes, importação inicial e HTTPS."""
import os
from pathlib import Path
import sys

def main():
    mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if not mount or Path(mount).resolve() != Path("/data"):
        raise SystemExit("MP Produção: adicione um volume Railway com Mount Path /data. Não será utilizado um disco temporário.")
    volume = Path(mount)
    if not volume.is_dir():
        raise SystemExit("MP Produção: o volume /data está indisponível.")
    target = volume/"mp_producao"
    os.environ["MP_DATA_DIR"] = str(target)
    os.environ["MP_SECURE_COOKIE"] = "1"
    from railway_restore import restore_initial, FILENAME
    archive = volume/FILENAME
    port = int(os.environ.get("PORT","8000"))
    import uvicorn
    if not target.exists() and archive.exists():
        print("MP Produção: validando backup inicial no volume.",flush=True)
        try:
            restore_initial(volume,target,archive)
        except Exception as exc:
            print("Importação inicial recusada:",str(exc),file=sys.stderr,flush=True)
            raise SystemExit(1) from None
        print("MP Produção: backup importado com sucesso. Usuários devem entrar novamente.",flush=True)
    if not target.exists() and os.environ.get("MP_INICIAR_VAZIO") != "1":
        # Serviço ativo, pronto para receber o backup via CLI privada.
        # Não cria banco vazio e não oferece endpoints de upload públicos.
        from fastapi import FastAPI
        from fastapi.responses import HTMLResponse
        waiting=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
        @waiting.get("/health")
        def health():
            return {"status":"aguardando_dados"}
        @waiting.get("/",response_class=HTMLResponse)
        def index():
            return """<!DOCTYPE html><html lang="pt-BR"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>MP Produção — configuração inicial</title>
            <body style="font:16px system-ui;background:#f2f5f8;color:#18253b;margin:10vh auto;max-width:600px;padding:24px">
            <h1>MP Produção</h1><p>Servidor online. Configuração inicial em andamento.</p>
            <p>O sistema estará disponível após a importação dos dados pelo administrador.</p></body></html>"""
        print("MP Produção: volume conectado. Aguardando MP_migracao.zip na raiz do volume.",flush=True)
        uvicorn.run(waiting,host="0.0.0.0",port=port)
        return
    if target.exists() and not (target/"mp.sqlite3").is_file():
        # Nunca cria base nova sobre diretório incompleto existente.
        raise SystemExit("MP Produção: diretório persistente existe sem mp.sqlite3. Verifique o volume; não foi criado banco novo.")
    if target.exists() and archive.exists():
        print("MP Produção: banco existente preservado. ZIP de migração não será importado novamente.",flush=True)
    from app import app
    uvicorn.run(app,host="0.0.0.0",port=port,workers=1)
if __name__=="__main__":
    main()
