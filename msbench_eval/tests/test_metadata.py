"""Official HF measurements override context without inventing missing fields."""
import copy
import unittest

from msbench_eval.data import merge_hf_metadata


class OfficialMetadataTest(unittest.TestCase):
    def setUp(self):
        self.metadata = [{
            "key": "English__sample", "num_speakers": 3,
            "overlap": {"ratio": 0.12},
            "speaker_similarity": {"max": 0.6},
            "speaker_switch_time": {"q25": 0.15},
            "speaker number": "P1", "overlap ratio": "O2",
            "speaker similarity": "S2", "speaker turn interval": "T1",
            "acoustic quality": "N3",
        }]
        self.context = [{
            "key": "English__sample", "recording_id": "source::sample",
            "language": "English", "duration_seconds": 123.4,
            "noise_difficulty": 0.82, "num_speakers": 2,
            "speaker_switch_q25": 0.05,
            "conditions": {"T": "T3"},
        }]

    def test_official_values_replace_stale_context(self):
        original = copy.deepcopy(self.context)
        row, = merge_hf_metadata(self.metadata, self.context)
        self.assertEqual(row["num_speakers"], 3)
        self.assertEqual(row["overlap_ratio"], 0.12)
        self.assertEqual(row["speaker_similarity_max"], 0.6)
        self.assertEqual(row["speaker_switch_q25"], 0.15)
        self.assertEqual(row["conditions"],
                         {"P": "P1", "O": "O2", "S": "S2", "T": "T1", "N": "N3"})
        for field in ("recording_id", "language", "duration_seconds", "noise_difficulty"):
            self.assertEqual(row[field], original[0][field])
        self.assertEqual(self.context, original)

    def test_unknown_key_is_not_silently_dropped(self):
        self.metadata[0]["key"] = "another-recording"
        with self.assertRaisesRegex(ValueError, "same keys"):
            merge_hf_metadata(self.metadata, self.context)

    def test_duplicate_keys_are_rejected(self):
        for metadata, context in [(self.metadata * 2, self.context),
                                  (self.metadata, self.context * 2)]:
            with self.subTest(metadata=len(metadata), context=len(context)):
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    merge_hf_metadata(metadata, context)


if __name__ == "__main__":
    unittest.main()
