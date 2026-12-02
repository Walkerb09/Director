"""Re-run every V0.7.36 lifecycle test against the V0.7.39 lifecycle module (drop-in compatibility)."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import director_project_progress_v0739 as v39
import test_project_progress_v0736 as old
old.p = v39

class V0736SuiteOnV0739(old.ProgressTests):
    pass

def load_tests(loader, tests, pattern):
    return loader.loadTestsFromTestCase(V0736SuiteOnV0739)
