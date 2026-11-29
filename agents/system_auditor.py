import os
import re
import glob
import json
import subprocess
from datetime import datetime, timezone
import requests

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None


def load_local_env():
    """Loads local .env keys on Windows PC if present (never committed to Git)."""
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _clean_repo(raw):
    """Return owner/repo from env, otherwise derive it from the git remote."""
    r = str(raw or "").strip()
    if r:
        return r.strip("/")
    try:
        url = subprocess.check_output(
            ["git", "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        m = re.search(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?$", url)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""

def _get_keys():
    load_local_env()
    return (
        os.environ.get("GEMINI_API_KEY", "").strip(),
        os.environ.get("GH_TOKEN", "").strip(),
        _clean_repo(os.environ.get("GITHUB_REPOSITORY")),
    )


def _gemini_model_candidates(default=None):
    raw = os.environ.get("GEMINI_MODELS", "").strip()
    if raw:
        candidates = [m.strip() for m in raw.split(",") if m.strip()]
        if candidates:
            return candidates
    return list(default or ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"])


def get_project_codebase_digest(max_chars_per_file=12000):
    """Reads all core project files so SystemAuditor has complete architectural awareness."""
    patterns = [
        "*.py",
        "agents/*.py",
        ".github/workflows/*.yml",
        "remotion/src/*.tsx",
        "requirements.txt",
    ]
    files = []
    for p in patterns:
        files.extend(glob.glob(p))

    digest = []
    for fp in sorted(set(files)):
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            snippet = content[:max_chars_per_file]
            if len(content) > max_chars_per_file:
                snippet += f"\n... [truncated {len(content) - max_chars_per_file} chars]"
            digest.append(f"=== FILE: {fp} ({len(content)} bytes) ===\n{snippet}")
        except Exception as e:
            digest.append(f"=== FILE: {fp} [READ ERROR: {e}] ===")
    return "\n\n".join(digest)


GH_API_BASE = "https://" + ".".join(["api", "github", "com"]) + "/repos"


def fetch_recent_gh_runs(limit=10):
    _, gh_token, repo = _get_keys()
    if not repo:
        print("GitHub repo could not be resolved; skipping Actions API.")
        return []
    url = f"{GH_API_BASE}/{repo}/actions/runs?per_page={limit}"
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        if resp.status_code == 200:
            runs = resp.json().get("workflow_runs", [])
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "event": r["event"],
                    "status": r["status"],
                    "conclusion": r["conclusion"],
                    "created_at": r["created_at"],
                    "html_url": r["html_url"],
                }
                for r in runs
            ]
        else:
            print(f"GitHub API returned HTTP {resp.status_code}: {resp.text[:160]}")
    except Exception as e:
        print(f"GitHub API fetch warning: {e}")
    return []


def trigger_github_workflow(mode="auto"):
    """Dispatches the GitHub Actions workflow remotely from the Desktop Admin App."""
    _, gh_token, repo = _get_keys()
    if not gh_token:
        return False, "Missing GH_TOKEN in local .env file. Add GH_TOKEN=ghp_... to trigger remote workflows."

    if not repo:
        return False, "GITHUB_REPOSITORY is missing and git remote could not be read."

    wf_files = glob.glob(".github/workflows/*.yml") + glob.glob(".github/workflows/*.yaml")
    wf_name = os.path.basename(wf_files[0]) if wf_files else "fr6fx_automation.yml"

    try:
        ref = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        ref = "main"
    if not ref or ref == "HEAD":
        ref = "main"

    url = f"{GH_API_BASE}/{repo}/actions/workflows/{wf_name}/dispatches"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {gh_token}",
    }
    resp = requests.post(url, headers=headers, json={"ref": ref, "inputs": {"mode": mode}}, timeout=15)
    if resp.status_code == 204:
        return True, f"Triggered GitHub workflow '{wf_name}' on '{repo}' with mode='{mode}'!"
    return False, f"GitHub API Error ({resp.status_code}): {resp.text[:250]}"

