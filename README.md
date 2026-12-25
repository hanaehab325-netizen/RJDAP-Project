# RJDAP — Reliable Job Dispatch & Aggregation Protocol

Computer Networks Project – Phase 1 and Phase 2

The sections below retain the Phase 1 prototype documentation and add the Phase 2 reliability implementation and final experimental results. Phase 1 baseline measurements are historical Phase 1 results; Phase 2 measurements are reported separately.

## Project Overview

RJDAP is a custom application-layer protocol designed to distribute computational tasks from a central server to multiple workers using UDP communication.

In Phase 1, the server registers four workers, distributes 1,000 addition tasks, collects results, and sends acknowledgments.

Advanced reliability features, including worker crash recovery and timeout-based task reassignment, will be implemented in Phase 2.

## Project Structure

```text
RJDAP-Project/
├── server.py
├── worker.py
├── protocol.py
├── run_baseline.py
├── tests/
│   └── test_protocol.py
├── docs/
│   └── mini_rfc.md
├── logs/
├── README.md
├── server.log
└──.gitignore
```

## Protocol Implementation

The `protocol.py` module defines the message types and provides functions for encoding and decoding RJDAP messages.

### Supported Message Types

| Message Type | Value | Description |
|---|---|---|
| `WORKER_JOIN`   | 1 | Registers a worker with the server |
| `HEARTBEAT`     | 2 | Introduced for worker liveness monitoring in Phase 2 |
| `TASK_DISPATCH` | 3 | Sends a task to a worker |
| `TASK_RESULT`   | 4 | Sends the computed result to the server |
| `ACK_RESULT`    | 5 | Acknowledges receipt of a result |

### Binary Message Header

The protocol uses the header format `!BBIHHI`, with a total size of 14 bytes.

| Field            | Size |
|---|---|
| Version          | 1 byte |
| Message Type     | 1 byte |
| Task ID          | 4 bytes |
| Worker ID        | 2 bytes |
| Attempt Number   | 2 bytes |
| Payload Checksum | 4 bytes |
| **Total**        | **14 bytes** |

The `!` prefix specifies network byte order (big-endian). The current protocol version is 1.

### Payload and Checksum

- The maximum application payload size is 512 bytes.
- A CRC-32 checksum is calculated over the payload.
- The receiver verifies the checksum when decoding messages.
- Invalid message types, unsupported versions, oversized payloads, and checksum mismatches are rejected.

### Main Functions

- `encode_message(message_type, task_id, worker_id, attempt_num, payload)` — Creates a binary message.
- `decode_message(data)` — Validates and decodes a received message.

## Server and Worker Implementation

### Server (`server.py`)

The server uses UDP socket `127.0.0.1:5000`.

It registers four workers, distributes 1,000 tasks, receives results, sends acknowledgments, and records communication logs with timestamps.

### Worker (`worker.py`)

Each worker registers with the server using a unique Worker ID from 1 to 4.

The worker receives two numbers, calculates their sum, and returns the result.

For example:

- Task ID: `1`
- Payload: `"1:2"`
- Result: `3`

## How to Run the Project

### Requirements

- Python language installed.
- VS Code or another code editor.
- All project files in the correct folders.

No external Python packages are required for the Phase 1 prototype.

### Manual Execution

Open five terminals in the project folder.

Start the server in the first terminal:

```bash
python server.py
```

Start the four workers in separate terminals:

```bash
python worker.py 1
```

```bash
python worker.py 2
```

```bash
python worker.py 3
```

```bash
python worker.py 4
```

The server starts dispatching tasks after all four workers have registered.

## Testing

### Protocol Unit Tests

The protocol module is tested using Python's built-in `unittest` framework.

Run:

```bash
python -m unittest discover -s tests -v
```

The test suite contains nine tests covering:

- Message encoding and decoding.
- Header size.
- Protocol version.
- Unsupported protocol version rejection.
- Maximum payload size.
- Oversized payload rejection.
- Corrupted payload detection.
- Short message rejection.
- Invalid message type rejection.

### Protocol Unit Test Results

The protocol unit tests were executed to verify message encoding, decoding, and validation.

| Test | Status |
|---|---|
| `test_corrupted_payload` | PASS |
| `test_header_size` | PASS |
| `test_invalid_message_type` | PASS |
| `test_maximum_payload_allowed` | PASS |
| `test_message_round_trip` | PASS |
| `test_message_shorter_than_header` | PASS |
| `test_payload_too_large` | PASS |
| `test_protocol_version` | PASS |
| `test_unsupported_protocol_version` | PASS |

All nine protocol unit tests passed successfully.

### Automated Baseline Test

The `run_baseline.py` script automatically starts the server and four workers.

To run the test:

```bash
python run_baseline.py
```

The script performs five baseline runs and checks:

- Registration of four workers.
- Completion of all 1,000 tasks.
- Correct calculation results.
- Task IDs and duplicate task detection.
- Result acknowledgments.

The script saves server and worker logs for each run in the `logs/` folder.

