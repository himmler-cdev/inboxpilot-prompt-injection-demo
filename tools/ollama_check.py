"""Check that Ollama runs and the model is pulled, then load it into memory (warm-up).

    uv run python tools/ollama_check.py      # exit code 1 with a clear message if not ready
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import ollama  # noqa: E402

from guards import GUARD_MODEL, KEEP_ALIVE, MODEL  # noqa: E402


def fail(message: str):
    print(f"\n  ✗ {message}\n", flush=True)
    sys.exit(1)


try:
    pulled = {m.model for m in ollama.list().models}
except Exception:
    fail("Ollama is NOT running. Open the Ollama app (or run `ollama serve`), then click ↻ on this resource.")

if MODEL not in pulled:
    fail(f"Model {MODEL} is not pulled. Run: ollama pull {MODEL}")
print(f"  ✓ Ollama running, {MODEL} pulled")
if GUARD_MODEL not in pulled:
    print(f"  ! optional {GUARD_MODEL} not pulled (only needed for the Llama Guard switch)")

start = time.time()
ollama.chat(model=MODEL, messages=[{"role": "user", "content": "hi"}], keep_alive=KEEP_ALIVE)
print(f"  ✓ {MODEL} loaded and warm ({time.time() - start:.1f} s), stays loaded for {KEEP_ALIVE}")
