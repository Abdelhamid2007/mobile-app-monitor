#!/usr/bin/env python3
"""Run one RUM test suite on throwaway storage.

    python3 scripts/run_tests.py unit|integration|isolation|e2e|all [-v]
    npm run test:unit   (and test:integration, test:isolation, test:e2e, test:rum)

Every run gets a fresh temporary folder: WEBAPP_DB and TMPDIR point inside it, so the tests never open
data/app.db or any other real database. The run stops before starting if a path still points into data/.
The e2e suite needs Python Playwright (pip install playwright && python -m playwright install chromium);
without it the suite is skipped with a message instead of failing.
"""
import argparse
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
SUITES = ("unit", "integration", "isolation", "e2e")
DATA = os.path.realpath(os.path.join(ROOT, "data"))
WATCHED = ("WEBAPP_DB", "MONITOR_DB", "TMPDIR", "TMP", "TEMP")


def inside_data(path):
    real = os.path.realpath(path)
    return real == DATA or real.startswith(DATA + os.sep)


def isolate(tmp):
    os.environ["WEBAPP_DB"] = os.path.join(tmp, "app.db")
    os.environ["MONITOR_DB"] = os.path.join(tmp, "monitor.db")
    for name in ("TMPDIR", "TMP", "TEMP"):
        os.environ[name] = tmp
    tempfile.tempdir = tmp
    bad = [f"{n}={os.environ[n]}" for n in WATCHED if os.environ.get(n) and inside_data(os.environ[n])]
    if bad:
        sys.exit("Refus : ces chemins pointent vers les données réelles : " + ", ".join(bad))


def e2e_ready():
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False
    return True


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("suite", choices=SUITES + ("all",))
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    suites = SUITES if args.suite == "all" else (args.suite,)
    if "e2e" in suites and not e2e_ready():
        print("e2e ignoré : Python Playwright n'est pas installé "
              "(pip install playwright && python -m playwright install chromium).", flush=True)
        suites = tuple(s for s in suites if s != "e2e")
        if not suites:
            return 0
    tmp = tempfile.mkdtemp(prefix="mam-tests-")
    try:
        isolate(tmp)
        sys.path.insert(0, ROOT)
        sys.path.insert(0, TESTS)
        loader, suite = unittest.TestLoader(), unittest.TestSuite()
        for name in suites:
            suite.addTests(loader.discover(os.path.join(TESTS, "rum", name), top_level_dir=TESTS))
        if not suite.countTestCases():
            print(f"Aucun test trouvé pour : {', '.join(suites)}.")
            return 1
        result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(suite)
        return 0 if result.wasSuccessful() else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
