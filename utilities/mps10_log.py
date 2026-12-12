"""
mps10_log.py — a log file for each run of the editor.

    start(folder)   make *folder* (the run folder's output/), open a new
                    log file in it and delete all but the newest KEEP logs
    log(msg, ...)   one line, with the time; nothing happens before start()
    error(msg)      the same, plus the current exception's traceback
    short(value)    a value cut down to fit on one log line

Files are named mps10_YYYYMMDD-HHMMSS.log. There is no size limit. Tests
never call start(), so they do not write logs.
"""
import glob
import logging
import os
import platform
import sys
import time

KEEP = 10
PREFIX = 'mps10_'
_logger = logging.getLogger('mps10')
_logger.addHandler(logging.NullHandler())
_logger.propagate = False
path = None                     # the current log file, once started


def output_dir():
    """output/ in the folder mps10_gui.py runs from."""
    top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(top, 'output')


def logs(folder):
    """Log files in *folder*, oldest first."""
    return sorted(glob.glob(os.path.join(folder, PREFIX + '*.log')))


def prune(folder, keep=KEEP):
    """Delete all but the newest *keep* logs. Returns the deleted paths."""
    old = logs(folder)[:-keep] if keep > 0 else logs(folder)
    for p in old:
        try:
            os.remove(p)
        except OSError:
            pass
    return old


def start(folder=None, keep=KEEP):
    """Open a new log file; returns its path. A second call in the same run
    keeps the file already open."""
    global path
    if path is not None:
        return path
    folder = folder or output_dir()
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    p, n = os.path.join(folder, '%s%s.log' % (PREFIX, stamp)), 1
    while os.path.exists(p):                # two runs in one second
        n += 1
        p = os.path.join(folder, '%s%s-%d.log' % (PREFIX, stamp, n))
    h = logging.FileHandler(p, encoding='utf-8')
    h.setFormatter(logging.Formatter('%(asctime)s.%(msecs)03d  %(message)s',
                                     '%H:%M:%S'))
    _logger.addHandler(h)
    _logger.setLevel(logging.INFO)
    path = p
    prune(folder, keep)
    log('MPS-10 editor started: Python %s, %s', platform.python_version(),
        platform.platform())
    log('Command line: %s', ' '.join(sys.argv))
    return p


def stop():
    """Close the log file (tests use this)."""
    global path
    for h in list(_logger.handlers):
        if isinstance(h, logging.FileHandler):
            h.close()
            _logger.removeHandler(h)
    path = None


def log(msg, *args):
    if path is not None:
        _logger.info(msg, *args)


def error(msg, *args):
    if path is not None:
        _logger.error(msg, *args, exc_info=True)


def short(v, n=200):
    s = v if isinstance(v, str) and os.sep in v else repr(v)   # paths whole
    return s if len(s) <= n else s[:n - 3] + '...'
