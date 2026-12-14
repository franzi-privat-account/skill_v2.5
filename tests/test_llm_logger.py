import pytest


def test_cost_estimate_uses_per_million_token_pricing(isolated_llm_log):
    usage = {"input_tokens": 500_000, "output_tokens": 100_000}
    # Sonnet 4.6: 3 USD / 15 USD je 1 Mio. Tokens
    assert isolated_llm_log.estimate_cost_usd(usage, "claude-sonnet-4-6") == pytest.approx(1.5 + 1.5)


def test_cost_estimate_includes_cache_tokens_and_tolerates_none(isolated_llm_log):
    usage = {"input_tokens": 0, "output_tokens": 0,
             "cache_creation_input_tokens": 1_000_000, "cache_read_input_tokens": None}
    assert isolated_llm_log.estimate_cost_usd(usage, "claude-sonnet-4-6") == pytest.approx(3.75)


def test_cost_estimate_for_unknown_model_is_zero(isolated_llm_log):
    assert isolated_llm_log.estimate_cost_usd({"input_tokens": 10**6}, "gibt-es-nicht") == 0.0


def test_every_model_has_complete_pricing_and_default_exists(isolated_llm_log):
    for model, profile in isolated_llm_log.MODELS.items():
        assert set(profile["pricing"]) == {"input", "output", "cache_write", "cache_read"}, model
    assert isolated_llm_log.DEFAULT_MODEL in isolated_llm_log.MODELS


def test_set_model_falls_back_to_default_for_unknown_names(isolated_llm_log):
    isolated_llm_log.set_model("claude-opus-5-5")
    assert isolated_llm_log.current_model() == "claude-opus-5-5"
    isolated_llm_log.set_model("quatsch")
    assert isolated_llm_log.current_model() == isolated_llm_log.DEFAULT_MODEL


def test_log_event_writes_jsonl_with_run_context(isolated_llm_log, tmp_path):
    with isolated_llm_log.run("analyse", dokument="avb.docx"):
        isolated_llm_log.log_event("updater", "kontext", {"n": 3})
    (record,) = isolated_llm_log.read_log()
    assert record["type"] == "event" and record["component"] == "updater" and record["event"] == "kontext"
    assert record["data"] == {"n": 3}
    assert record["run_name"] == "analyse" and record["run_context"] == {"dokument": "avb.docx"}
    assert (tmp_path / "logs" / "llm_calls.jsonl").exists()


def test_events_outside_a_run_have_no_run_id(isolated_llm_log):
    isolated_llm_log.log_event("c", "e", {})
    assert "run_id" not in isolated_llm_log.read_log()[0]


def test_read_log_skips_corrupt_lines_and_handles_missing_file(isolated_llm_log):
    assert isolated_llm_log.read_log() == []
    isolated_llm_log.log_event("c", "e1", {})
    with isolated_llm_log.LOG_FILE.open("a", encoding="utf-8") as f:
        f.write("{kaputte zeile\n\n")
    isolated_llm_log.log_event("c", "e2", {})
    assert [r["event"] for r in isolated_llm_log.read_log()] == ["e1", "e2"]
