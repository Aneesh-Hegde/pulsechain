import numpy as np
import pytest

from esim.config import Config, load


def test_defaults_match_report_table():
    c = Config()
    assert c.rei_standard == (0.4, 0.4, 0.2)
    assert c.rei_emergency == (0.1, 0.8, 0.1)
    assert 0.4 <= c.theta <= 0.8
    assert c.deadline_ms == 150.0
    assert c.block_size_emergency == 5 and c.block_size_standard == 50


def test_same_seed_same_stream():
    a, b = Config(seed=7).rng(3).random(5), Config(seed=7).rng(3).random(5)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, Config(seed=8).rng(3).random(5))


def test_bad_scenario_rejected():
    with pytest.raises(ValueError):
        Config(scenario="X")


def test_load_json(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"scenario": "B0", "link_latency_ms": [5, 50]}')
    c = load(p, seed=3)
    assert c.scenario == "B0" and c.seed == 3 and c.link_latency_ms == (5, 50)
