
import csv
from pathlib import Path
import matplotlib.pyplot as plt

folder = Path("results")
data = list(csv.DictReader(open(folder / "summary.csv")))
names = ["baseline", "crash", "loss", "delayed_ack"]

metrics = {
    "seconds": "Completion Time (s)",
    "reassigned": "Reassigned Tasks",
    "duplicates": "Duplicate Results Dropped",
    "idle_ms": "Worker Idle Time (ms)"
}

for key, title in metrics.items():
    rows = [next((r for r in data if r["Scenario"] == n
                  and r["Metric"] == key), None) for n in names]
    if any(r is None or not r["Median"] for r in rows):
        print(f"Skipping {key}: missing data")
        continue

    values = [float(r["Median"]) for r in rows]
    plt.figure(figsize=(9, 5))
    plt.bar(names, values)
    plt.title(title)
    plt.ylabel(title)
    plt.tight_layout()
    plt.savefig(folder / f"{key}.png", dpi=200)
    plt.close()
    print(f"Saved {key}.png")

import re
from statistics import median

values = []
for scenario in names:
    runs = []
    for folder_path in sorted((folder / scenario).glob("run_*")):
        times = []
        for log in folder_path.glob("w*.log"):
            match = re.search(r"worker_idle_time_ms=([\d.]+)", log.read_text())
            if match:
                times.append(float(match.group(1)))
        if times:
            runs.append(sum(times) / len(times))
    values.append(median(runs) if runs else 0)

plt.figure(figsize=(9, 5))
plt.bar(names, values)
plt.title("Average Worker Idle Time")
plt.ylabel("Idle Time (ms)")
plt.tight_layout()
plt.savefig(folder / "idle_ms.png", dpi=200)
plt.close()
print("Saved idle_ms.png")
