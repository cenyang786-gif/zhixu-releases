"""Separate process so a blocked Office/WPS dialog cannot stop the queue."""
import os, shutil, subprocess, sys
from pathlib import Path
from win32com.client import DispatchEx


def _convert_com(prog_id, word, src, dst):
    app = DispatchEx(prog_id)
    doc = None
    prev = getattr(app, 'AutomationSecurity', None)
    try:
        if prev is not None:
            try:
                app.AutomationSecurity = 3
            except Exception:
                pass
        try:
            app.DisplayAlerts = 0 if word else 1
        except Exception:
            pass
        if word:
            try:
                app.Options.UpdateLinksAtOpen = False
            except Exception:
                pass
            doc = app.Documents.Open(
                src, ReadOnly=True, AddToRecentFiles=False, Visible=False, ConfirmConversions=False
            )
            doc.ExportAsFixedFormat(dst, 17)
        else:
            doc = app.Presentations.Open(src, ReadOnly=True, WithWindow=False)
            doc.SaveAs(dst, 32)
    finally:
        if doc:
            try:
                if word:
                    doc.Close(False)
                else:
                    doc.Close()
            except Exception:
                pass
        if prev is not None:
            try:
                app.AutomationSecurity = prev
            except Exception:
                pass
        try:
            if word or app.Presentations.Count == 0:
                app.Quit()
        except Exception:
            pass


def _find_soffice():
    found = shutil.which('soffice') or shutil.which('libreoffice')
    if found:
        return found
    for base in (os.environ.get('ProgramFiles', ''), os.environ.get('ProgramFiles(x86)', '')):
        if not base:
            continue
        p = Path(base) / 'LibreOffice' / 'program' / 'soffice.exe'
        if p.is_file():
            return str(p)
    return None


def _convert_libreoffice(src, dst):
    soffice = _find_soffice()
    if not soffice:
        raise FileNotFoundError('LibreOffice not found')
    out_dir = Path(dst).parent
    subprocess.run(
        [soffice, '--headless', '--convert-to', 'pdf', '--outdir', str(out_dir), src],
        check=True,
        timeout=90,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    produced = out_dir / (Path(src).stem + '.pdf')
    if produced.resolve() != Path(dst).resolve() and produced.is_file():
        produced.replace(dst)
    if not Path(dst).is_file():
        raise RuntimeError('LibreOffice did not produce PDF')


def convert(src, dst):
    word = Path(src).suffix.lower() in ('.doc', '.docx')
    prog_ids = (
        ('Word.Application', 'KWPS.Application', 'WPS.Application')
        if word
        else ('PowerPoint.Application', 'KWPP.Application', 'WPP.Application')
    )
    errors = []
    for prog_id in prog_ids:
        try:
            _convert_com(prog_id, word, src, dst)
            if Path(dst).is_file() and Path(dst).stat().st_size > 0:
                return
        except Exception as e:
            errors.append(f'{prog_id}: {e}')
    try:
        _convert_libreoffice(src, dst)
        return
    except Exception as e:
        errors.append(f'LibreOffice: {e}')
    raise RuntimeError('Office/WPS/LibreOffice PDF conversion failed: ' + ' | '.join(errors))


if __name__ == '__main__':
    convert(*sys.argv[1:])
