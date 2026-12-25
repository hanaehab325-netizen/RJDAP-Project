
import unittest
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from protocol import (
    MessageType,
    fragment_message,
    reassemble_fragments
)


class TestUDPFragments(unittest.TestCase):

    def test_udp_fragmentation(self):
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        try:
            receiver.bind(("127.0.0.1", 0))
            receiver.settimeout(3)

            data = b"RJDAP" * 300
            packets = fragment_message(
                MessageType.TASK_DISPATCH, 1, 1, 1, data
            )

            for packet in reversed(packets):
                sender.sendto(packet, receiver.getsockname())

            received = [
                receiver.recvfrom(2048)[0]
                for _ in packets
            ]

            self.assertEqual(
                reassemble_fragments(received), data
            )

        finally:
            sender.close()
            receiver.close()


if __name__ == "__main__":
    unittest.main()
