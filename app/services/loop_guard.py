"""LoopGuard service enforcing deterministic loop control, action hashing, and budgets."""

import time
from typing import Any

from app.core.constants import (
    MAX_REPEATED_ACTIONS,
    MAX_STAGNANT_ITERATIONS,
    STATUS_BUDGET_EXCEEDED,
    STATUS_LOOP_DETECTED,
    STATUS_MAX_ITERATIONS_REACHED,
    STATUS_TIMED_OUT,
)
from app.core.logging import logger
from app.graph.state import AgentState
from app.services.deduplication import compute_action_signature


class LoopGuard:
    """Central guardrail preventing infinite loops, duplicate actions, and budget exhaustion."""

    @classmethod
    def evaluate_state_guards(cls, state: AgentState) -> tuple[bool, str | None, str | None]:
        """Evaluates iteration counts, budgets, timeouts, hashes, and sequence cycles.

        Returns:
            (should_terminate: bool, status: str | None, termination_reason: str | None)
        """
        # 1. Global Wall-clock Timeout Check
        start_time = state.get("start_time_timestamp", 0.0)
        if start_time > 0:
            elapsed = time.time() - start_time
            max_runtime = 180.0
            if elapsed > max_runtime:
                logger.warning("wall_clock_timeout_exceeded", elapsed=elapsed, limit=max_runtime)
                return True, STATUS_TIMED_OUT, f"Wall-clock deadline of {max_runtime}s exceeded."

        # 2. Maximum Global Iterations Limit
        current_iterations = state.get("iteration_count", 0)
        max_iterations = state.get("max_iterations", 10)
        if current_iterations >= max_iterations:
            logger.warning(
                "max_iterations_reached",
                current=current_iterations,
                limit=max_iterations,
            )
            return (
                True,
                STATUS_MAX_ITERATIONS_REACHED,
                f"Reached max iteration limit ({max_iterations}).",
            )

        # 3. Resource Budget Caps
        llm_calls = state.get("llm_call_count", 0)
        max_llm = state.get("max_llm_calls", 15)
        if llm_calls >= max_llm:
            return True, STATUS_BUDGET_EXCEEDED, f"Exceeded max LLM calls budget ({max_llm})."

        search_count = state.get("search_query_count", 0)
        max_searches = state.get("max_search_queries", 10)
        if search_count >= max_searches:
            return (
                True,
                STATUS_BUDGET_EXCEEDED,
                f"Exceeded max search queries budget ({max_searches}).",
            )

        scrape_count = state.get("scraped_page_count", 0)
        max_scrapes = state.get("max_scraped_pages", 20)
        if scrape_count >= max_scrapes:
            return (
                True,
                STATUS_BUDGET_EXCEEDED,
                f"Exceeded max scraped pages budget ({max_scrapes}).",
            )

        # 4. Action Fingerprint Hashing for Repeated Identical Operations
        seen_actions = state.get("seen_actions", [])
        if seen_actions:
            last_action = seen_actions[-1]
            occurrences = seen_actions.count(last_action)
            if occurrences > MAX_REPEATED_ACTIONS:
                logger.warning(
                    "duplicate_action_loop_detected",
                    signature=last_action,
                    occurrences=occurrences,
                )
                return (
                    True,
                    STATUS_LOOP_DETECTED,
                    f"Action signature repeated {occurrences} times without progress.",
                )

        # 5. Agent Sequence Pattern Loop Detection (A->B->A->B or A->B->C->A->B->C)
        history = state.get("recent_agent_history", [])
        if cls.detect_sequence_pattern(history):
            logger.warning("agent_sequence_loop_detected", history=history)
            return True, STATUS_LOOP_DETECTED, "Cyclic agent transition sequence pattern detected."

        # 6. Stagnant Validation Progress Detection
        stagnant_count = state.get("stagnant_iterations_count", 0)
        if stagnant_count >= MAX_STAGNANT_ITERATIONS:
            logger.warning("stagnant_progress_loop_detected", stagnant_count=stagnant_count)
            return (
                True,
                STATUS_LOOP_DETECTED,
                f"Validation score stagnant across {stagnant_count} consecutive turns.",
            )

        return False, None, None

    @staticmethod
    def detect_sequence_pattern(history: list[str]) -> bool:
        """Detects repeating sequence patterns in recent agent transitions.

        Examples:
            ['search', 'scraper', 'search', 'scraper'] -> True
            ['search', 'scraper', 'val', 'search', 'scraper', 'val'] -> True
        """
        if len(history) < 4:
            return False

        # Test cycle length 2
        if len(history) >= 4:
            if history[-1] == history[-3] and history[-2] == history[-4]:
                return True

        # Test cycle length 3
        if len(history) >= 6:
            if (
                history[-1] == history[-4]
                and history[-2] == history[-5]
                and history[-3] == history[-6]
            ):
                return True

        return False

    @staticmethod
    def register_action(
        state_update: dict[str, Any],
        agent_name: str,
        action: str,
        input_payload: str,
    ) -> None:
        """Helper to append computed action hash to state update dict."""
        sig = compute_action_signature(agent_name, action, input_payload)
        seen = list(state_update.get("seen_actions", []))
        seen.append(sig)
        state_update["seen_actions"] = seen
