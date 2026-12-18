"""Inspeção de arquivos Excel .xlsx sem executar macros, links externos ou fórmulas."""
from io import BytesIO
from zipfile import ZipFile,BadZipFile
from datetime import date,datetime,time,timedelta
from pathlib import Path
import math
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

MAX_UNCOMPRESSED=100*1024*1024
PAGE_ROWS=50
PAGE_COLS=25

def validate_xlsx(data:bytes):
    try:
        with ZipFile(BytesIO(data)) as z:
            members=z.infolist()
            names=set(z.namelist())
            if not {"[Content_Types].xml","xl/workbook.xml"}<=names:
                raise ValueError("O arquivo não é uma planilha Excel .xlsx válida.")
            if len(members)>5000 or sum(m.file_size for m in members)>MAX_UNCOMPRESSED:
                raise ValueError("Planilha muito grande após descompactação.")
            for m in members:
                name=m.filename.lower()
                # Não extrair o ZIP. Recusar conteúdo executável e XML com declarações de entidades.
                if m.flag_bits&1 or name.endswith("vbaproject.bin") or name.startswith("xl/activex/") or name.startswith("xl/embeddings/"):
                    raise ValueError("Planilha com conteúdo executável ou protegido não é aceita.")
                if name.endswith((".xml",".rels")):
                    with z.open(m) as f:
                        previous=b""
                        while True:
                            chunk=f.read(65536)
                            if not chunk: break
                            joined=(previous+chunk).replace(b"\x00",b"").upper()
                            if b"<!DOCTYPE" in joined or b"<!ENTITY" in joined:
                                raise ValueError("Declaração XML não permitida.")
                            previous=chunk[-32:]
        wb=load_workbook(BytesIO(data),read_only=True,data_only=True,keep_links=False)
        try:
            if not wb.worksheets: raise ValueError("Nenhuma aba de planilha encontrada.")
        finally: wb.close()
    except ValueError: raise
    except Exception as exc: raise ValueError("Não foi possível ler a planilha. Salve-a novamente como .xlsx.") from exc

def cell_text(value):
    if value is None: return ""
    if isinstance(value,datetime): return value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value,date): return value.strftime("%d/%m/%Y")
    if isinstance(value,time): return value.isoformat(timespec="minutes")
    if isinstance(value,float) and not math.isfinite(value): return str(value)
    return str(value)[:500]

def preview(path:Path,sheet=0,page=1,colpage=1):
    if not (1<=page<=400 and 1<=colpage<=40): raise ValueError("Limite da prévia atingido. Baixe a planilha completa.")
    try:
        wb=load_workbook(path,read_only=True,data_only=True,keep_links=False)
        try:
            sheets=wb.worksheets
            if not 0<=sheet<len(sheets): raise ValueError("Aba não encontrada.")
            ws=sheets[sheet]
            total_rows=ws.max_row or 0;total_cols=ws.max_column or 0
            row_start=(page-1)*PAGE_ROWS+1; col_start=(colpage-1)*PAGE_COLS+1
            row_end=row_start+PAGE_ROWS-1; col_end=col_start+PAGE_COLS-1
            if total_cols: col_end=min(col_end,total_cols)
            if total_rows: row_end=min(row_end,total_rows)
            rows=[]
            if row_end>=row_start and col_end>=col_start:
                for vals in ws.iter_rows(min_row=row_start,max_row=row_end,min_col=col_start,max_col=col_end,values_only=True):
                    rows.append([cell_text(v) for v in vals])
            return {"sheets":[s.title for s in sheets],"sheet":sheet,"sheet_name":ws.title,
                    "page":page,"colpage":colpage,"row_start":row_start,"col_start":col_start,
                    "total_rows":total_rows,"total_cols":total_cols,"headers":[get_column_letter(k) for k in range(col_start,col_end+1)],
                    "rows":rows,"more_rows":bool(page<400 and (total_rows>row_end if total_rows else len(rows)==PAGE_ROWS)),
                    "more_cols":bool(colpage<40 and (total_cols>col_end if total_cols else False))}
        finally: wb.close()
    except ValueError: raise
    except Exception as exc: raise ValueError("Não foi possível visualizar a planilha. Experimente baixar o arquivo.") from exc
