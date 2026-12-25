"""Read standard pcap and show verified RJDAP UDP messages (Python stdlib only).

Supports tcpdump -i any Linux SLL2 captures, Ethernet and raw IPv4.
"""
import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import socket
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from protocol import decode_message

TYPES = {1: 'WORKER_JOIN', 2: 'HEARTBEAT', 3: 'TASK_DISPATCH',
         4: 'TASK_RESULT', 5: 'ACK_RESULT'}


def packets(path):
    with open(path, 'rb') as file:
        header = file.read(24)
        if len(header) != 24:
            raise ValueError('Invalid pcap header')
        magic = header[:4]
        if magic == b'\xd4\xc3\xb2\xa1':
            endian, unit = '<', 1000000
        elif magic == b'\xa1\xb2\xc3\xd4':
            endian, unit = '>', 1000000
        elif magic == b'\x4d\x3c\xb2\xa1':
            endian, unit = '<', 1000000000
        elif magic == b'\xa1\xb2\x3c\x4d':
            endian, unit = '>', 1000000000
        else:
            raise ValueError('Unsupported pcap magic')
        link = struct.unpack(endian + 'I', header[20:24])[0]
        while True:
            rec = file.read(16)
            if not rec:
                return
            if len(rec) != 16:
                raise ValueError('Truncated record')
            sec, frac, caplen, _ = struct.unpack(endian + 'IIII', rec)
            frame = file.read(caplen)
            if len(frame) != caplen:
                raise ValueError('Truncated frame')
            if link == 276:  # Linux cooked v2, tcpdump -i any
                if len(frame) < 20 or frame[:2] != b'\x08\x00':
                    continue
                ip = frame[20:]
            elif link == 1:  # Ethernet
                if len(frame) < 14 or frame[12:14] != b'\x08\x00':
                    continue
                ip = frame[14:]
            elif link == 101:  # Raw IPv4
                ip = frame
            else:
                raise ValueError(f'Unsupported link type: {link}')
            if len(ip) < 28 or ip[0] >> 4 != 4 or ip[9] != 17:
                continue
            ihl = (ip[0] & 15) * 4
            if len(ip) < ihl + 8:
                continue
            source = socket.inet_ntoa(ip[12:16])
            target = socket.inet_ntoa(ip[16:20])
            srcport, destport, length, _ = struct.unpack('!HHHH', ip[ihl:ihl + 8])
            if srcport != 5000 and destport != 5000:
                continue
            udp = ip[ihl + 8:ihl + length]
            try:
                kind, task, worker, attempt, payload = decode_message(udp)
            except ValueError:
                continue
            when = datetime.fromtimestamp(sec + frac / unit).isoformat(sep=' ', timespec='microseconds')
            yield when, source, srcport, target, destport, TYPES[int(kind)], task, worker, attempt, len(udp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--limit', type=int, default=20)
    parser.add_argument('--type', choices=list(TYPES.values()))
    args = parser.parse_args()
    counts = Counter()
    shown = 0
    for t, src, sport, dst, dport, kind, task, wid, attempt, size in packets(args.file):
        counts[kind] += 1
        if args.type and args.type != kind:
            continue
        if shown < args.limit:
            print(f'{t} {src}:{sport} > {dst}:{dport} {kind} task={task} worker={wid} attempt={attempt} udp_bytes={size}')
            shown += 1
    print('Decoded packet counts:', dict(counts))


if __name__ == '__main__':
    main()
