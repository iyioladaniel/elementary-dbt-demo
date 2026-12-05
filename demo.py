"""Run the Elementary demo end to end. Works on Linux, macOS and Windows.

    python demo.py setup      dbt deps, then create Elementary's tables
    python demo.py baseline   generate 120 days of orders, then dbt build
    python demo.py break      break yesterday's orders, then dbt build
    python demo.py report     edr report -> report/index.html (+ a before/after copy)
    python demo.py all        reset, setup, baseline, report, break, report
    python demo.py reset      delete shop.duckdb, target/ and report/
"""
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "shop.duckdb"
TARGET = ROOT / "target"
REPORT_DIR = ROOT / "report"

SCRIPTS = sysconfig.get_path("scripts")  # the venv's bin/ (Scripts\ on Windows)

# edr runs its own dbt project from a different folder, so SHOP_DB must be absolute.
# edr 0.26 also prefers a dbt v2 (Fusion) binary over dbt-core if it finds one,
# e.g. at ~/.local/bin/dbt. DBT_RUNNER_METHOD=api pins it to the dbt-core we installed.
ENV = {
    **os.environ,
    "DBT_RUNNER_METHOD": "api",
    "SHOP_DB": str(DB),
    "DBT_PROFILES_DIR": str(ROOT),
    "DO_NOT_TRACK": "1",
}


def find_exe(name: str) -> str:
    """Prefer the dbt/edr installed next to this Python (the venv), then PATH."""
    exe = shutil.which(name, path=SCRIPTS) or shutil.which(name)
    if not exe:
        sys.exit(f"Could not find '{name}'. Activate the virtualenv and run "
                 "'pip install -r requirements.txt' first.")
    return exe


def run(cmd: list[str]) -> list[str]:
    """Run a command from the repo root, stream its output, stop the demo if it fails."""
    print(f"\n$ {' '.join(Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd))}", flush=True)
    proc = subprocess.Popen(cmd, cwd=ROOT, env=ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = []
    for line in proc.stdout:
        print(line, end="", flush=True)
        lines.append(line.rstrip())
    if proc.wait() != 0:
        sys.exit(f"\nStopped: '{Path(cmd[0]).name}' exited with code {proc.returncode}.")
    return lines


def dbt(*args: str) -> list[str]:
    return run([find_exe("dbt"), *args])


def summarise_build(stage: str, output: list[str]) -> dict:
    """Count dbt results from run_results.json; split ordinary dbt tests from Elementary ones."""
    results = json.loads((TARGET / "run_results.json").read_text())["results"]
    nodes = json.loads((TARGET / "manifest.json").read_text())["nodes"]
    shutil.copy(TARGET / "run_results.json", TARGET / f"run_results_{stage}.json")

    def is_elementary(uid: str) -> bool:
        meta = nodes.get(uid, {}).get("test_metadata") or {}
        return meta.get("namespace") == "elementary"

    tests = [r for r in results if r["unique_id"].startswith("test.")]
    dbt_tests = [r for r in tests if not is_elementary(r["unique_id"])]
    el_tests = [r for r in tests if is_elementary(r["unique_id"])]
    summary = {
        "stage": stage,
        "done_line": next((re.sub(r"\x1b\[[0-9;]*m", "", l).strip() for l in output if "Done. PASS=" in l),
                          "(no summary line)"),
        "dbt_tests_passed": sum(r["status"] == "pass" for r in dbt_tests),
        "dbt_tests_total": len(dbt_tests),
        "elementary_warnings": [r["unique_id"].split(".")[2] for r in el_tests if r["status"] == "warn"],
        "elementary_total": len(el_tests),
    }
    (TARGET / f"summary_{stage}.json").write_text(json.dumps(summary, indent=2))
    print_summary(summary)
    return summary


def print_summary(s: dict) -> None:
    print(f"\n=== {s['stage']} ===")
    print(f"dbt build:            {s['done_line']}")
    print(f"ordinary dbt tests:   {s['dbt_tests_passed']} of {s['dbt_tests_total']} passed")
    print(f"Elementary warnings:  {len(s['elementary_warnings'])} of {s['elementary_total']} tests")
    for name in s["elementary_warnings"]:
        print(f"  - {name}")


def amount_is_text() -> bool:
    """True once break_data.py has changed raw.orders.amount to VARCHAR."""
    import duckdb  # installed with dbt-duckdb

    con = duckdb.connect(str(DB), read_only=True)
    try:
        row = con.execute(
            "select data_type from information_schema.columns where table_schema = 'raw' "
            "and table_name = 'orders' and column_name = 'amount'"
        ).fetchone()
    finally:
        con.close()
    return bool(row) and row[0].upper() == "VARCHAR"


# ---- steps -----------------------------------------------------------------

def setup() -> None:
    dbt("deps")
    dbt("run", "--select", "elementary")


def baseline() -> dict:
    run([sys.executable, str(ROOT / "scripts" / "generate_data.py")])
    return summarise_build("baseline", dbt("build", "--exclude", "package:elementary"))


def break_() -> dict:
    run([sys.executable, str(ROOT / "scripts" / "break_data.py")])
    return summarise_build("after_break", dbt("build", "--exclude", "package:elementary"))


def report() -> Path:
    REPORT_DIR.mkdir(exist_ok=True)  # edr will not create the folder itself
    index = REPORT_DIR / "index.html"
    run([find_exe("edr"), "report",
         "--file-path", str(index),
         "--open-browser", "false",
         "--project-dir", str(ROOT),
         "--profiles-dir", str(ROOT)])
    copy = REPORT_DIR / ("report-after.html" if amount_is_text() else "report-before.html")
    shutil.copy(index, copy)
    print(f"\nReport written: {index}\n          copy: {copy}")
    return copy


def reset() -> None:
    for path in (DB, DB.with_name(DB.name + ".wal")):
        path.unlink(missing_ok=True)
    for folder in (TARGET, REPORT_DIR):
        shutil.rmtree(folder, ignore_errors=True)
    print("Removed shop.duckdb, target/ and report/.")


def all_() -> None:
    reset()
    setup()
    before = baseline()
    report()
    after = break_()
    report()
    print("\n" + "=" * 60)
    print("DEMO SUMMARY")
    print_summary(before)
    print_summary(after)
    print(f"\nOpen {REPORT_DIR / 'report-before.html'}\n and {REPORT_DIR / 'report-after.html'}")


STEPS = {"setup": setup, "baseline": baseline, "break": break_,
         "report": report, "all": all_, "reset": reset}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        sys.exit(__doc__)
    STEPS[sys.argv[1]]()
