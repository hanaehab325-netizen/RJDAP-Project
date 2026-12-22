import os
import socket
import time
from collections import deque
from datetime import datetime
from protocol import MessageType as M, encode_message, decode_message, fragment_message, reassemble_fragments

TOTAL_TASKS, TOTAL_WORKERS = 1000, 4
TIMEOUT = 5

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((os.getenv("RJDAP_BIND_IP", "127.0.0.1"),
           int(os.getenv("RJDAP_SERVER_PORT", 5000))))
sock.settimeout(0.2)

workers, busy, running, results = {}, {}, {}, {}
attempts, previous, fragments = {}, {}, {}
queue = deque(range(1, TOTAL_TASKS + 1))
reassigned = duplicates = 0
start = None
logfile = open("server.log", "w")


def log(text):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S.%f}] [Server] {text}"
    print(line, flush=True)
    logfile.write(line + "\n")
    logfile.flush()


def send(kind, task, wid, attempt=1, data=b""):
    packet = encode_message(kind, task, wid, attempt, data)
    sock.sendto(packet, workers[wid]["addr"])
    log(f"SEND {kind.name} task={task} worker={wid} attempt={attempt} bytes={len(packet)} dest={workers[wid]['addr']}")


def dispatch():
    global reassigned
    active = [w for w in workers if workers[w]["active"]]
    for wid in active:
        if wid in busy or not queue:
            continue
        task = next((t for t in queue if previous.get(t) != wid), None)
        if task is None:
            if len(active) > 1:
                continue
            task = queue[0]

        queue.remove(task)
        attempt = attempts.get(task, 0) + 1
        attempts[task] = attempt
        busy[wid] = task
        running[task] = (wid, time.monotonic())

        if attempt > 1:
            reassigned += 1
            log(f"TASK_REASSIGNED task={task} worker={wid} attempt={attempt}")

        for packet in fragment_message(
            M.TASK_DISPATCH, task, wid, attempt,
            f"{task}:{task * 2}".encode()
        ):
            sock.sendto(packet, workers[wid]["addr"])
            log(f"SEND TASK_DISPATCH task={task} worker={wid} attempt={attempt} bytes={len(packet)} dest={workers[wid]['addr']}")


def check_timeouts():
    now = time.monotonic()
    for wid, worker in workers.items():
        if worker["active"] and now - worker["seen"] >= TIMEOUT:
            worker["active"] = False
            log(f"WORKER_INACTIVE worker={wid}")

    for task, (wid, sent) in list(running.items()):
        if not workers[wid]["active"] or now - sent >= TIMEOUT:
            del running[task]
            busy.pop(wid, None)
            previous[task] = wid
            queue.appendleft(task)
            log(f"TASK_TIMEOUT task={task} worker={wid}")


def complete(task, wid, attempt, data):
    global duplicates
    if task in results:
        duplicates += 1
        log(f"DUPLICATE_RESULT_DROPPED task={task}")
        send(M.ACK_RESULT, task, wid, attempt)
        return

    if task not in running or attempt > attempts[task]:
        return

    try:
        correct = int(data.decode()) == task * 3
    except (ValueError, UnicodeDecodeError):
        correct = False
    if not correct:
        log(f"INVALID_RESULT task={task}")
        return

    results[task] = task * 3
    owner = running.pop(task)[0]
    busy.pop(owner, None)
    log(f"Task {task} done ({len(results)}/{TOTAL_TASKS})")
    send(M.ACK_RESULT, task, wid, attempt)


log(f"Server started, waiting for {TOTAL_WORKERS} workers...")

try:
    while len(results) < TOTAL_TASKS:
        try:
            packet, addr = sock.recvfrom(2048)
        except socket.timeout:
            packet = None
        except ConnectionResetError:
            continue

        now = time.monotonic()
        if packet:
            log(f"RECV datagram bytes={len(packet)} src={addr}")
            try:
                kind, task, wid, attempt, data = decode_message(packet)
            except ValueError as error:
                log(f"INVALID_PACKET {error}")
                continue

            log(f"DECODE {kind.name} task={task} worker={wid} attempt={attempt}")
            if kind == M.WORKER_JOIN and 1 <= wid <= TOTAL_WORKERS:
                if wid not in workers or not workers[wid]["active"]:
                    workers[wid] = {"addr": addr, "seen": now, "active": True}
                    log(f"Worker {wid} registered: {addr}")
                elif workers[wid]["addr"] == addr:
                    workers[wid]["seen"] = now

                if len(workers) == TOTAL_WORKERS and start is None:
                    start = time.monotonic()
                    log("All workers registered, starting tasks")

            elif wid in workers and workers[wid]["addr"] == addr:
                workers[wid]["seen"] = now
                workers[wid]["active"] = True

                if kind == M.TASK_RESULT:
                    if task in results:
                        complete(task, wid, attempt, b"")
                        continue
                    if len(data) < 4:
                        continue

                    index = int.from_bytes(data[:2], "big")
                    total = int.from_bytes(data[2:4], "big")
                    if not total or index >= total:
                        continue

                    key = (task, wid, attempt)
                    entry = fragments.setdefault(key, {"parts": {}, "time": now})
                    entry["parts"][index] = packet

                    if len(entry["parts"]) == total:
                        try:
                            payload = reassemble_fragments(list(entry["parts"].values()))
                            complete(task, wid, attempt, payload)
                        except ValueError:
                            log(f"INVALID_FRAGMENTS task={task}")
                        del fragments[key]

        if start is not None:
            check_timeouts()
            dispatch()

        for key, entry in list(fragments.items()):
            if now - entry["time"] > 10:
                del fragments[key]

    log(f"All {TOTAL_TASKS} tasks completed in {time.monotonic() - start:.2f}s")
    log(f"reassigned_task_count={reassigned}")
    log(f"duplicate_results_dropped={duplicates}")

except KeyboardInterrupt:
    log("Server interrupted")

finally:
    for worker in workers.values():
        for _ in range(3):
            sock.sendto(b"STOP", worker["addr"])
            log(f"SEND STOP bytes=4 dest={worker['addr']}")
    sock.close()
    logfile.close()
