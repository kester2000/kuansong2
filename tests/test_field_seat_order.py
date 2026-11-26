import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == "posix", "the field referee uses POSIX process locks")
class FieldSeatOrderTests(unittest.TestCase):
    def test_equal_policies_cancel_after_their_roles_are_exchanged(self):
        from bench.adaptive_round import read, write
        from bench.field_challenge import challenge
        from bench.field_release import audit
        from bench.field_seat_order import extend
        from bench.selection import binary_hash

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            files = ["referee", "libbot_core.so", "match_game_runner", "plugins/long_night/libgame.so",
                     "new", "live", "weak", "other"]
            for name in files:
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            referee = root/"referee"
            players = [root/name for name in ("new", "live", "weak", "other")]
            environment = dict(referee_sha256=binary_hash(referee),
                               plugin_sha256=binary_hash(root/"plugins/long_night/libgame.so"),
                               core_sha256=binary_hash(root/"libbot_core.so"),
                               game_runner_sha256=binary_hash(root/"match_game_runner"),
                               public_sheet_renderer_sha256=binary_hash(Path("bench/public_sheet_renderer.py")))

            def role_scores(binary, order, seed, folder, timeout, renderer, record_trace):
                # New and live behave identically. Being immediately behind a
                # weak opponent always pays, independently of the natural seat.
                raw = {str(i+1): 30 if order[(i+1) % 3].name == "weak" else 2 for i in range(3)}
                return dict(status="settled", faults={}, scores=raw, **environment,
                            strategies={str(i+1): {"sha256": binary_hash(p)} for i,p in enumerate(order)})

            def play(folder):
                challenge(players[0], players[1], players[2:], 3, 42, 2, 1, folder, referee)

            with patch("bench.field_challenge.run", side_effect=role_scores) as simulated:
                fresh = root/"fresh"
                play(fresh)
                self.assertEqual(audit(fresh)["mean_gain"], 0)
                self.assertEqual(simulated.call_count, 12)
                original = root/"original"
                manifest = read(fresh/"manifest.json")
                del manifest["seat_order"]
                write(original/"manifest.json", manifest)
                play(original)
                self.assertNotEqual(audit(original)["by_matchup"]["head_to_head"], 0)
                before = simulated.call_count
                extend(original, referee, 1)
                # Only the three exchanged seats on the direct map are missing.
                self.assertEqual(simulated.call_count - before, 3)
                balanced = original/"paired-order"
                self.assertEqual(audit(balanced), audit(fresh))
                row = read(balanced/"42.json")
                row["games"][1]["order"] = row["games"][0]["order"]
                write(balanced/"42.json", row)
                with self.assertRaisesRegex(ValueError, "unexpected seat"):
                    audit(balanced)
