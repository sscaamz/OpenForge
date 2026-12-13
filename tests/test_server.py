from __future__ import annotations

import unittest

from forgeroute.server import _json_bytes


class ServerHelperTests(unittest.TestCase):
    def test_json_encoding_is_compact_and_utf8(self):
        encoded = _json_bytes({"message": "café", "count": 2})
        self.assertIn("café".encode(), encoded)
        self.assertNotIn(b" ", encoded)


if __name__ == "__main__":
    unittest.main()
