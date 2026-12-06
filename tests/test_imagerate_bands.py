"""Score bands for roadmap 6.2: measured chance of vivid colour by the sky formula's score."""
from pipeline.imagerate import score_bands, READY_N


def test_bands_split_count_and_flag_ready():
    q = [5] * READY_N + [45, 45, 95, None]
    v = [0.6] * 10 + [0.1] * (READY_N - 10) + [0.9, 0.2, 0.7, 0.9]
    b = score_bands(q, v)
    assert set(b) == {"0-19", "40-59", "80-99"}          # the None score is skipped; 95 falls in the top band
    assert b["0-19"]["n"] == READY_N and b["0-19"]["ready"] is True
    assert b["0-19"]["p_vivid"] == 0.1                  # 10 of 100 frames at least half vivid
    assert b["40-59"] == {"n": 2, "vivid": 0.55, "p_vivid": 0.5, "ready": False}


def test_score_100_goes_in_top_band():
    assert list(score_bands([100], [0.5])) == ["80-99"]
