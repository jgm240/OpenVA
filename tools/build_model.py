"""Builds the `openva-ai` Ollama model from the command line. Run: python3 tools/build_model.py [base_model]

base_model defaults to gemma3:4b. Regenerating keeps it in step with openva/catalog.py and openva/knowledge.md.
See openva/modelbuild.py for what actually gets built (also used by Settings → Model → "Make openva-ai model…" in the app).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from openva.modelbuild import build

base = next((a for a in sys.argv[1:] if not a.startswith("--")), "gemma3:4b")
ok, err = build(base, on_line=print)
if not ok:
    print("failed:", err, file=sys.stderr)
sys.exit(0 if ok else 1)
