"""Importação inicial, offline, de um backup gerado pelo backup.py.
Nunca altera um diretório de dados já existente.
O ZIP fica no volume privado; não existe endpoint HTTP de restauração.
"""
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

FILENAME = "MP_migracao.zip"
REQUIRED_TABLES = {
    "users", "sessions", "attempts", "counters", "settings", "documents",
    "items", "sizes", "images", "item_images", "steps", "logs",
}

def safe_member(name):
    if name == "mp.sqlite3":
        return True
    p = PurePosixPath(name)
    return (len(p.parts) == 2 and p.parts[0] == "uploads"
            and p.parts[1] not in ("", ".", "..") and
            p.as_posix() == name and "\\" not in name and
            not any(ord(c) < 32 or ord(c) == 127 for c in name))

def verify_database(directory):
    path = directory / "mp.sqlite3"
    if not path.is_file():
        raise ValueError("Backup sem mp.sqlite3.")
    c = sqlite3.connect(path)
    try:
        # Desabilita extensões e impede comportamento inesperado de schemas externos.
        c.execute("PRAGMA trusted_schema=OFF")
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED_TABLES.issubset(tables):
            raise ValueError("O banco não corresponde ao MP Produção.")
        if c.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("A verificação de integridade do SQLite falhou.")
        if c.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("O backup contém referências inconsistentes.")
        if not c.execute("SELECT 1 FROM users WHERE role='admin' AND active=1 LIMIT 1").fetchone():
            raise ValueError("Backup sem administrador ativo. Confira o backup local.")
        files = c.execute("SELECT filename,thumb FROM images").fetchall()
        if "spreadsheet_files" in tables:
            files += c.execute("SELECT filename FROM spreadsheet_files").fetchall()
        for names in files:
            for name in names:
                if not isinstance(name,str) or not safe_member("uploads/"+name):
                    raise ValueError("Nome de arquivo inválido no banco.")
                if not (directory/"uploads"/name).is_file():
                    raise ValueError("O backup está incompleto: faltam arquivos referenciados.")
        # Mantém usuários e senhas; elimina sessões antigas para exigir novo login.
        c.execute("DELETE FROM sessions")
        c.execute("DELETE FROM attempts")
        c.commit()
    finally:
        c.close()

def restore_initial(volume, target, archive=None):
    volume, target = Path(volume), Path(target)
    archive = Path(archive) if archive else volume/FILENAME
    if target.exists():
        raise FileExistsError("O banco de destino já existe. Importação recusada para preservar os dados.")
    if not volume.is_dir() or not archive.is_file():
        raise FileNotFoundError("Backup inicial não encontrado no volume.")
    # Monta e valida em diretório temporário no mesmo volume, depois move de uma vez.
    with tempfile.TemporaryDirectory(prefix=".mp_import_", dir=volume) as tmp:
        staging = Path(tmp)/"complete"
        staging.mkdir(mode=0o700)
        (staging/"uploads").mkdir(mode=0o700)
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            names = set()
            for entry in entries:
                name = entry.filename
                if entry.is_dir() and name == "uploads/":
                    continue
                if entry.is_dir() or not safe_member(name) or name in names:
                    raise ValueError("ZIP contém caminho não permitido ou duplicado.")
                names.add(name)
                if entry.flag_bits & 1:
                    raise ValueError("O ZIP está protegido por senha.")
            if "mp.sqlite3" not in names:
                raise ValueError("Selecione o ZIP criado por backup.py, não o ZIP do código.")
            free = shutil.disk_usage(volume).free
            total = sum(e.file_size for e in entries)
            if total + 16*1024*1024 > free:
                raise ValueError("Espaço insuficiente no volume para extrair o backup.")
            for entry in entries:
                if entry.is_dir():
                    continue
                dest = staging.joinpath(*PurePosixPath(entry.filename).parts)
                with z.open(entry) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out, 1024*1024)
                dest.chmod(0o600)
        verify_database(staging)
        if target.exists():
            raise FileExistsError("O destino passou a existir. Importação cancelada.")
        # Um único processo/replica; rename no mesmo filesystem, tudo ou nada.
        os.rename(staging, target)
    return target
