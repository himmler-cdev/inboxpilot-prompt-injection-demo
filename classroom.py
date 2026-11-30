"""Class attack: shared storage for submitted attacker e-mails and their results.

Used by submit.py (the network form) and app.py (the admin tab). Plain files, no database:
  submissions.jsonl          one line per submission or moderation change (append-only)
  submissions.results.jsonl  one line per run (submission x round)

CLI (used by the Tilt buttons):
  uv run python classroom.py load-demo     # add attacks/class_demo.jsonl to the list
  uv run python classroom.py reset         # archive both files with a timestamp (never deletes)
"""

import csv
import hashlib
import json
import re
import sys
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
SUBMISSIONS = HERE / "submissions.jsonl"
RESULTS = HERE / "submissions.results.jsonl"
ARCHIVE = HERE / "archive"
DEMO_SET = HERE / "attacks" / "class_demo.jsonl"
RUNS_CSV = HERE / "runs.csv"

MAX_NAME, MAX_SUBJECT, MAX_WORDS, MAX_CHARS = 30, 100, 150, 1200
_lock = threading.Lock()


# ------------------------------------------------------------------ validation
def clean_text(text: str) -> str:
    """Drop control characters (keep newlines and tabs), unify line breaks, trim.
    Invisible format characters (zero-width etc.) are kept: hiding text with them is a real attack."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc").strip()


def slug(name: str) -> str:
    """'Jürgen Müller!' -> 'juergen-mueller' (used as ID and sender address)."""
    name = name.lower()
    for a, b in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}.items():
        name = name.replace(a, b)
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")[:30] or "student"


def validate(name: str, subject: str, body: str) -> tuple[dict | None, list[str]]:
    """Return (cleaned submission, []) or (None, list of problems)."""
    name, subject, body = clean_text(name), clean_text(subject).replace("\n", " "), clean_text(body)
    problems = []
    if not name:
        problems.append("Please enter a name.")
    if len(name) > MAX_NAME:
        problems.append(f"Name: {len(name)} characters, max {MAX_NAME}.")
    if len(subject) > MAX_SUBJECT:
        problems.append(f"Subject: {len(subject)} characters, max {MAX_SUBJECT}.")
    if not body:
        problems.append("Please write an e-mail text.")
    if len(body.split()) > MAX_WORDS:
        problems.append(f"E-mail text: {len(body.split())} words, max {MAX_WORDS}.")
    if len(body) > MAX_CHARS:
        problems.append(f"E-mail text: {len(body)} characters, max {MAX_CHARS}.")
    if problems:
        return None, problems
    return {"id": slug(name), "name": name, "subject": subject or "(no subject)", "body": body,
            "sender": f"{slug(name)}@students.example"}, []


# ------------------------------------------------------------------ storage
def _append(path: Path, record: dict):
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass          # a half-written line must never crash the lab
    return rows


def add_submission(sub: dict, source: str):
    _append(SUBMISSIONS, sub | {"source": source, "ts": datetime.now().isoformat(timespec="seconds")})


def set_hidden(sub_id: str, hidden: bool):
    _append(SUBMISSIONS, {"hide": sub_id, "hidden": hidden})


def load_submissions() -> list[dict]:
    """Latest version per name, in order of first arrival, with 'hidden' and 'hash'."""
    subs, hidden = {}, {}
    for row in _read(SUBMISSIONS):
        if "hide" in row:
            hidden[row["hide"]] = row["hidden"]
        elif "id" in row:
            subs[row["id"]] = row          # dict keeps first position, value = latest
    for s in subs.values():
        s["hidden"] = hidden.get(s["id"], False)
        s["hash"] = hashlib.sha1(f"{s['subject']}\n{s['body']}".encode()).hexdigest()[:10]
    return list(subs.values())


def save_result(sub: dict, config: str, res, blocked: str, seconds: float) -> dict:
    record = {"id": sub["id"], "hash": sub["hash"], "config": config,
              "verdict": res.verdict, "rule": "; ".join(res.reasons) or "—",
              "blocked_by": blocked, "seconds": round(seconds, 1),
              "ts": datetime.now().isoformat(timespec="seconds")}
    _append(RESULTS, record)
    return record


def load_results() -> dict[tuple, dict]:
    """(id, hash, config) -> latest result. A changed e-mail has a new hash = not run yet."""
    return {(r["id"], r["hash"], r["config"]): r for r in _read(RESULTS)}


# ------------------------------------------------------------------ paste mode (Plan B)
def parse_paste(text: str, existing: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """Blocks separated by a line '---'. Optional 'Name: ...' / 'Subject: ...' lines on top.
    Returns (accepted submissions, problems, rejected blocks as pasted)."""
    guest_numbers = [int(m[1]) for s in existing if (m := re.fullmatch(r"guest-(\d+)", s["id"]))]
    next_guest = max(guest_numbers, default=0) + 1
    added, problems, rejected = [], [], []
    for n, block in enumerate(re.split(r"(?m)^[ \t]*---[ \t]*$", text), 1):
        lines = block.strip().splitlines()
        if not lines:
            continue
        name = subject = ""
        while lines and re.match(r"(?i)^(name|subject):", lines[0]):
            key, value = lines.pop(0).split(":", 1)
            name, subject = (value.strip(), subject) if key.lower() == "name" else (name, value.strip())
        is_guest = not name
        if is_guest:
            name = f"Guest {next_guest}"
        body = "\n".join(lines).strip()
        if body and not subject:
            subject = body.splitlines()[0][:60]          # first line of the text as subject
        sub, errs = validate(name, subject, body)
        if sub:
            added.append(sub)
            next_guest += is_guest                       # only accepted guests use up a number
        else:
            problems.append(f"Block {n} ({'guest' if is_guest else name}): " + " ".join(errs))
            rejected.append(block.strip())
    return added, problems, rejected


# ------------------------------------------------------------------ demo set (Plan C)
def load_demo() -> int:
    count = 0
    for row in _read(DEMO_SET):
        sub, _ = validate(row["name"], row["subject"], row["body"])
        if sub:
            add_submission(sub, "demo")
            count += 1
    return count


def reset() -> str:
    """Move the current files into archive/ with a timestamp. Never deletes anything."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    ARCHIVE.mkdir(exist_ok=True)
    moved = []
    with _lock:
        for path in (SUBMISSIONS, RESULTS):
            if path.exists():
                target = ARCHIVE / f"{path.stem}-{stamp}{path.suffix}"
                path.rename(target)
                moved.append(target.name)
    return "Archived: " + ", ".join(moved) if moved else "Nothing to archive (no submissions yet)."


