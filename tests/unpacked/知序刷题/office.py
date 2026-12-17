"""Separate process so a blocked Office dialog cannot stop the queue."""
import sys
from pathlib import Path
from win32com.client import DispatchEx

def convert(src,dst):
    word=Path(src).suffix in ('.doc','.docx')
    app=DispatchEx('Word.Application' if word else 'PowerPoint.Application')
    doc=None
    prev=app.AutomationSecurity
    try:
        app.AutomationSecurity=3
        app.DisplayAlerts=0 if word else 1
        if word:
            app.Options.UpdateLinksAtOpen=False
            doc=app.Documents.Open(src,ReadOnly=True,AddToRecentFiles=False,Visible=False,ConfirmConversions=False)
            doc.ExportAsFixedFormat(dst,17)
        else:
            doc=app.Presentations.Open(src,ReadOnly=True,WithWindow=False)
            doc.SaveAs(dst,32)
    finally:
        if doc:
            if word: doc.Close(False)
            else: doc.Close()
        app.AutomationSecurity=prev
        if word or app.Presentations.Count==0: app.Quit()
if __name__=='__main__': convert(*sys.argv[1:])

