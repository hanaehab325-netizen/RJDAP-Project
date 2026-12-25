
import unittest
import struct
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from protocol import (
    MessageType, PROTOCOL_VERSION, HEADER_SIZE,
    MAX_PAYLOAD_SIZE, MAX_PACKET_SIZE, encode_message, decode_message,
    fragment_message, reassemble_fragments
)


class TestProtocol(unittest.TestCase):

    def test_encode_decode(self):
        packet = encode_message(
            MessageType.TASK_DISPATCH, 1, 2, 1, b"10:20"
        )
        self.assertEqual(
            decode_message(packet),
            (MessageType.TASK_DISPATCH, 1, 2, 1, b"10:20")
        )

    def test_header_size(self):
        self.assertEqual(HEADER_SIZE, 14)

    def test_protocol_version(self):
        packet = encode_message(
            MessageType.HEARTBEAT, 0, 1, 0, b""
        )
        self.assertEqual(packet[0], PROTOCOL_VERSION)

    def test_invalid_version(self):
        packet = bytearray(encode_message(
            MessageType.HEARTBEAT, 0, 1, 0, b""
        ))
        packet[0] = 99
        with self.assertRaises(ValueError):
            decode_message(packet)

    def test_max_payload(self):
        packet = encode_message(
            MessageType.TASK_RESULT, 1, 1, 1,
            b"A" * MAX_PAYLOAD_SIZE
        )
        self.assertEqual(
            len(decode_message(packet)[4]), MAX_PAYLOAD_SIZE
        )
        self.assertEqual(len(packet), MAX_PACKET_SIZE)

    def test_oversized_payload(self):
        with self.assertRaises(ValueError):
            encode_message(
                MessageType.TASK_RESULT, 1, 1, 1,
                b"A" * (MAX_PAYLOAD_SIZE + 1)
            )

    def test_checksum(self):
        packet = bytearray(encode_message(
            MessageType.TASK_RESULT, 1, 1, 1, b"100"
        ))
        packet[-1] ^= 1
        with self.assertRaises(ValueError):
            decode_message(packet)

    def test_short_packet(self):
        with self.assertRaises(ValueError):
            decode_message(b"short")

    def test_invalid_message_type(self):
        packet = bytearray(encode_message(
            MessageType.HEARTBEAT, 0, 1, 0, b""
        ))
        packet[1] = 99
        with self.assertRaises(ValueError):
            decode_message(packet)

    def test_packet_limit_including_header(self):
        self.assertEqual(MAX_PAYLOAD_SIZE, 512 - HEADER_SIZE)
        for packet in fragment_message(MessageType.TASK_DISPATCH, 42, 1, 1, b"X" * 1500):
            self.assertLessEqual(len(packet), 512)

    def test_fragmentation(self):
        data = b"A" * 1200
        packets = fragment_message(
            MessageType.TASK_DISPATCH, 1, 1, 1, data
        )
        self.assertEqual(len(packets), 3)
        self.assertTrue(
            all(len(p) <= MAX_PACKET_SIZE for p in packets)
        )
        self.assertEqual(reassemble_fragments(packets), data)

    def test_out_of_order(self):
        data = b"B" * 1200
        packets = fragment_message(
            MessageType.TASK_DISPATCH, 2, 1, 1, data
        )
        self.assertEqual(
            reassemble_fragments(packets[::-1]), data
        )

    def test_missing_fragment(self):
        packets = fragment_message(
            MessageType.TASK_DISPATCH, 3, 1, 1,
            b"C" * 1200
        )
        with self.assertRaises(ValueError):
            reassemble_fragments(packets[:-1])

    def test_duplicate_fragment(self):
        data = b"D" * 1200
        packets = fragment_message(
            MessageType.TASK_DISPATCH, 4, 1, 1, data
        )
        self.assertEqual(
            reassemble_fragments(packets + [packets[0]]),
            data
        )

    def test_mixed_fragments(self):
        a = fragment_message(
            MessageType.TASK_DISPATCH, 5, 1, 1,
            b"A" * 1000
        )
        b = fragment_message(
            MessageType.TASK_DISPATCH, 6, 1, 1,
            b"B" * 1000
        )
        with self.assertRaises(ValueError):
            reassemble_fragments([a[0], b[1]])

    def test_invalid_fragment_index(self):
        packets = fragment_message(
            MessageType.TASK_DISPATCH, 7, 1, 1,
            b"A" * 1000
        )
        packet = encode_message(
            MessageType.TASK_DISPATCH, 7, 1, 1,
            struct.pack("!HH", 5, 2) + b"data"
        )
        with self.assertRaises(ValueError):
            reassemble_fragments([packet, packets[1]])


if __name__ == "__main__":
    unittest.main()
