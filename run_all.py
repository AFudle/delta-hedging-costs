"""Run the pipeline one stage at a time: python run_all.py --stage <name>

Stages, in build order. Each is a plain script that can also be run on its own.
  fetch        01_fetch_deribit.py   pulls and caches the Deribit tape (public endpoints, no key)
  universe     02_universe.py        cohort selection, decision-time step tables, exclusion tables
  tests        tests.py              tests 1 to 9 and the inference helper checks
  laws         05_sim_laws.py        H1 to H4 and H1b in simulation, tables and figures
  feasibility  08_feasibility.py     survivor counts under other entry windows and iv ages
  all          everything above, in that order

There is no cohort hedging stage. Kill criterion 1 fired at the universe stage (2 expiry
clusters survive against 30 required) and the build rules say stop there: no P1 or P2 is
computed on any split and the test split is never opened by this script.
`python 02_universe.py --include-test` is the only way to open it, and it records the commit.
"""
import argparse
import subprocess
import sys
import time

STAGES = {
    "fetch": "01_fetch_deribit.py",
    "universe": "02_universe.py",
    "tests": "tests.py",
    "laws": "05_sim_laws.py",
    "feasibility": "08_feasibility.py",
}
ORDER = ["fetch", "universe", "tests", "laws", "feasibility"]


def run_stage(name: str) -> None:
    script = STAGES[name]
    print(f"== {name}: python {script}")
    t = time.time()
    rc = subprocess.run([sys.executable, script]).returncode
    print(f"== {name} finished in {time.time() - t:.0f} s, exit {rc}")
    if rc:
        sys.exit(rc)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=list(STAGES) + ["all", "cohort"])
    args = ap.parse_args()
    if args.stage == "cohort":
        sys.exit("cohort hedging is not built: kill criterion 1 fired at the universe stage, see results.md")
    for name in (ORDER if args.stage == "all" else [args.stage]):
        run_stage(name)


if __name__ == "__main__":
    main()
