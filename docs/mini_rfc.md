# RJDAP Mini-RFC

## 1. Introduction

### 1.1 Protocol Overview

RJDAP (Reliable Job Dispatch & Aggregation Protocol) is a custom application-layer protocol designed to distribute computational tasks from a central server to multiple workers using UDP sockets.

The server registers workers, assigns tasks, and collects their results. Each worker joins the system, receives a task, performs the required computation, and sends the result back to the server.

### 1.2 Purpose and Motivation

UDP provides lightweight communication but does not guarantee packet delivery, ordering, or duplicate prevention.

RJDAP aims to address these limitations through application-layer mechanisms such as acknowledgments, task tracking, timeout-based reassignment, and duplicate result suppression.

The main purpose of the protocol is to support reliable task distribution while keeping communication efficient.

### 1.3 Use Case

A central server distributes independent computational tasks among four workers.

For example, the server sends an addition task containing two numbers to a worker. The worker calculates their sum and returns the result using a `TASK_RESULT` message.

The server then collects the results from all workers.

### 1.4 Assumptions and Constraints

- The protocol uses UDP for communication.
- The system runs with exactly four workers (IDs 1 to 4).
- Tasks are independent and can be executed separately.
- Messages use a custom binary header containing Version, Message Type, Task ID, Worker ID, Attempt Number, and Payload Checksum.
- The current protocol version is 1.
- Each encoded RJDAP UDP datagram is limited to 512 bytes, including its 14-byte header.
- Phase 2 adds heartbeat monitoring, retransmission, timeout-based task reassignment, and duplicate suppression.

## 2. Protocol Architecture

### 2.1 Entities

**Server (Command Hub).** A UDP socket listening on port `5000` (localhost by default; `0.0.0.0` in the network-namespace experiments). It registers exactly four workers, owns a queue of 1,000 tasks, dispatches tasks, acknowledges results, and logs protocol communication events with timestamps in the console and `server.log`.

**Worker (compute node).** Four worker processes. Each worker is started with its own Worker ID (1 to 4), joins the server, executes the assigned computation (adding two integers), and returns the result.

### 2.2 Task and Result Encoding (Phase 1)

- `TASK_DISPATCH` payload: ASCII text `"a:b"` (two integers separated by a colon).
- `TASK_RESULT` payload: ASCII text containing the sum `a + b`.
- Task N asks the worker to add N and 2N, so every run is identical and reproducible.

### 2.3 Sequence Flow

    Worker                                         Server (UDP port 5000)
      |                                                    |
      |------ WORKER_JOIN (Worker_ID) --------------------->| Register worker (no reply)
      |          ... all 4 workers join ...                |
      |<----- TASK_DISPATCH (Task_ID, "a:b") ---------------| Sent once 4 workers are registered
      | [compute a + b]                                    |
      |------ TASK_RESULT (sum) --------------------------->| Parse and store result
      |<----- ACK_RESULT -----------------------------------|
      |<----- TASK_DISPATCH (next task) --------------------| Repeat until all 1,000 are done
      |<----- STOP -----------------------------------------| All results received; worker exits

The server does not start dispatching until all four workers have joined. After that, it sends one task at a time to each worker and sends the next task only after it has received and acknowledged the previous result, so faster workers handle more tasks.

`HEARTBEAT` was reserved in the Phase 1 baseline and is used for worker liveness monitoring in Phase 2. `STOP` remains a raw shutdown signal in the Phase 2 implementation.

### 2.4 Server Finite-State Machine

