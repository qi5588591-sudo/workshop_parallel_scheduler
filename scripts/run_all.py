# scripts/run_all.py

"""
Run all final solvers and the feasibility checker.
"""

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(command):
    print("\n>", " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)


def main():
    python = sys.executable

    run([python, "src/solve_q1.py"])
    run([python, "src/solve_q2.py"])
    run([python, "src/solve_q3.py"])
    run([python, "src/solve_q4.py"])
    run([python, "src/check_feasibility.py"])


if __name__ == "__main__":
    main()
