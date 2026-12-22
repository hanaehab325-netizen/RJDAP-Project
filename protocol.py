from enum import IntEnum
import struct
import zlib


class MessageType(IntEnum):
    WORKER_JOIN = 1
    HEARTBEAT = 2
    TASK_DISPATCH = 3
    TASK_RESULT = 4
    ACK_RESULT = 5


# Original Phase 1 header (14 bytes)
PROTOCOL_VERSION = 1
HEADER_FORMAT = "!BBIHHI"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAX_PACKET_SIZE = 512
MAX_PAYLOAD_SIZE = MAX_PACKET_SIZE - HEADER_SIZE

# Fragment metadata: index (2 bytes), total (2 bytes)
FRAGMENT_FORMAT = "!HH"
FRAGMENT_SIZE = struct.calcsize(FRAGMENT_FORMAT)
FRAGMENT_DATA_SIZE = MAX_PAYLOAD_SIZE - FRAGMENT_SIZE


def calculate_checksum(payload):
    return zlib.crc32(payload) & 0xFFFFFFFF


def encode_header(message_type, task_id, worker_id,
                  attempt_num, checksum):
    return struct.pack(
        HEADER_FORMAT,
        PROTOCOL_VERSION,
        int(message_type),
        task_id,
        worker_id,
        attempt_num,
        checksum
    )


def decode_header(data):
    if len(data) != HEADER_SIZE:
        raise ValueError("Invalid header size")

    version, msg_type, task_id, worker_id, attempt_num, checksum = (
        struct.unpack(HEADER_FORMAT, data)
    )

    if version != PROTOCOL_VERSION:
        raise ValueError(f"Unsupported protocol version: {version}")

    try:
        msg_type = MessageType(msg_type)
    except ValueError:
        raise ValueError("Invalid message type")

    return msg_type, task_id, worker_id, attempt_num, checksum


def encode_message(message_type, task_id, worker_id,
                   attempt_num, payload):
    if not isinstance(payload, bytes):
        raise TypeError("Payload must be bytes")

    if len(payload) > MAX_PAYLOAD_SIZE:
        raise ValueError("RJDAP datagram exceeds 512 bytes")

    checksum = calculate_checksum(payload)
    header = encode_header(
        message_type, task_id, worker_id, attempt_num, checksum
    )
    return header + payload


def decode_message(data):
    if len(data) < HEADER_SIZE:
        raise ValueError("Message is shorter than header")

    if len(data) - HEADER_SIZE > MAX_PAYLOAD_SIZE:
        raise ValueError("RJDAP datagram exceeds 512 bytes")

    header = data[:HEADER_SIZE]
    payload = data[HEADER_SIZE:]

    msg_type, task_id, worker_id, attempt_num, checksum = (
        decode_header(header)
    )

    if checksum != calculate_checksum(payload):
        raise ValueError("Payload checksum mismatch")

    return msg_type, task_id, worker_id, attempt_num, payload


# Phase 2: Fragmentation
def fragment_message(message_type, task_id, worker_id,
                     attempt_num, payload):
    if not isinstance(payload, bytes):
        raise TypeError("Payload must be bytes")

    chunks = [
        payload[i:i + FRAGMENT_DATA_SIZE]
        for i in range(0, len(payload), FRAGMENT_DATA_SIZE)
    ] or [b""]

    if len(chunks) > 65535:
        raise ValueError("Too many fragments")

    packets = []

    for index, chunk in enumerate(chunks):
        metadata = struct.pack(
            FRAGMENT_FORMAT, index, len(chunks)
        )
        packets.append(
            encode_message(
                message_type, task_id, worker_id,
                attempt_num, metadata + chunk
            )
        )

    return packets


# Phase 2: Reassembly (supports out-of-order fragments)
def reassemble_fragments(packets):
    if not packets:
        raise ValueError("No fragments received")

    fragments = {}
    expected = None
    identity = None

    for packet in packets:
        msg_type, task_id, worker_id, attempt_num, payload = (
            decode_message(packet)
        )

        if len(payload) < FRAGMENT_SIZE:
            raise ValueError("Missing fragment metadata")

        index, total = struct.unpack(
            FRAGMENT_FORMAT, payload[:FRAGMENT_SIZE]
        )

        if total == 0 or index >= total:
            raise ValueError("Invalid fragment index")

        current = (msg_type, task_id, worker_id, attempt_num)

        if identity is None:
            identity = current
            expected = total

        if current != identity or total != expected:
            raise ValueError("Fragments belong to different messages")

        chunk = payload[FRAGMENT_SIZE:]

        if index in fragments and fragments[index] != chunk:
            raise ValueError("Conflicting duplicate fragment")

        fragments[index] = chunk

    if len(fragments) != expected:
        raise ValueError("Missing fragments")

    return b"".join(fragments[i] for i in range(expected))