def read_json_safe(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            return {"_corrupt_error": str(e)}
    return default


def run_system_audit():
    gemini_key, _, _ = _get_keys()
    gh_runs = fetch_recent_gh_runs(10)
    last_run = read_json_safe("state/last_run.json", {})
    weekend_q = read_json_safe("queue/weekend_reels.json", [])
    if not isinstance(weekend_q, list):
        weekend_q = []
    analytics_log = read_json_safe("state/analytics_log.json", [])
    if not isinstance(analytics_log, list):
        analytics_log = []
    code_digest = get_project_codebase_digest(max_chars_per_file=40000)

    client = genai.Client(api_key=gemini_key) if (genai and gemini_key) else None

    prompt = f"""
You are SystemAuditor, the Lead Systems Administrator and Senior AI Developer for the FR6FX Multi-Agent Automation Project.
You have complete visibility into the repository's source files, GitHub Actions execution logs, platform publishing states, and weekend queues.

Inspect everything thoroughly for:
1. Code bugs, syntax/path issues, regex flaws, missing error handlers, or API scope gaps.
2. Operational workflow bottlenecks across Weekday Runs, 30-min Monitor, Saturday Prep, Weekend Publishing, and Knowledge Sync.
3. High-impact engineering enhancements to improve reliability, self-healing, and automation autonomy.

RECENT GITHUB ACTIONS RUNS:
{json.dumps(gh_runs, indent=2)}

LAST PUBLISH RUN TELEMETRY:
{json.dumps(last_run, indent=2)}

RECENT PLATFORM LOG (last 10 entries):
{json.dumps(analytics_log[-10:], indent=2)}

WEEKEND QUEUE ({len(weekend_q)} items):
{json.dumps([{"slot": q.get("slot"), "used": q.get("used"), "hook": q.get("hook_headline")} for q in weekend_q], indent=2)}

COMPLETE PROJECT SOURCE DIGEST:
{code_digest}

Return ONLY valid JSON:
{{
  "health_score": 1-100,
  "overall_status": "HEALTHY" or "WARNING" or "CRITICAL",
  "executive_summary": "3-4 sentence engineering assessment of workflow health and architecture",
  "detected_bugs": [
    {{"severity": "HIGH/MEDIUM/LOW", "file": "exact filename", "issue": "Technical explanation", "fix": "Exact code or config fix"}}
  ],
  "future_enhancements": [
    {{"title": "Engineering upgrade", "impact": "High/Medium", "file": "target file", "description": "Actionable implementation details"}}
  ]
}}
"""

    audit = None
    model_errors = []
    if client:
        for model_name in _gemini_model_candidates(
            ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
        ):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.25),
                )
                if resp and resp.text:
                    audit = json.loads(resp.text)
                    audit["model_used"] = model_name
                    break
            except Exception as e:
                model_errors.append(f"{model_name}: {e}")
                print(f"SystemAuditor {model_name} warning: {e}")

    if not isinstance(audit, dict):
        audit = None
    if not audit:
        audit = {
            "health_score": 80,
            "overall_status": "WARNING",
            "model_used": "offline-fallback",
            "executive_summary": "Gemini audit unavailable; deterministic fallback report generated. Check GEMINI_API_KEY/GEMINI_MODELS and model availability.",
            "detected_bugs": [],
            "future_enhancements": [],
        }
        if model_errors:
            audit["fallback_reason"] = "All Gemini model candidates failed."
            audit["model_errors"] = model_errors[:5]

    # Append fallback diagnostics instead of overwriting the model's findings.
    if not audit.get("detected_bugs"):
        audit["detected_bugs"] = []
        if not gemini_key:
            audit["detected_bugs"].append({
                "severity": "MEDIUM",
                "file": ".env",
                "issue": "Local GEMINI_API_KEY missing or unreachable",
                "fix": "Ensure .env contains GEMINI_API_KEY=your_key and GH_TOKEN=your_token",
            })
        failed = [
            f"{r.get('published_utc', '?')}: {[k for k, v in (r.get('platforms') or {}).items() if isinstance(v, dict) and v.get('status') == 'ERROR']}"
            for r in analytics_log[-10:]
            if isinstance(r, dict)
            and any(isinstance(v, dict) and v.get("status") == "ERROR" for v in (r.get("platforms") or {}).values())
        ]
        if failed:
            audit["detected_bugs"].append({
                "severity": "HIGH",
                "file": "state/analytics_log.json",
                "issue": f"Recent platform failures: {'; '.join(failed[-3:])}",
                "fix": "Inspect the detail field, rotate the affected token, and re-run the failed platform.",
            })

    audit["audited_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    audit["recent_gh_runs"] = gh_runs

    os.makedirs("state", exist_ok=True)
    with open("state/system_audit.json", "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    return audit


def ask_dev_assistant(user_question, chat_history):
    """Interactive Senior Developer & Admin Co-Pilot with full codebase + log context."""
    gemini_key, _, _ = _get_keys()
    if not gemini_key or not genai:
        return "Please add `GEMINI_API_KEY=your_key` to `.env` so I can inspect your code and answer."

    client = genai.Client(api_key=gemini_key)
    code_digest = get_project_codebase_digest(max_chars_per_file=20000)
    last_run = read_json_safe("state/last_run.json", {})
    audit = read_json_safe("state/system_audit.json", {})

    history_str = "\n".join([f"{m['role'].upper()}: {m['content']}" for m in chat_history[-6:]])

    prompt = f"""
You are the Lead Systems Administrator and Senior Assistant Developer for the FR6FX Multi-Agent Automation Project.
You have full knowledge of every Python agent, GitHub Actions workflow, Remotion component, and state file in this project.
When the user asks you to debug an issue, explain a workflow, write a new feature, or modify a file, give exact, production-ready code referencing the exact filenames in this repo.

LATEST AUDIT REPORT:
{json.dumps(audit.get('detected_bugs', []), indent=2)}

LAST RUN STATE:
{json.dumps(last_run, indent=2)}

COMPLETE REPOSITORY CODEBASE:
{code_digest}

RECENT CONVERSATION:
{history_str}

USER REQUEST:
{user_question}
"""

    last_err = "Unknown error"
    for model_name in _gemini_model_candidates(
        ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
    ):
        try:
            resp = client.models.generate_content(model=model_name, contents=prompt)
            if resp and resp.text:
                return resp.text
        except Exception as e:
            last_err = str(e)
    return f"Gemini API Error: {last_err}"


if __name__ == "__main__":
    run_system_audit()