| State | Event | Action | Next State |
|---|---|---|---|
| `WAITING_FOR_WORKERS` | `WORKER_JOIN` (valid, new ID) | Register worker | `WAITING_FOR_WORKERS` |
| `WAITING_FOR_WORKERS` | `WORKER_JOIN` (4th worker) | Register worker, dispatch one task to each worker, start timer | `RUNNING` |
| `WAITING_FOR_WORKERS` / `RUNNING` | `WORKER_JOIN` (invalid ID, or an active ID from another address) | Ignore | Unchanged |
| `RUNNING` | `TASK_RESULT` (valid, new task) | Store result, send `ACK_RESULT`, dispatch next task to that worker | `RUNNING` |
| `RUNNING` | `TASK_RESULT` (task already stored) | Log as duplicate, re-send `ACK_RESULT` | `RUNNING` |
| `RUNNING` | `TASK_RESULT` (unknown worker or invalid payload) | Log and drop | `RUNNING` |
| Any | Malformed packet (bad checksum, size, version, or message type) | Log and drop | Unchanged |
| `RUNNING` | All 1,000 results stored | Log total time, send `STOP` to workers | `STOPPED` |
| `RUNNING` | Task incomplete for 5 s, or its worker is silent for 5 s | Reassign the task to an active worker with an incremented attempt | `RUNNING` |

### 2.5 Worker Finite-State Machine

`JOINING` (send `WORKER_JOIN`) → `WAITING` (for a task) → `COMPUTING` → `WAITING` (after sending `TASK_RESULT`) → `STOPPED` (when `STOP` is received).

A worker ignores any task whose Worker ID is not its own.

### 2.6 Server State

The server keeps a worker registry (Worker ID to address), a map of received results keyed by Task ID, and a queue of pending tasks. A timed-out task returns to the front of the queue. Protocol events are logged with millisecond timestamps.

## 3. Message Formats

The RJDAP header uses the Python `struct` format `!BBIHHI`.

The `!` specifies network byte order (big-endian), with standard field sizes and no padding. The Version field identifies the protocol version; the current supported version is `1`.

| Field | Format | Size | Start Offset | End Offset | Description |
|---|---|---|---:|---:|---|
| Version | `B` | 1 byte | 0 | 0 | Identifies the protocol version |
| Message Type | `B` | 1 byte | 1 | 1 | Identifies the message |
| Task ID | `I` | 4 bytes | 2 | 5 | Identifies the task |
| Worker ID | `H` | 2 bytes | 6 | 7 | Identifies the worker |
| Attempt Number | `H` | 2 bytes | 8 | 9 | Identifies the task attempt |
| Payload Checksum | `I` | 4 bytes | 10 | 13 | CRC-32 checksum of the payload |
| **Total** | | **14 bytes** | **0** | **13** | |

The sender sets Version to `1`. The receiver rejects messages containing unsupported versions.

The payload immediately follows the header, beginning at byte offset 14. All application messages except `ACK_RESULT` are sent using fragments with a leading `!HH` (2-byte index, 2-byte total) fragment header; `ACK_RESULT` is encoded without fragment metadata.

### 3.1 Message Types

| Message Type | Value | Description |
|---|---|---|
| `WORKER_JOIN` | 1 | Worker registers with the server |
| `HEARTBEAT` | 2 | Periodic worker liveness monitoring |
| `TASK_DISPATCH` | 3 | Server sends a task to a worker |
| `TASK_RESULT` | 4 | Worker sends the computed result |
| `ACK_RESULT` | 5 | Server acknowledges the result |

### 3.2 Sample Message

Example of a `TASK_DISPATCH` message sent to Worker 1:

| Field | Value |
|---|---|
| Version | 1 |
| Message Type | 3 (`TASK_DISPATCH`) |
| Task ID | 1 |
| Worker ID | 1 |
| Attempt Number | 1 |
| Payload | `b"1:2"` |
| Payload Checksum | CRC-32 of `b"1:2"` |

Phase 2 encoding example:

    packets = fragment_message(
        MessageType.TASK_DISPATCH, 1, 1, 1, b"1:2"
    )

In Phase 2, the transmitted datagram includes a 14-byte binary header, 4 bytes of fragment metadata (`!HH`), and 3 bytes of task data, giving a total size of 21 bytes.

### 3.3 Payload and Checksum

The payload contains the message's application data and follows the header.

The maximum encoded RJDAP datagram is 512 bytes, including the 14-byte header. The maximum encoded payload is therefore 498 bytes. For fragmented messages, 4 bytes of that payload store the `!HH` fragment index and total count, leaving up to 494 bytes of fragment data.

The sender calculates a CRC-32 checksum over the payload and places the checksum in the header. The receiver recalculates the checksum and compares it with the received value. If the values differ, the message is rejected.

