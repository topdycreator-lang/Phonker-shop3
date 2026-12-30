"""Opt-in deployment guard. No external traffic or shop activity until authorized."""
import base64
from contextlib import closing
import hashlib
import os
import pathlib
import sqlite3
import tempfile

MAX_DB_BYTES = 16 * 1024 * 1024

def baseline_minima():
    minimums = tuple(int(os.environ[name]) for name in
                     ('PHONKER_MIN_USERS','PHONKER_MIN_ORDERS','PHONKER_MIN_PRODUCTS'))
    if any(n <= 0 for n in minimums):
        raise RuntimeError('Invalid minimum database counts')
    return minimums


def validate(path, *, minimums=None):
    users, orders, products = minimums or baseline_minima()
    path = pathlib.Path(path)
    if not path.is_file() or path.stat().st_size > MAX_DB_BYTES:
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                return False
            return all(db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] >= minimum
                       for table, minimum in [('users', users), ('orders', orders), ('products', products)])
    except (OSError, sqlite3.Error):
        return False

def decode_seed(secret, dest, expected):
    """Decode and validate secret data into the working directory. Never log bytes."""
    source = pathlib.Path(secret)
    if not source.is_file() or source.stat().st_size > MAX_DB_BYTES * 2:
        raise RuntimeError('Verified baseline secret file missing or too large')
    raw = base64.b64decode(b''.join(source.read_bytes().split()), validate=True)
    if len(raw) > MAX_DB_BYTES or hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError('Baseline checksum mismatch')
    dest = pathlib.Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.baseline-', dir=dest.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if not validate(temp):
            raise RuntimeError('Baseline integrity or count check failed')
        os.replace(temp, dest)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def check_approval():
    if os.getenv('PHONKER_START_APPROVED') != '1':
        raise RuntimeError('Migration is staged. No shop or Telegram process launched.')

async def recover_required(bot, db_path, admin_ids, dbsafe):
    """Prefer a newer verified Telegram snapshot; use the approved baseline otherwise.
    A nonempty but incompatible/older working DB is never overwritten automatically.
    """
    check_approval()
    baseline_minima()  # fail closed when explicit minimums are missing
    expected = os.environ.get('PHONKER_BASELINE_SHA256', '')
    if len(expected) != 64:
        raise RuntimeError('Missing expected baseline checksum')
    path = pathlib.Path(db_path)
    if path.exists() and not dbsafe.is_empty(str(path)):
        if not validate(path):
            raise RuntimeError('Existing database below the verified baseline; manual review required')
        return
    seed = pathlib.Path(os.environ.get('PHONKER_BASELINE_SECRET','/etc/secrets/phonker-backup.b64'))
    minimum_ts = int(os.environ.get('PHONKER_BASELINE_TS','0'))
    if minimum_ts <= 0:
        raise RuntimeError('Missing baseline timestamp')
    path.parent.mkdir(parents=True, exist_ok=True)
    # First try the bot's official private backup reference. Only declared admin refs are accepted.
    for ref in await dbsafe.load_refs(bot, admin_ids):
        if ref['chat_id'] not in admin_ids or ref['ts'] < minimum_ts:
            continue
        fd, tmp = tempfile.mkstemp(prefix='.telegram-recovery-', dir=path.parent)
        os.close(fd)
        try:
            await bot.download(ref['file_id'], destination=tmp)
            if validate(tmp):
                os.replace(tmp, path)
                return
        except Exception:
            pass
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    # On a persistent disk this is only needed for initial setup. Free Render can still lose later
    # updates if remote backup fails; it is not a substitute for persistent storage.
    decode_seed(seed, path, expected)
