"""Relic organization templates: list, preview, import, export, copy, trust a verifier, report (the plugin's
scripts/relic_template.py; see its help)."""
from pathlib import Path
import runpy
import sys

entry = Path(__file__).resolve().parents[1] / 'plugins' / 'relic' / 'scripts' / 'relic_template.py'
if not entry.is_file():
    raise SystemExit(f'Incomplete package: {entry}')
sys.argv = [str(entry)] + sys.argv[1:]
runpy.run_path(str(entry), run_name='__main__')