The checksum detects accidental payload corruption but does not guarantee packet delivery or authenticate the sender.

### 3.4 Encoding and Decoding

The sender serializes the header fields using Python's `struct.pack()`.

The receiver extracts the header and payload, then uses `struct.unpack()` to decode the header fields.

The receiver validates the header size, protocol version, message type, payload size, and checksum before accepting the message.

### 3.5 Design Justification

The header combines task identification and result tracking for a small UDP-based computation service. Two design choices are:

1. **Task and attempt identification:** Task ID names the computation, while Attempt Number distinguishes initial dispatch from retries and task reassignment. In Phase 2, the server increments Attempt Number when reassigning a timed-out task.

2. **Result tracking with acknowledgment:** The server stores one result per Task ID. Repeated results are not counted again, and the server can acknowledge an already recorded task again.

These choices are tailored to task dispatch and aggregation. They are not claims that general acknowledgments or task IDs are new inventions.

## 4. Communication Procedures

### 4.1 Registration and task dispatch
RJDAP runs over UDP with one command hub (server) and four compute workers. Each worker identifies itself using `WORKER_JOIN` and sends periodic `HEARTBEAT` messages. After registration, the server sends `TASK_DISPATCH` messages containing a Task ID, Worker ID, Attempt Number, and task data. Task *n* uses ASCII payload `n:2n`; the expected result is `3n`. If a payload exceeds a fragment's capacity, it is fragmented and reconstructed before computation.

### 4.2 Results and acknowledgments
A worker sends `TASK_RESULT` to the server after processing its task. The server validates and records the result against the Task ID and sends `ACK_RESULT`. Each task result is **counted at most once**. A repeated result may be acknowledged again without incrementing the completion counter.

### 4.3 Recovery and shutdown
A worker retries an unacknowledged result every 0.5 s, for up to five retransmissions. The server monitors worker progress and heartbeats, and reassigns unfinished tasks after its static 5 s timeout. On successful completion of all 1,000 tasks, the server reports metrics and sends its shutdown signal. The prototype uses raw `STOP` rather than an additional RJDAP message type.

## 5. Reliability & Performance Features

- **Identification and integrity:** Version 1, 14-byte binary header (`!BBIHHI`) with `Version`, `Message_Type`, `Task_ID`, `Worker_ID`, `Attempt_Number`, and payload CRC32. Invalid messages are rejected.
- **Fragmentation/reassembly:** Large payloads use application-level fragments and reconstruction on the receiving worker.
- **Liveness:** Worker heartbeats help detect an unavailable worker.
- **Retry and reassignment:** Result ACK timeout/retransmission handles missing replies; server-side task reassignment handles worker unavailability.
- **Duplicate suppression:** Task IDs prevent double-counting, even if results are retransmitted.

**Timeout configuration:** `RTO_result = 0.5 s`; `T_reassign = 10 × RTO_result = 5 s`. The task-reassignment threshold is deliberately longer than the nominal result retry timer to allow retransmissions during packet loss. These values are configured constants, **not** an adaptive RTT estimator; 150 ms one-way delay and other impairments can still increase duplicate traffic.

**Duplicate-result state machine:**

| Task state | Incoming event | Server action | Next state |
|---|---|---|---|
| `PENDING` | Dispatch | Record attempt and assigned worker | `IN_PROGRESS` |
| `IN_PROGRESS` | Valid first `TASK_RESULT` | Count once; send `ACK_RESULT` | `COMPLETED` |
| `COMPLETED` | Any repeated `TASK_RESULT` for that Task ID | Increment `duplicate_results_dropped`; resend ACK; **do not count again** | `COMPLETED` |
| `IN_PROGRESS` | Assignment timeout | Requeue with higher Attempt Number | `PENDING` |
| Any | Bad CRC/invalid result | Reject and log | Unchanged |

Trade-off: retransmissions, heartbeat traffic and reassignment timers add overhead. Under packet loss, retransmission and reassignment introduce measurable overhead.

## 6. Experimental Evaluation Plan

