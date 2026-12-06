from msbench_eval.chunking import (Chunk, ChunkParams, drop_short_silent_tail,
                                   plan_chunks, silence_gaps, union_intervals,
                                   verify_chunks)


def test_union_and_gaps():
    assert union_intervals([(0, 2), (1, 3), (5, 6)]) == [(0, 3), (5, 6)]
    assert silence_gaps([(0, 10), (20, 30)], 40) == [(10, 20), (30, 40)]


def test_cuts_stay_in_silence_and_cover_audio():
    intervals = [(0, 10), (20, 30)]
    params = ChunkParams(max_duration=25, min_silence=0.5, search_window=10,
                         boundary_margin=0.1, min_chunk_duration=1)
    chunks = plan_chunks(40.0, intervals, 16000, params)
    assert [(c.start, c.end) for c in chunks][0][0] == 0.0
    assert chunks[-1].end == 40.0
    assert verify_chunks(chunks, intervals, 40.0, 16000, params) == []
    for chunk in chunks[:-1]:
        assert not any(s < chunk.end < e for s, e in intervals)
        assert chunk.duration <= params.max_duration + 1e-6


def test_forced_cut_when_no_silence():
    intervals = [(0.0, 100.0)]
    params = ChunkParams(max_duration=10, min_silence=0.1, search_window=10,
                         boundary_margin=0.02, min_chunk_duration=1)
    chunks = plan_chunks(100.0, intervals, 16000, params)
    assert all(c.forced for c in chunks[:-1])
    assert chunks[0].crossed
    assert verify_chunks(chunks, intervals, 100.0, 16000, params) == []


def test_one_sample_tail_is_absorbed():
    # D = 2 * M + 1 sample at 16 kHz: the second target is one sample before
    # the end and must become the final chunk, not a 1-sample tail chunk.
    sr = 16000
    duration = 160001 / sr  # 10.0000625 s
    params = ChunkParams(max_duration=5.0, min_silence=0.1,
                         search_window=120, boundary_margin=0.02,
                         min_chunk_duration=0.1)
    chunks = plan_chunks(duration, [(0.0, 1.0)], sr, params)
    assert len(chunks) == 2
    assert chunks[-1].end == duration


def test_short_silent_tail_is_dropped():
    chunks = [
        Chunk(0, 0, 160000, 0.0, 10.0, "silence"),
        Chunk(1, 160000, 160160, 10.0, 10.01, "end"),
    ]
    kept, dropped = drop_short_silent_tail(chunks, [(0.0, 5.0)], 10.0)
    assert dropped is not None and len(kept) == 1
    kept, dropped = drop_short_silent_tail(chunks, [(10.005, 10.008)], 10.0)
    assert dropped is None and len(kept) == 2
