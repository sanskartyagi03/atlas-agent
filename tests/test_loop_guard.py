"""Comprehensive unit tests for LoopGuard safeguards and budget controls."""

import time

from app.core.constants import (
    STATUS_BUDGET_EXCEEDED,
    STATUS_LOOP_DETECTED,
    STATUS_MAX_ITERATIONS_REACHED,
    STATUS_TIMED_OUT,
)
from app.graph.state import create_initial_state
from app.services.loop_guard import LoopGuard


def test_max_iterations_termination():
    """Verify workflow terminates when max_iterations is reached."""
    state = create_initial_state(task_id="t1", user_query="test query", max_iterations=5)
    state["iteration_count"] = 5

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_MAX_ITERATIONS_REACHED
    assert "Reached max iteration limit" in reason


def test_budget_exhaustion_llm_calls():
    """Verify workflow terminates when LLM budget is exceeded."""
    state = create_initial_state(task_id="t2", user_query="test query", max_llm_calls=3)
    state["llm_call_count"] = 3

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_BUDGET_EXCEEDED
    assert "LLM calls budget" in reason


def test_budget_exhaustion_searches():
    """Verify workflow terminates when search budget is exceeded."""
    state = create_initial_state(task_id="t3", user_query="test query", max_search_queries=2)
    state["search_query_count"] = 2

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_BUDGET_EXCEEDED
    assert "search queries budget" in reason


def test_wall_clock_timeout():
    """Verify workflow terminates if wall-clock deadline is breached."""
    state = create_initial_state(task_id="t4", user_query="test query")
    state["start_time_timestamp"] = time.time() - 200  # 200s ago (>180s limit)

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_TIMED_OUT
    assert "Wall-clock deadline" in reason


def test_duplicate_action_detection():
    """Verify LoopGuard detects repeated identical action signatures."""
    state = create_initial_state(task_id="t5", user_query="test query")
    # 3 identical signatures (> MAX_REPEATED_ACTIONS)
    state["seen_actions"] = ["sig123", "sig123", "sig123"]

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_LOOP_DETECTED
    assert "Action signature repeated" in reason


def test_sequence_pattern_loop_detection():
    """Verify LoopGuard detects cyclic agent patterns A->B->A->B."""
    history_cycle = ["search", "scraper", "search", "scraper"]
    assert LoopGuard.detect_sequence_pattern(history_cycle) is True

    history_triple_cycle = ["search", "scraper", "validator", "search", "scraper", "validator"]
    assert LoopGuard.detect_sequence_pattern(history_triple_cycle) is True

    history_normal = ["planner", "search", "scraper", "researcher", "validator"]
    assert LoopGuard.detect_sequence_pattern(history_normal) is False


def test_stagnant_progress_detection():
    """Verify LoopGuard terminates when validation score remains stagnant."""
    state = create_initial_state(task_id="t6", user_query="test query")
    state["stagnant_iterations_count"] = 2

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_LOOP_DETECTED
    assert "stagnant across 2 consecutive turns" in reason
