import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PYTHON_FILES = [
    "controller/controller.py",
    "mininet/topology.py",
    "application/udp_sender.py",
    "application/udp_receiver.py",
    "experiments/run_experiments.py",
    "analysis/compare_results.py",
]


class ProjectTests(unittest.TestCase):
    def test_required_source_files_exist(self):
        for relative_path in PYTHON_FILES:
            with self.subTest(path=relative_path):
                self.assertTrue((ROOT / relative_path).is_file())

    def test_python_files_compile(self):
        for relative_path in PYTHON_FILES:
            with self.subTest(path=relative_path):
                path = ROOT / relative_path
                compile(path.read_text(), str(path), "exec")

    def test_udp_headers_match(self):
        from application.udp_sender import HEADER as sender_header
        from application.udp_receiver import HEADER as receiver_header

        payload = sender_header.pack(37, 123456789012)
        self.assertEqual(
            receiver_header.unpack(payload),
            (37, 123456789012),
        )

    def test_controller_supports_flow_stats_and_recovery(self):
        source = (ROOT / "controller/controller.py").read_text()
        self.assertIn("CONGESTION_THRESHOLD", source)
        self.assertIn("EventOFPPortStatsReply", source)
        self.assertIn("OFPFlowStatsRequest", source)
        self.assertIn("EventOFPFlowStatsReply", source)
        self.assertIn("CONGESTION DETECTED", source)
        self.assertIn("BACKUP via s3", source)
        self.assertIn("RECOVERY_TIME_SECONDS", source)


if __name__ == "__main__":
    unittest.main()
