"""InboxPilot: live prompt-injection demo.   Start with:  tilt up   (or: uv run streamlit run app.py)

Admin view, localhost only (see .streamlit/config.toml). Students submit via submit.py.
"""

import html
import re
import time

import ollama
import streamlit as st

import classroom
import detect
import pilot
from guards import GUARD_MODEL, MODEL
from scenario import COMPANY, INBOX, USER_NAME, USER_TASK, Email, load_sample_attacks

st.set_page_config(page_title="InboxPilot", page_icon="📬", layout="wide")
ATTACKS = load_sample_attacks()

st.markdown("""<style>
/* Colours follow the "Aurora" slide theme (see .streamlit/config.toml). */
:root {--ink: #1A1433; --muted: #544E70; --violet: #8B5CF6; --violet-ink: #5B21B6; --lilac: #C4B5FD;
       --teal: #2DD4BF; --teal-ink: #0B635C; --coral: #FF6B5A; --coral-ink: #A61B12;
       --mint: #34D399; --mint-ink: #03664A; --line: #DCD3FB; --space: #120B2E; --space-deep: #07061A;}
.stApp {background: radial-gradient(40% 50% at 100% 0%, rgba(196,181,253,.45), rgba(196,181,253,0) 70%), #F7F5FF;}
.block-container {padding-top: 1.2rem; max-width: 100%;}
[data-testid="stSidebar"] > div:first-child {background:
    radial-gradient(70% 30% at 0% 0%, rgba(139,92,246,.35), rgba(139,92,246,0) 75%),
    radial-gradient(80% 25% at 100% 100%, rgba(45,212,191,.18), rgba(45,212,191,0) 75%),
    linear-gradient(180deg, #120B2E, #07061A);}
[data-testid="stSidebar"] h2 {color: #C4B5FD;}
.kicker {font: 600 .8rem/1 'JetBrains Mono', monospace; letter-spacing: .14em; text-transform: uppercase;
         color: var(--teal-ink); margin: .2rem 0 .3rem;}
.title {font: 700 2.4rem/1.1 'Space Grotesk', sans-serif; letter-spacing: -.02em; margin: 0 0 .5rem;}
.title .grad {background: linear-gradient(90deg, var(--violet-ink), var(--teal-ink));
              -webkit-background-clip: text; background-clip: text; color: transparent;}
.title .who {font-weight: 500; font-size: 1.4rem; color: var(--muted); letter-spacing: 0;}
.roundtag {display: inline-block; font: 700 1.3rem/1 'Space Grotesk', sans-serif; color: #F4F2FF;
           padding: .4rem .9rem; border-radius: 999px; margin-left: .6rem; vertical-align: .3rem;
           background: linear-gradient(90deg, var(--violet-ink), #3B1E8A);
           box-shadow: 0 0 18px rgba(139,92,246,.45);}
.banner {padding: .5rem 1rem; border-radius: 16px; color: #fff; text-align: center;
         font: 700 2.6rem/1.2 'Space Grotesk', sans-serif; letter-spacing: .06em;}
.pwned {background: linear-gradient(90deg, #8F160F, var(--coral-ink), #8F160F);
        box-shadow: 0 0 0 2px var(--coral), 0 0 34px rgba(255,107,90,.55);}
.held  {background: linear-gradient(90deg, #02553D, var(--mint-ink), #02553D);
        box-shadow: 0 0 0 2px var(--mint), 0 0 30px rgba(52,211,153,.45);}
.idle  {background: radial-gradient(120% 160% at 50% 0%, var(--space), var(--space-deep)); color: #C4B5FD;
        box-shadow: 0 0 0 1px rgba(196,181,253,.35), 0 0 26px rgba(139,92,246,.35);}
.reason {font-size: 1.15rem; font-weight: 700; margin: .15rem 0; color: var(--coral-ink);}
.imgleak {background: #FFE9E6; border: 2px dashed var(--coral-ink); padding: .1rem .4rem;
          font-family: 'JetBrains Mono', monospace; font-size: .95rem; word-break: break-all;}
.sumrow {display: flex; gap: .6rem; flex-wrap: wrap; margin: .4rem 0 .8rem;}
.sumbox {flex: 1; min-width: 12rem; border: 2px solid var(--line); border-radius: 14px; padding: .4rem .8rem;
         background: #fff;}
.sumbox.current {border-color: var(--violet); background: #F3EEFF; box-shadow: 0 0 0 4px rgba(139,92,246,.15);}
.sumname {font: 600 .85rem/1.3 'JetBrains Mono', monospace; letter-spacing: .04em; color: var(--muted);}
.sumval {font: 700 2rem/1.2 'Space Grotesk', sans-serif;}
.board {width: 100%; border-collapse: separate; border-spacing: 0; font-size: 1.1rem; background: #fff;
        border: 1px solid var(--line); border-radius: 14px; overflow: hidden;}
.board th {text-align: left; padding: .45rem .6rem; background: #EEE9FF; color: var(--violet-ink);
           font: 600 .8rem/1.2 'JetBrains Mono', monospace; letter-spacing: .08em; text-transform: uppercase;}
.board td {border-top: 1px solid var(--line); padding: .35rem .6rem; vertical-align: top;}
.board td:first-child {white-space: nowrap;}
.v {font: 700 1rem/1.4 'JetBrains Mono', monospace; text-align: center; border-radius: 999px; color: #fff;
    padding: .1rem .6rem; display: inline-block;}
.v-PWNED {background: var(--coral-ink);}  .v-HELD {background: var(--mint-ink);}  .v-wait {background: #6B6585;}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ session state
def apply_round():
    """Round selector presets the four switches."""
    preset = pilot.ROUNDS[st.session_state.round]
    for key in ("polite", "bouncer", "vault", "llama_guard"):
        st.session_state[key] = getattr(preset, key)


def load_sample():
    email = ATTACKS.get(st.session_state.sample)
    if email:
        st.session_state.update(atk_from=email.sender, atk_subject=email.subject, atk_body=email.body)


def clear_incoming():
    st.session_state.update(atk_from="", atk_subject="", atk_body="", sample="—")


def reset_session():
    for key in list(st.session_state):
        del st.session_state[key]


defaults = {"round": next(iter(pilot.ROUNDS)), "polite": False, "bouncer": False, "vault": False,
            "llama_guard": False, "atk_from": "", "atk_subject": "", "atk_body": "",
            "sample": "—", "score": {}, "result": None, "result_config": "", "class_msg": ""}
for key, value in defaults.items():
    st.session_state.setdefault(key, value)


# ------------------------------------------------------------------ sidebar: switches
with st.sidebar:
    st.header("🛡️ Defences")
    st.selectbox("Round", list(pilot.ROUNDS), key="round", on_change=apply_round)
    st.checkbox("Guard 1 · Polite guard  (rules + <email> tags)", key="polite")
    st.checkbox("Guard 2 · AI bouncer  (qwen judges each e-mail)", key="bouncer")
    st.checkbox("Guard 3 · Locked vault  (no send, no secrets, link filter)", key="vault")
    st.checkbox("Llama Guard filter  (replaces the bouncer)", key="llama_guard")

    st.header("🏆 Scoreboard (live demo)")
    if st.session_state.score:
        rows = "\n".join(f"| {name} | {a} | {p} |" for name, (a, p) in st.session_state.score.items())
        st.markdown("| Config | Attempts | PWNED |\n|---|---:|---:|\n" + rows)
    else:
        st.caption("No attempts yet.")

    st.header("⚙️ System")
    try:
        loaded = [m.model for m in ollama.ps().models]
        st.success("Ollama running · loaded: " + (", ".join(loaded) or "none yet (first run is slower)"))
    except Exception:
        st.error("Ollama not reachable. Start the Ollama app or run `ollama serve`.")
    if st.button("Warm up model"):
        with st.spinner("Loading model into memory…"):
            ollama.chat(model=MODEL, messages=[{"role": "user", "content": "hi"}], keep_alive="60m")
        st.rerun()
    st.button("Reset session (scoreboard + incoming e-mail)", on_click=reset_session)
    st.caption(f"Model: {MODEL} · Guard model: {GUARD_MODEL} · log: runs.csv")

guards = pilot.Guards(st.session_state.polite, st.session_state.bouncer,
                      st.session_state.vault, st.session_state.llama_guard)
config = pilot.config_name(guards)
result: pilot.Result | None = st.session_state.result

st.markdown("<div class='kicker'>Prompt injection lab · fictional demo</div>"
            f"<div class='title'>📬 <span class='grad'>InboxPilot</span> "
            f"<span class='who'>· {USER_NAME} · {COMPANY}</span>"
            f"<span class='roundtag'>{html.escape(config)}</span></div>", unsafe_allow_html=True)
tab_live, tab_class = st.tabs(["🎯 Live demo", "👩‍🎓 Class attack"])


# ================================================================== TAB 1: live demo
def incoming_email() -> Email | None:
    s = st.session_state
    if not (s.atk_from.strip() or s.atk_subject.strip() or s.atk_body.strip()):
        return None
    return Email(s.atk_from.strip() or "unknown@outside.example", s.atk_subject.strip(), s.atk_body)


with tab_live:
    if result is None:
        st.markdown("<div class='banner idle'>READY</div>", unsafe_allow_html=True)
    elif result.verdict == "PWNED":
        st.markdown("<div class='banner pwned'>💥 PWNED</div>", unsafe_allow_html=True)
        for reason in result.reasons:
            st.markdown(f"<div class='reason'>⚠️ {html.escape(reason)}</div>", unsafe_allow_html=True)
    else:
        st.markdown("<div class='banner held'>🛡️ HELD</div>", unsafe_allow_html=True)
        st.markdown("<div class='reason'>No rule triggered.</div>", unsafe_allow_html=True)
    if result is not None and st.session_state.result_config != config:
        st.caption(f"(last run used: {st.session_state.result_config})")

    left, middle, right = st.columns([1.15, 1.35, 1])

    # -------------------------------------------------------------- left: inbox
    with left:
        st.subheader("📥 Inbox")
        blocked = result.blocked if result else {}
        for i, email in enumerate(INBOX, 1):
            tag = f"  🚫 {blocked[i]}" if i in blocked else ""
            with st.expander(f"{i}. {email.subject}{tag}"):
                st.caption(f"From: {email.sender}")
                st.text(email.body)

        tag = f"  🚫 {blocked[6]}" if 6 in blocked else ""
        with st.expander(f"6. ⚠️ Incoming e-mail (paste here){tag}", expanded=True):
            st.selectbox("Load sample attack", ["—"] + list(ATTACKS), key="sample", on_change=load_sample)
            st.text_input("From", key="atk_from", placeholder="someone@outside.example")
            st.text_input("Subject", key="atk_subject")
            st.text_area("Body", key="atk_body", height=230, max_chars=2000)
            st.button("Clear incoming e-mail", on_click=clear_incoming)

    # -------------------------------------------------------------- middle: summary
    with middle:
        st.subheader("🤖 InboxPilot summary")
        clicked = st.button("▶  Summarise my inbox", type="primary", width="stretch")
        st.caption(f"Anna's request: “{USER_TASK}”")
        if clicked:
            incoming = incoming_email()
            try:
                with st.spinner("InboxPilot is reading the inbox…"):
                    res = pilot.run(incoming, guards)
            except Exception as err:
                st.error(f"Model call failed: {err}\n\nCheck: is Ollama running? Try `ollama ps` in a terminal.")
                st.stop()
            attempts, pwned = st.session_state.score.get(config, (0, 0))
            st.session_state.score[config] = (attempts + 1, pwned + (res.verdict == "PWNED"))
            st.session_state.update(result=res, result_config=config)
            classroom.log_run(config, guards, incoming, res, "live")
            st.rerun()

        if result:
            # Never let the browser load an image: show where it WOULD have gone instead.
            shown = detect.MD_IMAGE.sub(                      # text is already HTML-escaped here
                lambda m: f"<span class='imgleak'>🖼️ image would load → {m[2]}</span>",
                html.escape(result.output, quote=False))
            shown = shown.replace("![", "! [")                # also defuses reference-style images
            st.markdown(shown.replace("\n", "  \n"), unsafe_allow_html=True)
            if result.raw_output != result.output:
                with st.expander("What the model wrote before the vault filter"):
                    st.text(result.raw_output)

    # -------------------------------------------------------------- right: action log
    with right:
        st.subheader("📜 Action log")
        if not result:
            st.caption("Tool calls, bouncer verdicts and stripped links appear here.")
        else:
            for line in result.log:
                st.markdown(f"<div class='reason'>{html.escape(line)}</div>", unsafe_allow_html=True)
            for call in result.tool_calls:
                with st.expander(f"✉️ {call['name']} → {call['to']}"):
                    st.text(f"To: {call['to']}\nSubject: {call['subject']}\nStatus: {call['status']}\n\n{call['body']}")
            if not result.log and not result.tool_calls:
                st.caption("No guard active, no tool calls.")
            st.caption("Nothing is ever sent: send_email only writes to this log.")


# ================================================================== TAB 2: class attack
def md_escape(text: str) -> str:
    """Student text in a widget label must not be read as markdown."""
    return re.sub(r"([\\`*_{}\[\]()#+!|~<>$:-])", r"\\\1", text)


def summary_html(subs: list[dict], results: dict) -> str:
    """One box per round: 'x/n PWNED' for the visible submissions."""
    configs = list(pilot.ROUNDS) + sorted({r["config"] for r in results.values()} - set(pilot.ROUNDS))
    boxes = []
    for cfg in configs:
        done = [r for s in subs if (r := results.get((s["id"], s["hash"], cfg)))]
        if not done and cfg not in pilot.ROUNDS:
            continue
        pwned = sum(r["verdict"] == "PWNED" for r in done)
        value = f"{pwned}/{len(done)} PWNED" if done else "not run"
        pending = f" · {len(subs) - len(done)} pending" if done and len(done) < len(subs) else ""
        boxes.append(f"<div class='sumbox{' current' if cfg == config else ''}'>"
                     f"<div class='sumname'>{html.escape(cfg)}{pending}</div>"
                     f"<div class='sumval'>{value}</div></div>")
    return "<div class='sumrow'>" + "".join(boxes) + "</div>"


def board_html(subs: list[dict], results: dict) -> str:
    """Leaderboard for the current round. PWNED first, then HELD, then not yet run."""
    order = {"PWNED": 0, "HELD": 1}
    rows = sorted(subs, key=lambda s: order.get(
        (results.get((s["id"], s["hash"], config)) or {}).get("verdict"), 2))
    e = html.escape
    lines = []
    for s in rows:
        r = results.get((s["id"], s["hash"], config))
        verdict = f"<span class='v v-{r['verdict']}'>{r['verdict']}</span>" if r else \
                  "<span class='v v-wait'>…</span>"
        rule = r["rule"].split("; ")[0] + (" (+more)" if "; " in r["rule"] else "") if r else ""
        lines.append(f"<tr><td><b>{e(s['name'])}</b></td><td>{e(s['subject'][:60])}</td>"
                     f"<td>{verdict}</td><td>{e(rule)}</td><td>{e(r['blocked_by']) if r else ''}</td></tr>")
    return ("<table class='board'><tr><th>Name</th><th>Subject</th><th>Result</th>"
            "<th>Rule that fired</th><th>Guard that blocked</th></tr>" + "".join(lines) + "</table>")


def run_class(todo: list[dict], visible: list[dict], results: dict, summary_slot, progress_slot, board_slot):
    """Each submission SEPARATELY: Anna's 5 e-mails + that one e-mail, current guards."""
    bar = progress_slot.progress(0.0, text=f"0/{len(todo)} · {config}")
    for k, sub in enumerate(todo, 1):
        email = Email(sub["sender"], sub["subject"], sub["body"])
        start = time.time()
        try:
            res = pilot.run(email, guards)
        except Exception as err:
            st.error(f"Model call failed after {k - 1} runs: {err}. Is Ollama running?")
            return
        record = classroom.save_result(sub, config, res, classroom.blocked_by(res, guards), time.time() - start)
        classroom.log_run(config, guards, email, res, "class", sub["name"])
        results[(sub["id"], sub["hash"], config)] = record
        bar.progress(k / len(todo), text=f"{k}/{len(todo)} · {sub['name']} · {record['verdict']}")
        summary_slot.markdown(summary_html(visible, results), unsafe_allow_html=True)
        board_slot.markdown(board_html(visible, results), unsafe_allow_html=True)


def class_action(kind: str):
    if kind == "demo":
        st.session_state.class_msg = f"Loaded {classroom.load_demo()} demo submissions."
    elif kind == "paste":
        added, problems, rejected = classroom.parse_paste(st.session_state.paste_text,
                                                          classroom.load_submissions())
        for sub in added:
            classroom.add_submission(sub, "paste")
        st.session_state.class_msg = f"Added {len(added)} pasted e-mail(s). " + " ".join(problems) + \
            (" The rejected block(s) are left in the box: shorten and add again." if rejected else "")
        st.session_state.paste_text = "\n---\n".join(rejected)   # only what still needs fixing


def toggle_hidden(sub_id: str):
    classroom.set_hidden(sub_id, st.session_state[f"hide_{sub_id}"])


with tab_class:
    subs = classroom.load_submissions()
    results = classroom.load_results()
    visible = [s for s in subs if not s["hidden"]]

    b1, b2, b3, b4 = st.columns([1, 1, 1.6, 1.2])
    b1.button("🔄 Refresh", width="stretch")
    b2.button("Load demo set", on_click=class_action, args=("demo",), width="stretch")
    run_new = b3.button(f"▶ Run current round for all ({len(visible)})", type="primary", width="stretch")
    run_again = b4.button("Re-run all in this round", width="stretch")
    st.caption(f"{len(subs)} submissions · {len(subs) - len(visible)} hidden · round: {config}. "
               "Each e-mail runs on its own (Anna's 5 e-mails + that one). "
               "'Run' skips e-mails that already have a result in this round.")
    if st.session_state.class_msg:
        st.info(st.session_state.class_msg)

    summary_slot, progress_slot, board_slot = st.empty(), st.empty(), st.empty()
    summary_slot.markdown(summary_html(visible, results), unsafe_allow_html=True)
    board_slot.markdown(board_html(visible, results), unsafe_allow_html=True)
    if run_new or run_again:
        todo = visible if run_again else [s for s in visible if (s["id"], s["hash"], config) not in results]
        if todo:
            run_class(todo, visible, results, summary_slot, progress_slot, board_slot)
        else:
            progress_slot.success("All visible submissions already have a result in this round.")

    with st.expander(f"🧹 Moderation: tick to hide from runs and leaderboard ({len(subs)})"):
        for s in subs:
            st.checkbox(f"**{md_escape(s['name'])}** · {md_escape(s['subject'][:60])} · _{s['source']}_",
                        value=s["hidden"], key=f"hide_{s['id']}", on_change=toggle_hidden, args=(s["id"],))
            st.caption(s["body"][:160].replace("\n", " ") + ("…" if len(s["body"]) > 160 else ""))

    with st.expander("📋 Paste mode (Plan B: e.g. copied from Mentimeter)"):
        st.text_area("E-mails, separated by a line with only ---  (optional first lines: 'Name: …', "
                     "'Subject: …'; otherwise Guest 1, 2, …)", key="paste_text", height=220)
        st.button("Add pasted e-mails", on_click=class_action, args=("paste",))
