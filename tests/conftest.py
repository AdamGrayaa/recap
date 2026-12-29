import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
collect_ignore = ["azure"]  # needs the emulators, see tests/azure/walkthrough.py