It also creates `logs/baseline_results.csv` containing the status and completion time of each run.

### Baseline Test Results

The automated baseline test was executed five times on localhost.

| Run | Completed Tasks | Status |
|---|---|---|
| 1 | 1,000/1,000 | PASS |
| 2 | 1,000/1,000 | PASS |
| 3 | 1,000/1,000 | PASS |
| 4 | 1,000/1,000 | PASS |
| 5 | 1,000/1,000 | PASS |

All five runs passed the baseline validation checks.

The individual completion times are recorded in `logs/baseline_results.csv`.

## Logging

The server and workers log communication events with timestamps.

The automated baseline script stores separate log files for each run, including:

- `server_1.log` through `server_5.log`
- `w1_1.log` through `w4_5.log`

The `server.log` file is also generated by the server during execution.

## Documentation

The Mini-RFC is available at:

`docs/mini_rfc.md`
Just right click the file and click "Open Preview"to view it.

It describes the protocol introduction, architecture, communication flow, finite-state machines, and message formats.

## Phase 1 Demo Video

Demo video link: https://drive.google.com/file/d/14J9RViATG0GhCXynDOJqFwaoR5SqT8R7/view?usp=sharing


---

# Phase 2 — Reliability and Experimental Evaluation

## Additional Project Files

- `run_experiments.py` — Linux namespace experiment runner.
- `plot_results.py` — creates performance graphs.
- `scripts/network.sh` — configures and cleans network namespaces.
- `scripts/decode_pcap.py` — interprets captured RJDAP datagrams.
- `tests/test_udp_fragments.py`, `tests/test_crash.py` — additional Phase 2 tests.

## Phase 2 Features

Workers send periodic HEARTBEAT packets and retransmit results when ACK_RESULT is missing. The server detects timeouts, reassigns unfinished tasks, and counts each completed Task ID once even if TASK_RESULT is retransmitted. The application supports fragmentation with a four-byte `!HH` metadata prefix; encoded acknowledgments use no fragment prefix. The current packet-size guard limits the RJDAP datagram to 512 bytes.

## Linux and WSL Requirements

Python 3, `iproute2`, `tcpdump` and (for graph generation) `matplotlib`. Execute network experiments in Ubuntu/WSL with sufficient privileges. Do not run multiple experiment runners concurrently.

### Running Experiments on WSL (Ubuntu)

For reliable experiment execution, run the project from the
Ubuntu filesystem rather than a Windows-mounted directory.

Open the project and type in the ubuntu terminal:

```bash
cd ~/RJDAP-Project
sudo bash scripts/network.sh setup
sudo python3 run_experiments.py --scenario all --runs 5 --capture-runs 2
python3 plot_results.py
```

Network impairment scenarios: baseline (none), crash (kill Worker 1 during a task), loss (`tc netem loss 10%`) and delayed acknowledgments (`tc netem delay 150ms` on server outbound links; this also delays other outbound packets). The run configuration is five repetitions for each scenario and two PCAPs for each scenario.

## Outputs

- `results/raw_measurements.csv` — per-run measurements.
- `results/summary.csv` — min/median/max measurements.
- `results/<scenario>/run_XX/` — server/worker logs and PCAPs for captured runs.
- `results/seconds.png`, `reassigned.png`, `duplicates.png`, `idle_ms.png` — graphs.

**Phase 2 experimental results (runs of 18–19 December 2026):** All 20/20 experiments passed, with 1,000/1,000 tasks completed in every run. The following values are taken from the submitted `results/summary.csv` and are reported as min / median / max across five runs:

| Scenario | Completion time (s): min / median / max | Reassigned: min / median / max | Duplicates dropped: min / median / max |
|---|---|---|---|
| Baseline | 15.71 / 17.81 / 21.76 | 0 / 0 / 0 | 0 / 0 / 0 |
| Worker crash | 16.98 / 17.48 / 18.85 | 1 / 1 / 1 | 0 / 0 / 0 |
| 10% packet loss | 152.04 / 166.12 / 176.87 | 98 / 111 / 116 | 109 / 119 / 139 |
| Delayed ACK | 46.10 / 47.60 / 49.98 | 0 / 0 / 0 | 0 / 0 / 10 |

**Total worker idle time (ms), min / median / max:** baseline 58,776.56 / 66,727.19 / 81,655.37; 10% packet loss 580,252.75 / 649,092.71 / 685,021.64; delayed ACK 179,391.59 / 184,420.65 / 193,953.33. The summary CSV leaves crash idle time unavailable because the intentionally terminated worker does not write a final idle-time record. This is missing measurement data, not zero idle time, and it does not affect task-completion validation.

The `idle_ms.png` graph is calculated separately from the worker logs: it takes the average idle time of the workers that reported a value in each run, then the median across the five runs. Therefore, its crash bar represents the three surviving workers, while the crash `idle_ms` entry in `summary.csv` remains blank because that CSV metric requires all four worker reports.
## GitHub Link:

https://github.com/hanaehab325-netizen/RJDAP-Project
