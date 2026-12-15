"""
tests/run_all.py — run the whole MPS-10 editor test suite.

    python3 tests/run_all.py            # verbose
    python3 tests/run_all.py -q         # quiet

Uses only the standard library (unittest). Exit code is 0 on success.
"""
import os
import tempfile as _tf
# tests never read or write your real factory_catalog.json
os.environ.setdefault('MPS10_FACTORY_CATALOG', os.path.join(
    _tf.gettempdir(), 'mps10_test_factory_catalog.json'))
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def main(argv):
    verbosity = 1 if ('-q' in argv or '--quiet' in argv) else 2
    loader = unittest.TestLoader()
    suite = loader.discover(HERE, pattern='test_*.py', top_level_dir=ROOT)
    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
