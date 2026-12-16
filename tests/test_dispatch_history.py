"""Replay a synthetic dispatch trace against an in-memory reference model."""
import random
import tempfile
import unittest
from pathlib import Path

from storage import Store


def replay(path, seed, clock):
    rng = random.Random(seed)
    store = Store(path)
    latest = {}
    timestamp = 10000
    requested = blocked = missed = repeated = 0
    try:
        for _ in range(500):
            target = (rng.choice("ABC"), "Player")
            if clock == "normal":
                timestamp += 1
            elif clock == "unstable":
                timestamp += rng.choice([1, 1, 1, 0, -1])
            previous = latest.get(target)
            track = (previous if rng.random() < .3 else None) or rng.choice("ABCDE") * 22
            confirmed = rng.random() < .8
            accepted = store.record_handled(track, target, "V" * 11, when=timestamp)
            if previous == track:
                blocked += 1
                repeated += int(accepted)
            else:
                requested += 1
                missed += int(not accepted)
            latest[target] = track
            if accepted and confirmed:
                store.confirm_handled(track, target)
                store.set_state("last_done", dict(outcome="sent", destination=target,
                                track_id=track, video_id="V" * 11, time=timestamp))
            if rng.random() < .05:
                store.close()
                store = Store(path)
        return requested, blocked, missed, repeated
    finally:
        store.close()


class DispatchHistoryTests(unittest.TestCase):
    def test_only_consecutive_repeats_are_suppressed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for clock in ("normal", "unstable", "tied"):
                with self.subTest(clock=clock):
                    runs = [replay(Path(tmp) / f"{clock}-{seed}.db", seed, clock)
                            for seed in range(10)]
                    counts = tuple(map(sum, zip(*runs)))
                    self.assertEqual(counts[2:], (0, 0), counts)
