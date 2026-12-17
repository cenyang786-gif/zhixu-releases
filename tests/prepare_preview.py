from pathlib import Path
import sqlite3,subprocess,sys
for i,path in sqlite3.connect('file:data/study.sqlite3?mode=ro',uri=True).execute("select id,path from files where id<=5"):
    f=Path('data',path).resolve()
    pdf=f.with_suffix('.pdf')
    if not pdf.exists():subprocess.run([sys.executable,'office.py',str(f),str(pdf)],check=True,timeout=100)
    print(i,pdf.stat().st_size,flush=True)
