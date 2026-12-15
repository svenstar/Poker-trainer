"""Three-way all-in equities for the 169 hand classes (for overcalls in short-stack pots).

    python solver/equity3.py                  # build solver/preflop_equity3.npy (a few minutes)
    python solver/equity3.py --samples 4000   # more boards per triple (more precise)

EQ3[a, b, c] = hand class a's share of a three-way all-in pot against b and c (ties
split), from random compatible combos and boards: solver/equity3_fast.c, which reuses the
7-card evaluator of solver/equity_fast.c. The file (19 MB) isn't kept in git: it's built
the first time solver/shortstack8.py needs it (that needs a C compiler: gcc / clang)."""

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from solver.equity_ties import combos  # noqa: E402

SRC = ROOT / "solver" / "equity3_fast.c"
OUT = ROOT / "solver" / "preflop_equity3.npy"


def build_exe(out_dir):
    exe = Path(out_dir) / "equity3_fast"
    for cc in ("gcc", "cc", "clang"):
        try:
            subprocess.run([cc, "-O3", "-o", str(exe), str(SRC)], check=True,
                           capture_output=True)
            return exe
        except (OSError, subprocess.CalledProcessError):
            continue
    return None


def build(samples=2000, jobs=4, out=OUT):
    names = [str(n) for n in np.load(ROOT / "solver" / "preflop_equity.npz")["names"]]
    n = len(names)
    spec = "\n".join(f"{len(c)} " + " ".join(f"{a} {b}" for a, b in c)
                     for c in (combos(h) for h in names))
    with tempfile.TemporaryDirectory() as tmp:
        exe = build_exe(tmp)
        if exe is None:
            return None
        work = [(n - i) * (n - i + 1) / 2 for i in range(n)]   # triples starting at i
        tot, cuts, acc = sum(work), [0], 0
        for i, w in enumerate(work):
            acc += w
            if acc >= tot * len(cuts) / jobs and len(cuts) < jobs:
                cuts.append(i + 1)
        cuts.append(n)
        t0 = time.time()
        procs = [subprocess.Popen([str(exe), str(samples), str(k + 31), str(a), str(b)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                 for k, (a, b) in enumerate(zip(cuts, cuts[1:]))]
        outs = [p.communicate(spec)[0] for p in procs]
    eq = np.full((n, n, n), 1 / 3, dtype=np.float32)
    for line in "".join(outs).splitlines():
        a, b, c, x, y, z = line.split()
        a, b, c = int(a), int(b), int(c)
        x, y, z = float(x), float(y), float(z)
        for (p, q, r), v in (((a, b, c), x), ((b, a, c), y), ((c, a, b), z)):
            eq[p, q, r] = eq[p, r, q] = v
    np.save(out, eq)
    print(f"three-way equities: {time.time() - t0:.0f}s, wrote {out}")
    return eq


def load(build_if_missing=True):
    """EQ3 as a float32 array, or None (not built and no C compiler)."""
    if OUT.is_file():
        return np.load(OUT)
    if build_if_missing:
        print("Building the three-way equity table (once, a few minutes)...")
        return build()
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=2000, help="boards per class triple")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    if build(args.samples, args.jobs) is None:
        sys.exit("no C compiler (gcc / cc / clang) found")


if __name__ == "__main__":
    main()
