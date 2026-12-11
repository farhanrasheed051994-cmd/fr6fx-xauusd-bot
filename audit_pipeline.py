import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(".")
IGNORE_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "assets", ".vscode"}

def get_repo_files():
    files = []
    for p in ROOT.rglob("*"):
        if p.is_file() and not any(part in IGNORE_DIRS for part in p.parts):
            files.append(p.as_posix())
    return sorted(files)

def check_python_files(py_files):
    errors = []
    defined_imports = {}
    for pf in py_files:
        p = pathlib.Path(pf)
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append(f"BOM detected in {pf}")
        txt = raw.decode("utf-8", errors="replace")
        if pf != "audit_pipeline.py" and ("\u00e2\u20ac" in txt or "\u00c3" in txt):
            errors.append(f"Encoding glitch (mojibake) in {pf}")
        # Emoji that were destroyed by a bad save show up as literal "??" / "?" before markup.
        if pf != "audit_pipeline.py" and re.search(r'["\']\?{1,2}\s*<[a-z]|["\']\?\?\s', txt):
            errors.append(f"Corrupted emoji ('??') inside a string in {pf}")
        try:
            tree = ast.parse(txt, filename=pf)
        except SyntaxError as e:
            errors.append(f"SyntaxError in {pf} line {e.lineno}: {e.msg}")
            continue

        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.replace(".", "/"))
        defined_imports[pf] = imports
    return errors, defined_imports


def check_text_files():
    """.gitignore / workflow must be valid UTF-8 (a UTF-16 .gitignore silently ignores nothing)."""
    errors = []
    for name in (".gitignore", "requirements.txt", ".github/workflows/fr6fx_automation.yml"):
        path = pathlib.Path(name)
        if not path.exists():
            continue
        raw = path.read_bytes()
        if b"\x00" in raw or raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            errors.append(f"{name} is not UTF-8 (UTF-16/NUL bytes found)")
            continue
        txt = raw.decode("utf-8", errors="replace")
        if name.endswith(".yml") and re.search(r'(^|["\'\s])\?\?\s+[A-Za-z]', txt, re.M):
            errors.append(f"Corrupted emoji ('??') in {name}")
    # Remotion sources: a corrupted emoji ends up burned into the published video.
    for path in sorted(pathlib.Path("remotion/src").glob("*.tsx")):
        txt = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"(^|>)[ \t]*\?\?[ \t]+[A-Z]", txt, re.M):
            errors.append(f"Corrupted emoji ('??') rendered in {path.as_posix()}")
    return errors


def check_workflow_paths(all_files):
    wf = pathlib.Path(".github/workflows/fr6fx_automation.yml")
    if not wf.exists():
        return ["Missing .github/workflows/fr6fx_automation.yml"]
    txt = wf.read_text(encoding="utf-8")
    errors = []
    for m in re.finditer(r"python\s+([a-zA-Z0-9_./-]+\.py)", txt):
        script = m.group(1)
        if script not in all_files:
            errors.append(f"Workflow references missing script: {script}")
    return errors

def check_orphans(py_files, defined_imports):
    entrypoints = {
        "analyze_session.py",
        "video_editor.py",
        "publish_all.py",
        "mt5_push.py",
        "audit_pipeline.py",
        "agents/gold_brain.py",
        "agents/system_auditor.py",
        "agents/train_gold_brain.py",
    }
    referenced = set(entrypoints)
    for pf, imps in defined_imports.items():
        for imp in imps:
            if f"{imp}.py" in py_files:
                referenced.add(f"{imp}.py")
    return sorted([pf for pf in py_files if pf not in referenced and not pf.endswith("__init__.py")])

def check_schema_contracts():
    errors = []
    smc_txt = pathlib.Path("smc_engine.py").read_text(encoding="utf-8")
    for key in ("live_price", "m5_status", "m5_confirmed", "equilibrium", "supply_zone", "demand_zone", "watch_low", "watch_high", "invalidation", "trade_setup", "dxy_bias", "bias_label", "gold_ask", "dxy_stale", "exported_utc", "mt5_age_mins"):
        if f'"{key}"' not in smc_txt:
            errors.append(f"smc_engine.py missing expected output key: {key}")

    ve_txt = pathlib.Path("video_editor.py").read_text(encoding="utf-8")
    tsx_txt = pathlib.Path("remotion/src/TradingViewReel.tsx").read_text(encoding="utf-8")
    if '"stageTimes": [t2, t3, t4, t5, t6]' not in ve_txt:
        errors.append("video_editor.py stageTimes does not emit 5 cues [t2..t6]")
    if "const [t2 = 4, t3 = 9, t4 = 14, t5 = 18, t6 = 22] = stageTimes;" not in tsx_txt:
        errors.append("TradingViewReel.tsx stageTimes destructuring mismatch")
    return errors

def main():
    all_files = get_repo_files()
    py_files = [f for f in all_files if f.endswith(".py")]
    py_errors, imports_map = check_python_files(py_files)
    wf_errors = check_workflow_paths(all_files)
    orphans = check_orphans(py_files, imports_map)
    schema_errors = check_schema_contracts()
    py_errors += check_text_files()

    print("=== FR6FX FULL-STACK ALIGNMENT AUDIT ===")
    print(f"Tracked files: {len(all_files)} | Python modules: {len(py_files)}")
    print(f"1. Syntax/BOM/Encoding: {'PASS' if not py_errors else 'FAIL -> ' + str(py_errors)}")
    print(f"2. Workflow Paths:      {'PASS' if not wf_errors else 'FAIL -> ' + str(wf_errors)}")
    print(f"3. Schema Contracts:    {'PASS' if not schema_errors else 'FAIL -> ' + str(schema_errors)}")
    print(f"4. Orphaned Scripts:    {'NONE' if not orphans else 'WARN -> ' + str(orphans)}")

    if py_errors or wf_errors or schema_errors:
        sys.exit(1)

if __name__ == "__main__":
    main()