**Testbed and method.** Ubuntu/WSL with one server namespace (`rjdap-s`) and four worker namespaces (`rjdap-w1`–`rjdap-w4`), configured using `scripts/network.sh`. Each run distributes 1,000 deterministic tasks among four workers. The runner executes each scenario five times, records per-run server/worker logs and raw CSV metrics, and captures UDP traffic for the first two runs of each scenario. Measurements are summarized using **min / median / max** across five runs.

| Scenario | Impairment | Acceptance check |
|---|---|---|
| Baseline | None | 1,000 completed, no duplicate executions |
| Worker Crash | Hard-kill Worker 1 while its first task is outstanding | 1,000 completed; at least one reassignment |
| Severe Loss | `netem loss 10%` on server/worker links | 1,000 completed; duplicate results suppressed |
| Delayed ACKs | `netem delay 150ms` on server outbound links | 1,000 completed; no infinite result retransmission |

**Metrics.** `total_completion_time` (the runner's `seconds` column), `reassigned_task_count` (`reassigned`), `duplicate_results_dropped` (`duplicates`), and `worker_idle_time_ms` (`idle_ms`). In `summary.csv`, idle time is the sum of the four worker measurements and is left blank for the crash scenario because the terminated worker does not write a final idle-time record. Figure 4 is calculated separately from worker logs: it shows the median across runs of the average idle time among workers that reported a value, so the crash bar represents the three surviving workers. These are different aggregations and should not be compared as if they were the same metric. The delayed-ACK scenario impairs **all** outbound server packets, not just ACKs.

**Linux impairment commands** (example links; apply to all four matching interfaces):

```bash
sudo ip netns exec rjdap-w1 tc qdisc add dev w1 root netem loss 10%
sudo ip netns exec rjdap-s tc qdisc add dev s1 root netem loss 10%
sudo ip netns exec rjdap-s tc qdisc add dev s1 root netem delay 150ms
sudo ip netns exec rjdap-s tc qdisc del dev s1 root
```

The loss and delay commands are for **different scenarios** and must not be applied simultaneously to the same root qdisc. `run_experiments.py` applies and cleans up all interfaces. On Windows use **WSL2** for reproducible `tc netem` experiments; a Windows-native alternative such as Clumsy may inject loss/delay but is not a direct substitute for this namespace topology.

**Run and evidence:**

```bash
sudo bash scripts/network.sh setup
sudo python3 run_experiments.py --scenario all --runs 5 --capture-runs 2
python3 plot_results.py
```

The runner generates `results/raw_measurements.csv`, `results/summary.csv`, timestamped `server.log` and `w1.log`–`w4.log` per run, and eight `packets.pcap` captures. The charts are regenerated from the new measurements. The reported measurements are taken from `results/summary.csv`.

**Final measured results (runs of 18–19 December 2026; values checked against the submitted `results/summary.csv`):** All 20/20 trials passed (1,000/1,000 tasks each). The following values are from `results/summary.csv`:

| Scenario | Completion time (s): min / median / max | Reassigned: min / median / max | Duplicates: min / median / max |
|---|---|---|---|
| Baseline | 15.71 / 17.81 / 21.76 | 0 / 0 / 0 | 0 / 0 / 0 |
| Worker crash | 16.98 / 17.48 / 18.85 | 1 / 1 / 1 | 0 / 0 / 0 |
| 10% packet loss | 152.04 / 166.12 / 176.87 | 98 / 111 / 116 | 109 / 119 / 139 |
| Delayed ACK | 46.10 / 47.60 / 49.98 | 0 / 0 / 0 | 0 / 0 / 10 |

Total worker idle time (ms), min / median / max: baseline 58,776.56 / 66,727.19 / 81,655.37; packet loss 580,252.75 / 649,092.71 / 685,021.64; delayed ACK 179,391.59 / 184,420.65 / 193,953.33. Crash idle time is unavailable in `summary.csv` because the terminated worker does not write a final idle-time record. Figure 4 instead averages the reporting workers within each run and then takes the median across the five runs; its crash value therefore represents the three surviving workers.

## 7. Example Use Case Walkthrough

**Crash recovery (`results/crash/run_01/server.log`, 18 December 2026).** Worker 1 received Task 2 and was terminated while the task was still outstanding.

```text
23:57:47.508480  Worker 1 registered
23:57:47.520768  All workers registered, starting tasks
23:57:47.530924  SEND TASK_DISPATCH task=2 worker=1 attempt=1
23:57:52.506141  WORKER_INACTIVE worker=1
23:57:52.510320  TASK_TIMEOUT task=2 worker=1
23:57:52.515730  TASK_REASSIGNED task=2 worker=2 attempt=2
23:57:52.619029  DECODE TASK_RESULT task=2 worker=2 attempt=2
23:57:52.624108  SEND ACK_RESULT task=2 worker=2 attempt=2
23:58:04.998755  All 1000 tasks completed in 17.48s
```

**Result retransmission under loss (`results/loss/run_01/packets.pcap`, 18 December 2026).**

```text
21:59:23.183887  10.77.1.1 > 10.77.1.2  TASK_DISPATCH task=4 worker=1 attempt=1 udp_bytes=21
21:59:23.194137  10.77.1.2 > 10.77.1.1  TASK_RESULT   task=4 worker=1 attempt=1 udp_bytes=20
21:59:23.797616  10.77.1.2 > 10.77.1.1  TASK_RESULT   task=4 worker=1 attempt=1 udp_bytes=20
21:59:24.408474  10.77.1.2 > 10.77.1.1  TASK_RESULT   task=4 worker=1 attempt=1 udp_bytes=20
21:59:25.013873  10.77.1.2 > 10.77.1.1  TASK_RESULT   task=4 worker=1 attempt=1 udp_bytes=20
21:59:25.040477  10.77.1.1 > 10.77.1.2  ACK_RESULT    task=4 worker=1 attempt=1 udp_bytes=14
```

The worker resends the same result about every 0.6 s until an `ACK_RESULT` arrives. The matching Task ID, Worker ID and Attempt Number let the server recognise repeats and count the task only once.

## 8. Limitations and Future Work

### 8.1 Limitations

- **No dispatch retransmission.** A lost `TASK_DISPATCH` is recovered only by the 5 s reassignment timeout, which dominates completion time under loss.
- **Static timers.** The 0.5 s retry and 5 s reassignment values are not derived from measured RTT.
- **One outstanding task per worker** (stop-and-wait), so throughput is bounded by the round-trip time.
- **Checksum scope.** CRC-32 covers the payload, including fragment metadata, but not the 14-byte header.
- **No authentication or encryption.** Any host that can reach the port may claim a free or inactive Worker ID.
- **Unreliable shutdown.** `STOP` is an unacknowledged 4-byte datagram sent three times; a worker that misses all copies keeps running.
- **No fragment-level recovery.** A missing fragment requires the whole message to be resent. The evaluated tasks fit in one fragment.
- **Single server.** State is held in memory and is lost if the server stops.

### 8.2 Future Work

- Retransmit unacknowledged dispatches using an adaptive timeout (RFC 6298).
- Allow several outstanding tasks per worker.
- Extend the checksum to the header and add message authentication (HMAC).
- Make `STOP` a versioned, acknowledged message type.

### 8.3 Relation to Existing Protocols

CoAP (RFC 7252) offers confirmable messages with exponential back-off and message-ID deduplication. TFTP (RFC 1350) uses lock-step block acknowledgments for file transfer. RJDAP is narrower: its identifiers are task-level, so duplicate suppression applies to the computational result, and recovery can move a task to a different worker.

## 9. References

1. RFC 768, User Datagram Protocol. https://www.rfc-editor.org/rfc/rfc768
2. RFC 8085, UDP Usage Guidelines. https://www.rfc-editor.org/rfc/rfc8085
3. RFC 6298, Computing TCP's Retransmission Timer. https://www.rfc-editor.org/rfc/rfc6298
4. RFC 7252, The Constrained Application Protocol (CoAP). https://www.rfc-editor.org/rfc/rfc7252
5. RFC 1350, The TFTP Protocol (Revision 2). https://www.rfc-editor.org/rfc/rfc1350
6. Python standard library: socket, struct, zlib. https://docs.python.org/3/library/
7. Linux tc-netem(8). https://man7.org/linux/man-pages/man8/tc-netem.8.html
