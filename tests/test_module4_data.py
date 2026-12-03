"""Unit and integration tests for DriveAlert Module 4 (data indexing, sync, splits, extraction)."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.data.drozy_index import discover_drozy_trials, parse_kss_table
from src.data.feature_extractor import extract_trial_features, load_data_config
from src.data.splits import (
    SubjectSplit,
    generate_grouped_kfold_splits,
    generate_loso_splits,
    verify_split_integrity,
)
from src.data.sync import (
    parse_pvt_events,
    parse_video_timestamps,
    validate_all_trials_sync,
)


class TestSyntheticDataParsingAndSplits(unittest.TestCase):
    """Unit tests using synthetic metadata and DataFrames (no DROZY dataset required)."""

    def test_parse_kss_table_valid_and_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir) / "KSS.txt"
            p.write_text("3 6 7\n0 4 9\n", encoding="utf-8")
            scores = parse_kss_table(p)
            self.assertEqual(scores[(1, 1)], 3)
            self.assertEqual(scores[(2, 1)], 0)
            self.assertEqual(scores[(2, 3)], 9)

            bad = Path(tmpdir) / "bad_KSS.txt"
            bad.write_text("3 10 7\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_kss_table(bad)

    def test_parse_video_timestamps_and_non_monotonic_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ts = Path(tmpdir) / "ts.txt"
            ts.write_text(
                "2014 11 26 10 08 39 297 23\n"
                "2014 11 26 10 08 39 331 57\n"
                "2014 11 26 10 08 39 397 123\n",
                encoding="utf-8",
            )
            dt0, times_sec = parse_video_timestamps(ts)
            self.assertEqual(dt0.hour, 10)
            self.assertAlmostEqual(times_sec[0], 0.023, places=6)
            self.assertAlmostEqual(times_sec[-1], 0.123, places=6)

            bad_ts = Path(tmpdir) / "bad_ts.txt"
            bad_ts.write_text(
                "2014 11 26 10 08 39 297 100\n"
                "2014 11 26 10 08 39 250 50\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                parse_video_timestamps(bad_ts)

    def test_parse_pvt_events_false_start_and_lapse(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pvt = Path(tmpdir) / "pvt.csv"
            pvt.write_text(
                "2014-11-26_10.08.39.000\n"
                "2014-11-26_10.08.40.000;2014-11-26_10.08.40.050\n"
                "2014-11-26_10.08.45.000;2014-11-26_10.08.45.320\n"
                "2014-11-26_10.08.50.000;2014-11-26_10.08.50.650\n",
                encoding="utf-8",
            )
            t0, events = parse_pvt_events(pvt)
            self.assertEqual(t0.second, 39)
            self.assertEqual(len(events), 3)
            self.assertTrue(events[0].is_false_start)
            self.assertFalse(events[1].is_lapse)
            self.assertAlmostEqual(events[1].rt_ms, 320.0, places=3)
            self.assertTrue(events[2].is_lapse)
            self.assertAlmostEqual(events[2].rt_ms, 650.0, places=3)

    def test_subject_wise_loso_and_grouped_kfold_prevent_leakage(self) -> None:
        rows = []
        for subj in range(1, 7):
            for tnum in (1, 2):
                kss_bin = 0 if tnum == 1 else 1
                for win in range(5):
                    rows.append(
                        {
                            "subject_id": subj,
                            "trial_id": f"{subj}-{tnum}",
                            "window_idx": win,
                            "kss_binary": kss_bin,
                        }
                    )
        df = pd.DataFrame(rows)

        loso = generate_loso_splits(df)
        self.assertEqual(len(loso), 6)
        verify_split_integrity(df, loso)

        gkf = generate_grouped_kfold_splits(df, n_splits=3, stratify_col="kss_binary")
        self.assertEqual(len(gkf), 3)
        verify_split_integrity(df, gkf)

        # Verify integrity checker catches intentional leakage
        leaky = [
            SubjectSplit(
                fold=0,
                train_subjects=[1, 2],
                test_subjects=[3],
                train_indices=np.array([0, 1, 20]),  # index 20 belongs to subject 3
                test_indices=np.array([21, 22]),
            )
        ]
        with self.assertRaises(AssertionError):
            verify_split_integrity(df, leaky)

    def test_load_default_data_config(self) -> None:
        cfg = load_data_config("configs/data.yaml")
        self.assertEqual(cfg.window_sec, 60.0)
        self.assertEqual(cfg.step_sec, 10.0)
        self.assertEqual(cfg.min_face_present_pct, 70.0)


class TestDROZYIntegration(unittest.TestCase):
    """Integration tests executed against the local extracted DROZY dataset."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.drozy_root = Path("data/external/drozy/raw")
        if not cls.drozy_root.exists():
            raise unittest.SkipTest("Local DROZY dataset not present.")

    def test_index_and_sync_all_36_trials(self) -> None:
        inv = discover_drozy_trials(self.drozy_root)
        self.assertEqual(len(inv.trials), 36)
        self.assertEqual(inv.missing_trial_ids, ["7-1", "9-1", "10-2", "12-2", "12-3", "13-3"])

        syncs = validate_all_trials_sync(inv.trials)
        self.assertEqual(len(syncs), 36)
        self.assertTrue(all(s.sync_ok for s in syncs))
        fps_values = {s.nominal_video_fps for s in syncs}
        self.assertEqual(fps_values, {15.0, 30.0})

    def test_extract_single_15fps_trial_end_to_end(self) -> None:
        cfg = load_data_config("configs/data.yaml")
        inv = discover_drozy_trials(self.drozy_root)
        trial_1_2 = next(t for t in inv.trials if t.trial_id == "1-2")
        rows, log = extract_trial_features(trial_1_2, cfg)

        self.assertEqual(log.nominal_video_fps, 15.0)
        self.assertTrue(log.sync_ok)
        self.assertEqual(len(rows), 55)
        self.assertGreater(log.windows_quality_ok, 45)
        sample = rows[0]
        self.assertEqual(sample["kss_target_scope"], "trial_level_pre_test")
        self.assertEqual(sample["trial_kss_raw"], 6)
        self.assertTrue(np.isnan(sample["trial_kss_binary"]))  # KSS=6 excluded from binary extremes
        self.assertIn("perclos_pct", sample)
        self.assertIn("rmssd_ms", sample)
        self.assertIn("pvt_mean_rt_ms", sample)


if __name__ == "__main__":
    unittest.main()
