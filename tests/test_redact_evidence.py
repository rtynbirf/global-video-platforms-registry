import json
import tempfile
import unittest
from pathlib import Path

from scripts.redact_evidence import redact_value, sanitize_file, transform_text


class EvidenceRedactionTests(unittest.TestCase):
    def test_sensitive_json_keys_are_replaced(self):
        source = {
            "session": {
                "jwt": "synthetic-token",
                "client_ip": "203.0.113.10",
                "user_agent": "Mozilla/5.0 synthetic",
                "cookie": "session=synthetic",
            },
            "dns_answer": "203.0.113.53",
        }
        cleaned = redact_value(source)
        self.assertEqual(cleaned["session"]["jwt"], "[REDACTED:token]")
        self.assertEqual(cleaned["session"]["client_ip"], "[REDACTED:ip]")
        self.assertEqual(cleaned["session"]["user_agent"], "[REDACTED:user-agent]")
        self.assertEqual(cleaned["session"]["cookie"], "[REDACTED:cookie]")
        self.assertEqual(cleaned["dns_answer"], "203.0.113.53")

    def test_embedded_http_credentials_are_replaced(self):
        source = (
            "Authorization: Bearer synthetic-secret\n"
            "Cookie: session=synthetic\n"
            "User-Agent: Mozilla/5.0 synthetic\n"
            "client_ip=203.0.113.10\n"
        )
        cleaned = transform_text(source)
        self.assertNotIn("synthetic-secret", cleaned)
        self.assertNotIn("session=synthetic", cleaned)
        self.assertNotIn("Mozilla/5.0 synthetic", cleaned)
        self.assertNotIn("203.0.113.10", cleaned)
        self.assertIn("[REDACTED:token]", cleaned)
        self.assertIn("[REDACTED:cookie]", cleaned)
        self.assertIn("[REDACTED:user-agent]", cleaned)
        self.assertIn("[REDACTED:ip]", cleaned)

    def test_json_file_check_is_idempotent_after_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.json"
            path.write_text(json.dumps({"jwt": "synthetic-token"}), encoding="utf-8")
            changed, cleaned = sanitize_file(path)
            self.assertTrue(changed)
            path.write_text(cleaned, encoding="utf-8")
            changed_again, _ = sanitize_file(path)
            self.assertFalse(changed_again)


if __name__ == "__main__":
    unittest.main(verbosity=2)
