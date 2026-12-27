"""A forged or replayed message through the relay must be ignored. Run: python phone/tests/test_relay_security.py"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "app"))
from core import mqtt, phone_link

sent = []


class Fake:
    def publish(self, topic, data):
        sent.append(data)


c, key = b"c" * 16, b"k" * 32
a = phone_link.RelayChannel(Fake(), "t", c, key, b"j" * 32)
b = phone_link.RelayChannel(Fake(), "t", c, b"j" * 32, key)
a.send({"type": "ping"})
a.send({"type": "req", "id": 1})
first, second = sent[0][17:], sent[1][17:]
assert b.open(first) == {"type": "ping"}
assert b.open(first) is None, "replayed message accepted"
assert b.open(second[:-1] + bytes([second[-1] ^ 1])) is None, "altered message accepted"
assert b.open(second) == {"type": "req", "id": 1}
assert b.open(first) is None, "old message accepted"
assert phone_link.relay_topic(phone_link.master_key("AAAA-AAAA-AAAA")) != \
       phone_link.relay_topic(phone_link.master_key("AAAA-AAAA-AAAB"))
assert mqtt.packet(0x30, b"x" * 200)[:3] == bytes([0x30, 0xC8, 0x01])
print("RELAY SECURITY TEST PASSED")
