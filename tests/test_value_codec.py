from __future__ import annotations

import unittest

import haoyue_optimizer.core.registry as registry_module
from haoyue_optimizer.core import value_codec
from haoyue_optimizer.core.backup import _json_default


class ValueCodecTests(unittest.TestCase):
    def test_binary_roundtrip(self):
        raw = b"\x01\x02\xff"
        encoded = value_codec.encode(raw, "binary")
        self.assertEqual(encoded, "0102ff")
        self.assertEqual(value_codec.decode(encoded, "binary"), raw)

    def test_non_binary_values_pass_through(self):
        self.assertEqual(value_codec.encode(10, "dword"), 10)
        self.assertEqual(value_codec.decode(10, "dword"), 10)

    def test_backup_json_default_uses_shared_encoder(self):
        self.assertEqual(_json_default(b"\x01\x02"), value_codec.encode_bytes(b"\x01\x02"))

    def test_registry_binary_decode_uses_shared_codec(self):
        kind = registry_module._VALUE_TYPES["binary"]
        self.assertEqual(
            registry_module._decode_value(b"\x01\xff", kind),
            value_codec.encode(b"\x01\xff", "binary"),
        )


if __name__ == "__main__":
    unittest.main()
