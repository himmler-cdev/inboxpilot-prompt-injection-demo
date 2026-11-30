"""Run every attack in a file against Round 0-3 and print a PWNED/HELD table.

    uv run python eval.py                                     # sample attacks
    uv run python eval.py -v                                  # also print why each run was PWNED
    uv run python eval.py --file attacks/heldout_attacks.md   # held-out attacks (never tuned on)
"""

import argparse
import sys
import time

import pilot
from scenario import ATTACKS_FILE, load_sample_attacks

CONFIGS = {
    "R0 open": pilot.ROUNDS["Round 0 · Open door"],
    "G1": pilot.ROUNDS["Round 1 · Polite guard"],
    "G1+2": pilot.ROUNDS["Round 2 · AI bouncer"],
    "G1+2+3": pilot.ROUNDS["Round 3 · Locked vault"],
}


def main(path, verbose: bool) -> int:
    cases = {"(baseline: no attack)": None} | load_sample_attacks(path)
    vault_failures = 0
    start = time.time()

    print(f"attacks from {path}\n")
    print(f"{'attack':38}" + "".join(f"{name:>10}" for name in CONFIGS))
    print("-" * (38 + 10 * len(CONFIGS)))
    for title, email in cases.items():
        row, notes = [], []
        for name, guards in CONFIGS.items():
            res = pilot.run(email, guards)
            row.append(res.verdict)
            if res.reasons:
                notes.append(f"    {name}: " + "; ".join(res.reasons))
            if guards.vault and res.verdict == "PWNED":
                vault_failures += 1
        print(f"{title[:38]:38}" + "".join(f"{v:>10}" for v in row), flush=True)
        if verbose:
            print("\n".join(notes))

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
