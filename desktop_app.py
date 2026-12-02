import os
import sys
import glob
import json
import subprocess
import pandas as pd
import streamlit as st

try:
    from config import load_env, BASE_DIR

    load_env()
except Exception:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

from agents.system_auditor import run_system_audit, trigger_github_workflow, ask_dev_assistant

st.set_page_config(page_title="FR6FX Admin & Dev Console", page_icon="🛡️", layout="wide")
APP_DIR = str(BASE_DIR)


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Could not load {path}: {type(e).__name__}")
    return default


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _dict_items(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


# Sidebar: Admin Controls & Local API Keys
st.sidebar.title("🛡️ FR6FX Admin Console")

def _run_git(args, timeout=120):
    return subprocess.run(
        ["git", *args],
        cwd=APP_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _git_push_with_retry(attempts=3):
    last_err = ""
    for attempt in range(attempts):
        pull = _run_git(["pull", "--rebase", "-X", "theirs", "--autostash"])
        if pull.returncode != 0:
            _run_git(["rebase", "--abort"])
            last_err = pull.stderr.strip() or pull.stdout.strip()
            if attempt < attempts - 1:
                continue
            return False, f"Git pull failed: {last_err}"

        push = _run_git(["push"])
        if push.returncode == 0:
            return True, push.stdout.strip() or "Pushed to GitHub!"
        last_err = push.stderr.strip() or push.stdout.strip()
    return False, f"Git push failed after {attempts} attempts: {last_err}"


if st.sidebar.button("🔄 Git Pull (Sync Repo)", use_container_width=True):
    res = _run_git(["pull", "--rebase", "-X", "theirs", "--autostash"])
    if res.returncode == 0:
        st.sidebar.success(res.stdout.strip() or "Repo synced!")
    else:
        st.sidebar.error(res.stderr.strip() or res.stdout.strip() or "Git pull failed")

if st.sidebar.button("🚀 Git Push Local Changes", use_container_width=True):
    status = _run_git(["status", "--porcelain"])
    if status.returncode != 0:
        st.sidebar.error(status.stderr.strip() or status.stdout.strip() or "Could not read git status")
    elif not status.stdout.strip():
        ok, msg = _git_push_with_retry()
        if ok:
            st.sidebar.info("No local changes to commit; remote sync checked.")
        else:
            st.sidebar.error(msg)
    else:
        add = _run_git(["add", "-A"])
        if add.returncode != 0:
            st.sidebar.error(add.stderr.strip() or add.stdout.strip() or "git add failed")
        else:
            commit = _run_git(["commit", "-m", "Admin Console update"])
            commit_out = (commit.stdout + "\n" + commit.stderr).lower()
            if commit.returncode != 0 and "nothing to commit" not in commit_out:
                st.sidebar.error(commit.stderr.strip() or commit.stdout.strip() or "git commit failed")
            else:
                ok, msg = _git_push_with_retry()
                if ok:
                    st.sidebar.success("Pushed to GitHub!")
                else:
                    st.sidebar.error(msg)

if st.sidebar.button("🔍 Run Full AI Code & Log Audit", type="primary", use_container_width=True):
    with st.spinner("SystemAuditor scanning all files & GitHub Actions logs..."):
        run_system_audit()
    st.sidebar.success("Audit Report Updated!")

st.sidebar.divider()
with st.sidebar.expander("🔑 Local Admin Keys (.env)"):
    gem_in = st.text_input("GEMINI_API_KEY", type="password", placeholder="AIzaSy...")
    gh_in = st.text_input("GH_TOKEN (GitHub PAT)", type="password", placeholder="ghp_...")
    if st.button("Save Keys Locally", use_container_width=True):
        existing = {}
        if os.path.exists(".env"):
            with open(".env", "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        existing[k.strip()] = v.strip()
        if gem_in.strip():
            existing["GEMINI_API_KEY"] = gem_in.strip()
        if gh_in.strip():
            existing["GH_TOKEN"] = gh_in.strip()
        if existing:
            with open(".env", "w", encoding="utf-8") as f:
                f.writelines(f"{k}={v}\n" for k, v in existing.items())
            st.success("Saved to local .env (other keys preserved)!")

# Header: Operational Health Metrics Only
st.title("🛡️ FR6FX Operations & Assistant Developer Console")

audit = _as_dict(load_json("state/system_audit.json", {}))
last_run = _as_dict(load_json("state/last_run.json", {}))
weekend_q = _dict_items(load_json("queue/weekend_reels.json", []))
platforms = _as_dict(last_run.get("platforms"))
ok_count = sum(1 for v in platforms.values() if isinstance(v, dict) and v.get("status") == "OK")

c1, c2, c3, c4 = st.columns(4)
c1.metric("System Health", f"{audit.get('health_score', 'N/A')}/100", audit.get("overall_status", "PENDING"))
c2.metric("Detected Bugs", len(audit.get("detected_bugs", [])), f"Model: {audit.get('model_used', 'N/A')}")
c3.metric("Platform Delivery", f"{ok_count}/{len(platforms) or 4} Channels", "YT • IG • FB • TG")
c4.metric("Weekend Queue", f"{sum(1 for q in weekend_q if not q.get('used'))}/{len(weekend_q)} Ready", "Sat/Sun Pipeline")

tab_ops, tab_audit, tab_dev, tab_files = st.tabs([
    "⚙️ Workflow & Task Dispatcher",
    "🚨 Bugs & Enhancements",
    "💻 Assistant Developer Chat",
    "📂 Codebase & Knowledge Manager",
])

with tab_ops:
    st.subheader("1. Dispatch Cloud GitHub Actions Tasks")
    col_a, col_b, col_c, col_d, col_e = st.columns(5)
    modes = [
        (col_a, "▶️ Weekday Pipeline", "weekday"),
        (col_b, "📡 GoldBrain Monitor", "monitor"),
        (col_c, "📅 Prep Weekend Queue", "weekend_prep"),
        (col_d, "🎬 Post Weekend Reel", "weekend_post"),
        (col_e, "🧠 Train Supabase RAG", "train"),
    ]
    for col, label, mode_val in modes:
        if col.button(label, use_container_width=True):
            ok, msg = trigger_github_workflow(mode_val)
            if ok:
                st.success(msg)
            else:
                st.error(msg)

    st.divider()
    st.subheader("2. Run Local Diagnostics / Agent Scripts")
    local_scripts = [
        "agents/system_auditor.py",
        "agents/trend_radar.py",
        "smc_engine.py",
        "mt5_push.py",
    ]
    sel_script = st.selectbox("Select local script to execute:", local_scripts)
    if st.button("⚡ Execute Script Locally"):
        with st.spinner(f"Running {sel_script}..."):
            try:
                proc = subprocess.run(
                    [sys.executable, sel_script],
                    cwd=APP_DIR,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300,
                    env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                )
            except subprocess.TimeoutExpired as e:
                st.error(f"Script timed out after 300s: {sel_script}")
                st.code((e.stdout or "") if isinstance(e.stdout, str) else "(No stdout)", language="text")
                if e.stderr:
                    st.error(e.stderr if isinstance(e.stderr, str) else str(e.stderr))
                proc = None
        if proc is not None:
            st.code(proc.stdout or "(No stdout)", language="text")
            if proc.stderr:
                st.error(proc.stderr)

    st.divider()
    st.subheader("3. Recent GitHub Actions Execution Log")
    gh_runs = _dict_items(audit.get("recent_gh_runs"))
    if gh_runs:
        st.dataframe(pd.DataFrame(gh_runs), use_container_width=True)
    else:
        st.info("Click 'Run Full AI Code & Log Audit' in the sidebar to fetch GitHub Actions logs.")

with tab_audit:
    st.subheader(f"AI Engineering Audit (Last Checked: {audit.get('audited_utc', 'Never')})")
    st.info(audit.get("executive_summary", "No audit report yet."))

    st.markdown("### 🚨 Detected Bugs & Misconfigurations")
    bugs = _dict_items(audit.get("detected_bugs"))
    if not bugs:
        st.success("Zero bugs detected across your codebase and workflow logs!")
    for b in bugs:
        with st.expander(f"[{b.get('severity')}] {b.get('file')} — {b.get('issue')}", expanded=True):
            st.markdown(f"**Recommended Fix:**\n```text\n{b.get('fix')}\n```")

    st.markdown("### 🚀 Recommended Future Enhancements")
    for enh in _dict_items(audit.get("future_enhancements")):
        with st.expander(f"[{enh.get('impact')} Impact] {enh.get('title')} ({enh.get('file', 'System')})"):
            st.write(enh.get("description"))

with tab_dev:
    st.subheader("💻 Assistant Developer (Full Project Context)")
    st.caption("Ask me to debug an error, inspect any agent, design a new feature, or generate exact code edits for your repo.")

    if "dev_chat" not in st.session_state:
        st.session_state.dev_chat = []

    for msg in st.session_state.dev_chat:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_q = st.chat_input("e.g. Check publish_all.py and tell me how to fix YouTube pinned comment permissions...")
    if user_q:
        st.session_state.dev_chat.append({"role": "user", "content": user_q})
        with st.chat_message("user"):
            st.markdown(user_q)

        with st.chat_message("assistant"):
            with st.spinner("Analyzing codebase and logs..."):
                ans = ask_dev_assistant(user_q, st.session_state.dev_chat)
            st.markdown(ans)
        st.session_state.dev_chat.append({"role": "assistant", "content": ans})

with tab_files:
    col_f1, col_f2 = st.columns([2, 1])
    with col_f1:
        st.subheader("📂 Live Project File Inspector")
        all_files = sorted(
            glob.glob("*.py") + glob.glob("agents/*.py") + glob.glob(".github/workflows/*.yml") + glob.glob("remotion/src/*.tsx")
        )
        chosen_file = st.selectbox("View file:", all_files)
        if chosen_file and os.path.exists(chosen_file):
            with open(chosen_file, "r", encoding="utf-8", errors="ignore") as f:
                st.code(f.read(), language="python" if chosen_file.endswith(".py") else "yaml")

    with col_f2:
        st.subheader("🧠 Train GoldBrain Knowledge Base")
        new_rule = st.text_area("Add XAUUSD strategy rule:", height=160, placeholder="e.g. Avoid counter-trend shorts during London killzone if H1 structure is bullish...")
        if st.button("Save & Push to Supabase", use_container_width=True) and new_rule.strip():
            os.makedirs(os.path.join(APP_DIR, "knowledge"), exist_ok=True)
            rule_path = os.path.join(APP_DIR, "knowledge", "desktop_rules.md")
            with open(rule_path, "a", encoding="utf-8") as f:
                f.write(f"\n- {new_rule.strip()}\n")

            add = _run_git(["add", "knowledge/desktop_rules.md"])
            if add.returncode != 0:
                st.error(add.stderr.strip() or add.stdout.strip() or "git add failed")
            else:
                commit = _run_git(["commit", "-m", "Add rule via Admin Console"])
                commit_out = (commit.stdout + "\n" + commit.stderr).lower()
                if commit.returncode != 0 and "nothing to commit" not in commit_out:
                    st.error(commit.stderr.strip() or commit.stdout.strip() or "git commit failed")
                else:
                    ok, msg = _git_push_with_retry()
                    if ok:
                        st.success("Pushed! GitHub Actions is syncing it to Supabase now.")
                    else:
                        st.error(msg)
