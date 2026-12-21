"""
Repeat the closed-loop experiment on several independent weather scenarios (seeds) and
aggregate the results: mean +- standard deviation per controller.

The forecasting model was trained on seed-42 weather only, so every other seed is a weather
sequence the model has never seen.

Usage:
    python run_seeds.py                       # seeds 42 7 11 23 101
    python run_seeds.py --seeds 42 7 11
"""
import argparse
import subprocess
import sys

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--seeds", type=int, nargs="+", default=[42, 7, 11, 23, 101])
ap.add_argument("--min_run", type=int, default=0, help="minimum pump run for the twin controller (minutes)")
a = ap.parse_args()

frames = []
for k, seed in enumerate(a.seeds, 1):
    print(f"[{k}/{len(a.seeds)}] weather seed {seed} ...", flush=True)
    r = subprocess.run([sys.executable, "closed_loop.py", "--seed", str(seed), "--min_run", str(a.min_run)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr)
        sys.exit("closed_loop.py failed - is forecast_model_v2.joblib present? "
                 "(run train_forecast_v2.py first)")
    df = pd.read_csv("closed_loop_results.csv")
    df.insert(0, "Seed", seed)
    frames.append(df)

allr = pd.concat(frames, ignore_index=True)
tag = f"_minrun{a.min_run}" if a.min_run else ""
allr.to_csv(f"all_seeds_results{tag}.csv", index=False)

stress_col = [c for c in allr.columns if c.startswith("Stress")][0]
metrics = ["Water (L)", stress_col, "Over-wet min (>35%)", "Min soil (%)", "Mean soil (%)", "Pump starts"]
order = ["schedule", "threshold", "twin"]

print("\n================ Per seed ================")
print(allr.to_string(index=False))

print(f"\n========= Mean +- std over {len(a.seeds)} weather scenarios (test days 22-30) =========\n")
out = []
for c in order:
    d = allr[allr["Controller"] == c]
    row = {"Controller": c}
    for m in metrics:
        row[m] = f"{d[m].mean():.1f} +- {d[m].std():.1f}"
    out.append(row)
summary = pd.DataFrame(out)
print(summary.to_string(index=False))
summary.to_csv(f"summary_mean_std{tag}.csv", index=False)

# how often does the twin match the best water use / avoid stress?
tw = allr[allr["Controller"] == "twin"].set_index("Seed")
th = allr[allr["Controller"] == "threshold"].set_index("Seed")
sc = allr[allr["Controller"] == "schedule"].set_index("Seed")
print("\nSeeds where the schedule controller caused plant stress:", int((sc[stress_col] > 0).sum()), "of", len(a.seeds))
print("Seeds where the twin caused plant stress               :", int((tw[stress_col] > 0).sum()), "of", len(a.seeds))
print("Twin water vs threshold water (per seed, %)            :",
      ((tw['Water (L)'] / th['Water (L)'] - 1) * 100).round(1).tolist())
print(f"\nsaved: all_seeds_results{tag}.csv, summary_mean_std{tag}.csv")
