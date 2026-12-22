import os, socket, sys, time
from datetime import datetime
from protocol import MessageType as M, decode_message, fragment_message, reassemble_fragments

if len(sys.argv) != 2 or not sys.argv[1].isdigit() or not 1 <= int(sys.argv[1]) <= 4:
    sys.exit("Usage: python worker.py <1-4>")

WID = int(sys.argv[1])
SERVER = (os.getenv("RJDAP_SERVER_IP", "127.0.0.1"), int(os.getenv("RJDAP_SERVER_PORT", "5000")))
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(0.2)

cache, pending, parts = {}, {}, {}
last_join = last_beat = 0
idle, waiting = 0, time.monotonic()


def log(msg):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S.%f}] [Worker {WID}] {msg}", flush=True)


def send(kind, task=0, attempt=0, data=b""):
    for packet in fragment_message(kind, task, WID, attempt, data):
        sock.sendto(packet, SERVER)
        log(f"SEND {kind.name} task={task} attempt={attempt} bytes={len(packet)} dest={SERVER}")


try:
    while True:
        now = time.monotonic()

        if now - last_beat >= 1:
            send(M.HEARTBEAT)
            last_beat = now

        if not cache and now - last_join >= 1:
            send(M.WORKER_JOIN)
            last_join = now

        for task, (attempt, sent, retries) in list(pending.items()):
            if now - sent >= 0.5 and retries < 5:
                send(M.TASK_RESULT, task, attempt, cache[task])
                pending[task] = (attempt, now, retries + 1)
                log(f"RETRANSMIT task={task}")

        try:
            packet, _ = sock.recvfrom(2048)
        except socket.timeout:
            continue
        except ConnectionResetError as error:
            log(f"SOCKET_RESET {error}")
            continue

        log(f"RECV datagram bytes={len(packet)} src=server")
        if packet == b"STOP":
            log("RECV STOP")
            break

        try:
            kind, task, wid, attempt, data = decode_message(packet)
        except ValueError as error:
            log(f"DROP invalid_packet {error}")
            continue

        log(f"DECODE {kind.name} task={task} attempt={attempt} bytes={len(packet)}")
        if wid != WID:
            continue

        if kind == M.ACK_RESULT:
            if task in pending and pending[task][0] == attempt:
                del pending[task]
                log(f"ACK_RESULT task={task}")
            continue

        if kind != M.TASK_DISPATCH or len(data) < 4:
            continue

        index = int.from_bytes(data[:2], "big")
        total = int.from_bytes(data[2:4], "big")
        if total < 1 or index >= total:
            continue

        key = (task, attempt)
        entry = parts.setdefault(key, {})
        entry[index] = packet
        if len(entry) != total:
            continue

        try:
            payload = reassemble_fragments(list(entry.values()))
            del parts[key]

            if task not in cache:
                a, b = map(int, payload.decode().split(":"))
                if a != task or b != 2 * task:
                    continue

                if os.getenv("RJDAP_TEST_CRASH") == "1":
                    log(f"TASK_RECEIVED task={task}")
                    time.sleep(3)

                idle += (time.monotonic() - waiting) * 1000
                cache[task] = str(a + b).encode()
                log(f"Task {task}: {a} + {b} = {a+b}")

            send(M.TASK_RESULT, task, attempt, cache[task])
            pending[task] = (attempt, time.monotonic(), 0)
            waiting = time.monotonic()

        except (ValueError, UnicodeDecodeError):
            continue

finally:
    log(f"worker_idle_time_ms={idle:.2f}")
    sock.close()
