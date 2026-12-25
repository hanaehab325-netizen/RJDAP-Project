
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from protocol import MessageType as M, encode_message, decode_message


if "--victim" in sys.argv:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(1)
    server = ("127.0.0.1", 5000)
    s.sendto(encode_message(M.WORKER_JOIN, 0, 1, 0, b""), server)

    while True:
        try:
            data, _ = s.recvfrom(2048)
            kind, task, wid, attempt, payload = decode_message(data)
            if kind == M.TASK_DISPATCH:
                print(f"Worker 1 crashed during Task {task}", flush=True)
                os._exit(1)
        except socket.timeout:
            s.sendto(encode_message(M.HEARTBEAT, 0, 1, 0, b""), server)

else:
    processes = []

    try:
        with open(ROOT / "crash_server.log", "w") as log:
            server = subprocess.Popen(
                [sys.executable, "-u", "server.py"],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT
            )
            processes.append(server)
            time.sleep(0.5)

            victim = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "--victim"],
                cwd=ROOT
            )
            processes.append(victim)
            time.sleep(0.5)

            for i in range(2, 5):
                processes.append(subprocess.Popen(
                    [sys.executable, "-u", "worker.py", str(i)],
                    cwd=ROOT, stdout=subprocess.DEVNULL
                ))

            victim.wait(timeout=15)
            server.wait(timeout=45)

            for p in processes[2:]:
                p.wait(timeout=5)

        text = (ROOT / "crash_server.log").read_text()
        match = re.search(r"reassigned_task_count=(\d+)", text)

        passed = (
            victim.returncode == 1
            and server.returncode == 0
            and "All 1000 tasks completed" in text
            and match is not None
            and int(match.group(1)) >= 1
        )

        print("CRASH TEST:", "PASS" if passed else "FAIL")
        print("Reassigned:", match.group(1) if match else "N/A")

    except subprocess.TimeoutExpired:
        print("CRASH TEST: FAIL (timeout)")

    finally:
        for p in processes:
            if p.poll() is None:
                p.kill()
            p.wait()
