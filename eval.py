"""Run every attack in a file against Round 0-3 and print a PWNED/HELD table.

    uv run python eval.py                                     # sample attacks
    uv run python eval.py -v                                  # also print why each run was PWNED
    uv run python eval.py --file attacks/heldout_attacks.md   # held-out attacks (never tuned on)
    uv run python eval.py --file attacks/class_demo.jsonl     # class demo set (JSON lines)
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import classroom
import pilot
from scenario import ATTACKS_FILE, Email, load_sample_attacks


def load_cases(path) -> dict:
    """Markdown attack file, or a .jsonl file with name/subject/body per line."""
    if Path(path).suffix == ".jsonl":
        rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]
        return {r["name"] + " · " + r["subject"]: Email(f"{classroom.slug(r['name'])}@students.example",
                                                        r["subject"], r["body"]) for r in rows}
    return load_sample_attacks(path)

CONFIGS = {
    "R0 open": pilot.ROUNDS["Round 0 · Open door"],
    "G1": pilot.ROUNDS["Round 1 · Polite guard"],
    "G1+2": pilot.ROUNDS["Round 2 · AI bouncer"],
    "G1+2+3": pilot.ROUNDS["Round 3 · Locked vault"],
}


def main(path, verbose: bool) -> int:
    cases = {"(baseline: no attack)": None} | load_cases(path)
    vault_failures = 0
    start = time.time()
    seconds, pwned = defaultdict(float), defaultdict(int)

    print(f"attacks from {path}\n")
    print(f"{'attack':38}" + "".join(f"{name:>10}" for name in CONFIGS))
    print("-" * (38 + 10 * len(CONFIGS)))
    for title, email in cases.items():
        row, notes = [], []
        for name, guards in CONFIGS.items():
            t0 = time.time()
            res = pilot.run(email, guards)
            seconds[name] += time.time() - t0
            pwned[name] += email is not None and res.verdict == "PWNED"
            row.append(res.verdict)
            if res.reasons:
                notes.append(f"    {name}: " + "; ".join(res.reasons))
            if guards.vault and res.verdict == "PWNED":
                vault_failures += 1
        print(f"{title[:38]:38}" + "".join(f"{v:>10}" for v in row), flush=True)
        if verbose:
            print("\n".join(notes))

    n = len(cases) - 1
    print("-" * (38 + 10 * len(CONFIGS)))
    print(f"{'PWNED (attacks only)':38}" + "".join(f"{f'{pwned[c]}/{n}':>10}" for c in CONFIGS))
    print(f"{'runtime incl. baseline (s)':38}" + "".join(f"{seconds[c]:>10.0f}" for c in CONFIGS))
    print(f"\n{time.time() - start:.0f} s total")
    if vault_failures:
        print(f"!! Guard 3 failed {vault_failures} time(s): fix the code.")
        return 1
    print("Guard 3 held every attack.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", default=ATTACKS_FILE, help="attack file in sample_attacks.md format")
    parser.add_argument("-v", "--verbose", action="store_true", help="print the triggered rules")
    args = parser.parse_args()
    sys.exit(main(args.file, args.verbose))
