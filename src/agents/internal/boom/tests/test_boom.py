"""boom: fails on purpose. Unit tests for each failure mode, then the A2A contract (failed + retry extension)."""
import pytest
from src.agents import AgentError
from src.agents.internal.boom import agent as boom  # the module, to reach its tables and helpers
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task


def test_retry_word_is_a_retryable_failure():
    with pytest.raises(AgentError) as e:
        run(boom, "boom retry please")
    assert e.value.retryable is True


@pytest.mark.parametrize("text", ["explode", "boom", ""])
def test_anything_else_is_fatal(text):
    with pytest.raises(AgentError) as e:
        run(boom, text)
    assert e.value.retryable is False


def test_flaky_fails_n_times_then_succeeds_and_resets():
    for _ in range(2):
        for i in range(boom.FLAKY_FAILURES):
            with pytest.raises(AgentError, match=f"flaky failure {i + 1}") as e:
                run(boom, "flaky job")
            assert e.value.retryable is True
        assert run(boom, "flaky job") == "flaky succeeded after retries"  # the counter resets after a success


def test_flaky_counters_are_per_request_text():
    with pytest.raises(AgentError):
        run(boom, "flaky a")
    for _ in range(boom.FLAKY_FAILURES):
        with pytest.raises(AgentError):
            run(boom, "flaky b")
    assert "succeeded" in run(boom, "flaky b")
    boom._flaky_seen.clear()


async def test_a2a_contract_fatal(db_path):
    r = await check_contract(boom, db_path, "explode", "failed")
    assert r["retryable"] is False and "boom (fatal)" in r["text"]


async def test_a2a_retryable_flag_crosses_the_wire(db_path):
    async with serve(boom, db_path) as url:
        r = await send_task(url, "m-retry", "boom retry")
    assert r["status"] == "failed" and r["retryable"] is True
