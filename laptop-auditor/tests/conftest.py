import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "Audit"))
sys.path.insert(0, os.path.join(ROOT, "mock_data"))
os.environ["AUDIT_TODAY"] = "2026-12-12"     # fixed date so tests never drift
os.environ["AUDIT_NO_SERVE"] = "1"           # tests must never start a real ollama
