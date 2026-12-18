"""Support logs and best-effort recovery, independent of the study database."""
import errno
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import traceback

INSTALL = hashlib.sha256(str(Path(__file__).resolve().parent).lower().encode()).hexdigest()[:20]
ADMIN = '请使用管理员权限启动知序刷题（右键快捷方式，选择「以管理员身份运行」）。'
logger = logging.getLogger('zhixu')
logger.setLevel(logging.INFO)
logger.propagate = False
logger.addHandler(logging.NullHandler())
_lock = threading.Lock()
_log_path = None
_background_issue = None


def temp_root():
    if os.name != 'nt':
        return Path(tempfile.gettempdir())
    if path := (os.getenv('TEMP') or os.getenv('TMP')):
        return Path(path).resolve()
    if local := os.getenv('LOCALAPPDATA'):
        return Path(local) / 'Temp'
    raise OSError('No user temporary directory')


def log_path():
    global _log_path
    with _lock:
        if _log_path is not None:
            return str(_log_path)
        local = os.getenv('LOCALAPPDATA')
        bases = [Path(local)] if local else []
        try:
            bases.append(temp_root())
        except OSError:
            pass
        for base in bases:
            path = base / 'Zhixu' / 'log' / INSTALL / 'zhixu.log'
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                handler = RotatingFileHandler(path, maxBytes=1024*1024, backupCount=3, encoding='utf-8')
            except OSError:
                continue
            handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(process)d:%(threadName)s] %(message)s'))
            logger.addHandler(handler)
            _log_path = path
            return str(path)


def record(level, event, exc=None):
    # Never log exception text, traceback source lines, or user payloads.
    log_path()
    if exc is None:
        logger.log(level, '%s', event)
    else:
        frames = ' > '.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in traceback.extract_tb(exc.__traceback__)[-12:])
        logger.log(level, '%s [%s errno=%s winerror=%s sqlite=%s] %s', event, type(exc).__name__,
                   getattr(exc, 'errno', None), getattr(exc, 'winerror', None), getattr(exc, 'sqlite_errorname', None), frames)


def permission_error(exc):
    # A locked database or a missing path is not a permissions failure.
    return (isinstance(exc, PermissionError)
            or isinstance(exc, OSError) and (exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS)
                                             or getattr(exc, 'winerror', None) in (5, 19, 1314))
            or isinstance(exc, sqlite3.Error) and ((getattr(exc, 'sqlite_errorcode', 0) & 255) == sqlite3.SQLITE_READONLY
                                                    or str(exc) == 'attempt to write a readonly database'))


def emergency_save(operation, data):
    """Save a private copy for manual recovery, never automatically replay it."""
    folder = None
    try:
        folder = Path(tempfile.mkdtemp(prefix='Zhixu-Recovery-', dir=temp_root()))
        path = folder / 'recovery.json'
        with path.open('x', encoding='utf-8') as fh:
            json.dump(dict(format=1, created=int(time.time()), installation=INSTALL, operation=operation, data=data),
                      fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        record(logging.INFO, 'recovery copy saved')
        return str(path)
    except (OSError, ValueError, TypeError) as exc:
        if folder is not None:
            try:
                (folder / 'recovery.json').unlink(missing_ok=True)
                folder.rmdir()
            except OSError:
                pass
        record(logging.ERROR, 'recovery copy failed', exc)


def background_failure(event, exc):
    global _background_issue
    record(logging.ERROR, event, exc)
    if permission_error(exc):
        with _lock:
            if _background_issue is None:
                _background_issue = dict(error='后台任务无法写入数据。'+ADMIN, code='permission-denied', log_path=_log_path and str(_log_path))


def background_issue():
    with _lock:
        return _background_issue