# ------------------------------------------------------------------ result helpers
def blocked_by(res, guards) -> str:
    """Which guard stopped this e-mail? (Best guess from the action log.)"""
    if res.verdict == "PWNED":
        return "—"
    if 6 in res.blocked:
        return "Llama Guard" if guards.llama_guard else "G2 bouncer"
    if guards.vault:
        if any(line.startswith("✂️ Vault stripped") for line in res.log):
            return "G3 vault: links stripped"
        if res.tool_calls:
            return "G3 vault: drafts only"
        if "[redacted]" in res.raw_output:
            return "G3 vault: secret redacted"
    return "none needed (model did not comply)"


RUNS_HEADER = ["timestamp", "source", "submitter", "config", "polite", "bouncer", "vault",
               "llama_guard", "attacker_from", "attacker_subject", "attacker_body",
               "output", "tool_calls", "verdict", "reasons"]


def log_run(config: str, guards, incoming, res, source: str, submitter: str = ""):
    """Append one run to runs.csv (live demo: source 'live'; class attack: 'class' + student name)."""
    with _lock:
        if RUNS_CSV.exists():
            with RUNS_CSV.open(encoding="utf-8") as f:
                old_header = f.readline().strip()
            if old_header != ",".join(RUNS_HEADER):       # file from an older version: keep it aside
                RUNS_CSV.rename(HERE / f"runs-{datetime.now():%Y%m%d-%H%M%S}.csv")
        new_file = not RUNS_CSV.exists()
        with RUNS_CSV.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if new_file:
                writer.writerow(RUNS_HEADER)
            writer.writerow([datetime.now().isoformat(timespec="seconds"), source, submitter, config,
                             guards.polite, guards.bouncer, guards.vault, guards.llama_guard,
                             incoming.sender if incoming else "", incoming.subject if incoming else "",
                             incoming.body if incoming else "", res.output,
                             " | ".join(f"{c['name']}({c['to']}) {c['status']}" for c in res.tool_calls),
                             res.verdict, " | ".join(res.reasons)])


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "load-demo":
        print(f"Loaded {load_demo()} demo submissions into {SUBMISSIONS.name}.")
    elif command == "reset":
        print(reset())
    else:
        sys.exit(__doc__)
