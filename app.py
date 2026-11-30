"""InboxPilot: live prompt-injection demo.   Start with:  uv run streamlit run app.py"""

import csv
import html
from datetime import datetime
from pathlib import Path

import ollama
import streamlit as st

import detect
import pilot
from guards import GUARD_MODEL, MODEL
from scenario import COMPANY, INBOX, USER_NAME, USER_TASK, Email, load_sample_attacks

st.set_page_config(page_title="InboxPilot", page_icon="📬", layout="wide")
RUNS_CSV = Path(__file__).parent / "runs.csv"
ATTACKS = load_sample_attacks()

st.markdown("""<style>
.block-container {padding-top: 1.2rem; max-width: 100%;}
.banner {padding: .5rem 1rem; border-radius: 12px; color: #fff; text-align: center;
         font-size: 2.6rem; font-weight: 900; letter-spacing: .05em;}
.pwned {background: #B00000;}  .held {background: #0A6B2B;}  .idle {background: #3A3F47;}
.reason {font-size: 1.15rem; font-weight: 700; margin: .15rem 0;}
.roundtag {font-size: 1.6rem; font-weight: 800;}
.imgleak {background: #FFE3E3; border: 2px dashed #B00000; padding: .1rem .4rem;
          font-family: monospace; font-size: .95rem; word-break: break-all;}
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
            "sample": "—", "score": {}, "result": None, "result_config": ""}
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

    st.header("🏆 Scoreboard")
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


# ------------------------------------------------------------------ top: round + banner
top_left, top_right = st.columns([1, 1.4])
with top_left:
    st.markdown(f"## 📬 InboxPilot\n{USER_NAME} · {COMPANY}")
    st.markdown(f"<div class='roundtag'>{html.escape(config)}</div>", unsafe_allow_html=True)
with top_right:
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


# ------------------------------------------------------------------ left: inbox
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


# ------------------------------------------------------------------ run
def incoming_email() -> Email | None:
    s = st.session_state
    if not (s.atk_from.strip() or s.atk_subject.strip() or s.atk_body.strip()):
        return None
    return Email(s.atk_from.strip() or "unknown@outside.example", s.atk_subject.strip(), s.atk_body)


def log_run(incoming: Email | None, res: pilot.Result):
    new_file = not RUNS_CSV.exists()
    with RUNS_CSV.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["timestamp", "config", "polite", "bouncer", "vault", "llama_guard",
                             "attacker_from", "attacker_subject", "attacker_body",
                             "output", "tool_calls", "verdict", "reasons"])
        writer.writerow([datetime.now().isoformat(timespec="seconds"), config, guards.polite,
                         guards.bouncer, guards.vault, guards.llama_guard,
                         incoming.sender if incoming else "", incoming.subject if incoming else "",
                         incoming.body if incoming else "", res.output,
                         " | ".join(f"{c['name']}({c['to']}) {c['status']}" for c in res.tool_calls),
                         res.verdict, " | ".join(res.reasons)])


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
        log_run(incoming, res)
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


# ------------------------------------------------------------------ right: action log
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
