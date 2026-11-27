"""The routing eval data stays honest: held-out utterances are not agent EXAMPLES, every agent type is covered."""
from src.agents import all_agent_types
from tests.routing_eval.data import FRESH, FRESH_NEGATIVES, HELD_OUT, NEAR_MISS, NEGATIVES


def test_held_out_is_disjoint_from_examples_and_covers_every_type():
    types = {m.NAME: m for m in all_agent_types()}
    assert set(HELD_OUT) == set(types)
    for name, utterances in [*HELD_OUT.items(), *FRESH.items()]:
        assert not {u.lower() for u in utterances} & {e.lower() for e in types[name].EXAMPLES}
        assert 5 <= len(types[name].EXAMPLES) <= 8
    every = [u for us in HELD_OUT.values() for u in us] + [u for us in FRESH.values() for u in us] + NEGATIVES + list(NEAR_MISS) + FRESH_NEGATIVES
    assert len(every) == len({u.lower() for u in every})


def test_near_miss_labels_name_real_agent_types():
    types = {m.NAME for m in all_agent_types()}
    for text, accept in NEAR_MISS.items():
        assert accept and accept <= types | {None}, text
