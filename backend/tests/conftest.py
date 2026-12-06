import os
import sys
import tempfile
from pathlib import Path

# Isolated SQLite DB + fast settings; must be set before the app is imported.
_tmp = tempfile.mkdtemp(prefix="hengseng-test-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "DATA_MODE": "demo",
    "USE_FINBERT": "false",
    "PRICE_HISTORY_YEARS": "2",
    "WF_REFIT_EVERY": "20",
    "ANTHROPIC_API_KEY": "",
    "APIFY_TOKEN": "",
    "EXA_API_KEY": "",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
