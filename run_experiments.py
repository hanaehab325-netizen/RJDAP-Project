
import argparse, csv, os, re, signal, subprocess as sp, sys, time
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
SCENARIOS = ("baseline", "crash", "loss", "delayed_ack")


def netem(scenario, n):
    for i in range(1, 5):
        for ns, dev in (("rjdap-s", f"s{i}"), (f"rjdap-w{i}", f"w{i}")):
            cmd = ["ip", "netns", "exec", ns, "tc", "qdisc"]
            sp.run(cmd + ["del", "dev", dev, "root"], capture_output=True)
            if scenario == "loss":
                sp.run(cmd + ["add", "dev", dev, "root", "netem",
                              "loss", "10%", "seed", str(4100+n*10+i)], check=True)
            if scenario == "delayed_ack" and ns == "rjdap-s":
                sp.run(cmd + ["add", "dev", dev, "root",
                              "netem", "delay", "150ms"], check=True)


def read(path):
    return path.read_text(errors="replace") if path.exists() else ""


def stop(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=2)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()


def execute(scenario, n, capture):
    folder = ROOT / "results" / scenario / f"run_{n:02}"
    folder.mkdir(parents=True, exist_ok=True)
    procs, files = [], []
    pcap, crashed, error = None, False, ""

    def launch(script, wid=None):
        env = os.environ.copy()
        args = [sys.executable, "-u", str(ROOT / script)]
        ns = "rjdap-s" if wid is None else f"rjdap-w{wid}"

        if wid:
            args.append(str(wid))
            env["RJDAP_SERVER_IP"] = f"10.77.{wid}.1"
            if scenario == "crash" and wid == 1:
                env["RJDAP_TEST_CRASH"] = "1"
        else:
            env["RJDAP_BIND_IP"] = "0.0.0.0"

        path = folder / ("server.log" if wid is None else f"w{wid}.log")
        f = path.open("w")
        files.append(f)
        p = sp.Popen(["ip", "netns", "exec", ns] + args,
                     cwd=ROOT, env=env, stdout=f, stderr=sp.STDOUT)
        procs.append(p)
        return p

    try:
        netem(scenario, n)

        if capture:
            pcap = sp.Popen(
                ["ip", "netns", "exec", "rjdap-s", "tcpdump",
                 "-U", "-i", "any", "-w", str(folder / "packets.pcap"),
                 "udp", "port", "5000"],
                stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            time.sleep(0.3)
            if pcap.poll() is not None:
                raise RuntimeError("tcpdump failed")

        server = launch("server.py")
        for _ in range(100):
            if "Server started" in read(folder / "server.log"):
                break
            if server.poll() is not None:
                raise RuntimeError("Server startup failed")
            time.sleep(0.1)
        else:
            raise TimeoutError("Server startup timeout")

        for i in range(1, 5):
            launch("worker.py", i)

        deadline = time.monotonic() + 600
        while server.poll() is None and time.monotonic() < deadline:
            if scenario == "crash" and not crashed:
                if "TASK_RECEIVED" in read(folder / "w1.log"):
                    procs[1].kill()
                    procs[1].wait()
                    crashed = True
            time.sleep(0.01)

        if server.poll() is None:
            raise TimeoutError("Server timeout")
        if server.returncode:
            raise RuntimeError("Server failed")

        for p in procs[1:]:
            if p.poll() is None:
                p.wait(timeout=5)

    except (OSError, RuntimeError, TimeoutError, sp.SubprocessError) as e:
        error = str(e)
    finally:
        for p in procs:
            stop(p)
        if pcap is not None and pcap.poll() is None:
            time.sleep(0.5)  # Allow packets buffered by the OS to reach tcpdump.
            pcap.send_signal(signal.SIGINT)  # tcpdump flushes its pcap on SIGINT.
            try:
                pcap.wait(timeout=5)
            except sp.TimeoutExpired:
                stop(pcap)
        for f in files:
            f.close()
        netem("baseline", n)

    text = read(folder / "server.log")
    logs = [read(folder / f"w{i}.log") for i in range(1, 5)]
    done = [int(x) for x in re.findall(r"Task (\d+) done \(", text)]
    calculations = [tuple(map(int, x)) for log in logs for x in
                    re.findall(r"Task (\d+): (\d+) \+ (\d+) = (\d+)", log)]
    valid = {t for t, a, b, c in calculations
             if a == t and b == 2*t and c == 3*t}
    duration = re.search(r"All 1000 tasks completed in ([\d.]+)s", text)

    def metric(key):
        values = re.findall(rf"{key}=(\d+)", text)
        return int(values[-1]) if values else 0

    pc = folder / "packets.pcap"
    saved = pc.exists() and pc.stat().st_size > 24
    reassigned = metric("reassigned_task_count")
    duplicates = metric("duplicate_results_dropped")
    idle = [re.search(r"worker_idle_time_ms=([\d.]+)", x) for x in logs]
    duplicate_exec = len(calculations) - len({x[0] for x in calculations})

    passed = (not error and len(done) == len(set(done)) == 1000
              and len(valid) == 1000 and duration is not None
              and (scenario != "baseline" or duplicate_exec == 0)
              and (scenario != "crash" or (crashed and reassigned > 0))
              and (scenario != "loss" or duplicates > 0)
              and (not capture or saved))

    return dict(
        scenario=scenario, run=n, status="PASS" if passed else "FAIL",
        completed=len(set(done)),
        seconds=float(duration[1]) if duration else "",
        reassigned=reassigned, duplicates=duplicates,
        duplicate_executions=duplicate_exec,
        idle_ms=sum(float(x[1]) for x in idle) if all(idle) else "",
        pcap="SAVED" if saved else "MISSING" if capture else "NOT_REQUESTED",
        error=error
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", choices=(*SCENARIOS, "all"), default="all")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--capture-runs", type=int, default=2)
    a = p.parse_args()

    if a.runs < 1 or not 0 <= a.capture_runs <= a.runs:
        p.error("Invalid run settings")
    if not sys.platform.startswith("linux") or os.geteuid() != 0:
        p.error("Run using sudo on Ubuntu")

    rows = []
    for scenario in SCENARIOS if a.scenario == "all" else (a.scenario,):
        for n in range(1, a.runs + 1):
            result = execute(scenario, n, n <= a.capture_runs)
            rows.append(result)
            print(f"{scenario} {n}: {result['status']} "
                  f"{result['completed']}/1000 {result['error']}", flush=True)

    out = ROOT / "results"
    with (out / "raw_measurements.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    with (out / "summary.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Scenario", "Metric", "Min", "Median", "Max"])
        for scenario in dict.fromkeys(r["scenario"] for r in rows):
            for key in ("seconds", "reassigned", "duplicates", "idle_ms"):
                values = [float(r[key]) for r in rows
                          if r["scenario"] == scenario
                          and r["status"] == "PASS" and r[key] != ""]
                w.writerow([scenario, key,
                            min(values) if values else "",
                            median(values) if values else "",
                            max(values) if values else ""])

    print(f"Finished: {sum(r['status']=='PASS' for r in rows)}/{len(rows)} PASS")
    sys.exit(any(r["status"] != "PASS" for r in rows))


if __name__ == "__main__":
    main()
