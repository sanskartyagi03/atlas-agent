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
    def compute_progress_snapshot(cls, state: AgentState) -> dict[str, Any]:
        """Computes a dictionary snapshot of measurable progress indicators from graph state."""
        return {
            "executed_queries_count": len(state.get("executed_queries", [])),
            "visited_urls_count": len(state.get("visited_urls", [])),
            "scraped_documents_count": len(
                [d for d in state.get("scraped_documents", []) if d.get("usable")]
            ),
            "evidence_count": len(state.get("evidence", [])),
            "findings_count": len(state.get("findings", [])),
            "validation_score": round(float(state.get("validation_score", 0.0)), 2),
            "current_step": state.get("current_step", 0),
        }

    @classmethod
    def evaluate_state_guards(cls, state: AgentState) -> tuple[bool, str | None, str | None]:
        """Evaluates iteration counts, budgets, timeouts, hashes, and sequence cycles with
        progress awareness.

        Returns:
            (should_terminate: bool, status: str | None, termination_reason: str | None)
        """
        # 1. Global Wall-clock Timeout Check
        start_time = state.get("start_time_timestamp", 0.0)
        if start_time > 0:
            elapsed = time.time() - start_time
            max_runtime = float(state.get("max_total_runtime_seconds", 180.0))
            if elapsed > max_runtime:
                reason = f"Wall-clock deadline of {max_runtime}s exceeded."
                logger.warning(
                    "loop_guard_trigger",
                    loop_detection_reason=reason,
                    repeated_pattern="N/A",
                    progress_signature=cls.compute_progress_snapshot(state),
                    iteration_count=state.get("iteration_count", 0),
                    llm_call_count=state.get("llm_call_count", 0),
                    search_query_count=state.get("search_query_count", 0),
                    scraped_page_count=state.get("scraped_page_count", 0),
                    validation_score=state.get("validation_score", 0.0),
                    previous_validation_score=state.get("previous_validation_score", 0.0),
                    status=STATUS_TIMED_OUT,
                )
                return True, STATUS_TIMED_OUT, reason

        # 2. Maximum Global Iterations Limit
        current_iterations = state.get("iteration_count", 0)
        max_iterations = state.get("max_iterations", 15)
        if current_iterations >= max_iterations:
            reason = f"Reached max iteration limit ({max_iterations})."
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern="N/A",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=state.get("llm_call_count", 0),
                search_query_count=state.get("search_query_count", 0),
                scraped_page_count=state.get("scraped_page_count", 0),
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_MAX_ITERATIONS_REACHED,
            )
            return True, STATUS_MAX_ITERATIONS_REACHED, reason

        # 3. Resource Budget Caps
        llm_calls = state.get("llm_call_count", 0)
        max_llm = state.get("max_llm_calls", 25)
        if llm_calls >= max_llm:
            reason = f"Exceeded max LLM calls budget ({max_llm})."
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern="N/A",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=llm_calls,
                search_query_count=state.get("search_query_count", 0),
                scraped_page_count=state.get("scraped_page_count", 0),
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_BUDGET_EXCEEDED,
            )
            return True, STATUS_BUDGET_EXCEEDED, reason

        search_count = state.get("search_query_count", 0)
        max_searches = state.get("max_search_queries", 10)
        if search_count >= max_searches:
            reason = f"Exceeded max search queries budget ({max_searches})."
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern="N/A",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=llm_calls,
                search_query_count=search_count,
                scraped_page_count=state.get("scraped_page_count", 0),
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_BUDGET_EXCEEDED,
            )
            return True, STATUS_BUDGET_EXCEEDED, reason

        scrape_count = state.get("scraped_page_count", 0)
        max_scrapes = state.get("max_scraped_pages", 20)
        if scrape_count >= max_scrapes:
            reason = f"Exceeded max scraped pages budget ({max_scrapes})."
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern="N/A",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=llm_calls,
                search_query_count=search_count,
                scraped_page_count=scrape_count,
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_BUDGET_EXCEEDED,
            )
            return True, STATUS_BUDGET_EXCEEDED, reason

        # 4. Agent Sequence Pattern Loop Detection (Progress-Aware)
        history = state.get("recent_agent_history", [])
        is_seq_loop, seq_pattern = cls.detect_sequence_pattern(history, state)
        if is_seq_loop:
            reason = "Cyclic agent transition sequence pattern detected without progress."
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern=seq_pattern or "N/A",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=llm_calls,
                search_query_count=search_count,
                scraped_page_count=scrape_count,
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_LOOP_DETECTED,
            )
            return True, STATUS_LOOP_DETECTED, reason

        # 5. Action Fingerprint Hashing for Repeated Identical Non-Progressing Operations
        seen_actions = state.get("seen_actions", [])
        stagnant_count = state.get("stagnant_iterations_count", 0)
        if seen_actions:
            last_action = seen_actions[-1]
            occurrences = seen_actions.count(last_action)
            if occurrences > MAX_REPEATED_ACTIONS and stagnant_count >= 1:
                reason = f"Action signature repeated {occurrences} times without progress."
                logger.warning(
                    "loop_guard_trigger",
                    loop_detection_reason=reason,
                    repeated_pattern=f"Action signature hash {last_action[:8]} (x{occurrences})",
                    progress_signature=cls.compute_progress_snapshot(state),
                    iteration_count=current_iterations,
                    llm_call_count=llm_calls,
                    search_query_count=search_count,
                    scraped_page_count=scrape_count,
                    validation_score=state.get("validation_score", 0.0),
                    previous_validation_score=state.get("previous_validation_score", 0.0),
                    status=STATUS_LOOP_DETECTED,
                )
                return True, STATUS_LOOP_DETECTED, reason

        # 6. Stagnant Validation Progress Detection
        pending_queries = state.get("search_queries", [])
        if stagnant_count >= MAX_STAGNANT_ITERATIONS and not pending_queries:
            reason = (
                f"Validation score stagnant across {stagnant_count} consecutive turns "
                "with no new queries."
            )
            logger.warning(
                "loop_guard_trigger",
                loop_detection_reason=reason,
                repeated_pattern=f"Stagnant score {state.get('validation_score', 0.0)}",
                progress_signature=cls.compute_progress_snapshot(state),
                iteration_count=current_iterations,
                llm_call_count=llm_calls,
                search_query_count=search_count,
                scraped_page_count=scrape_count,
                validation_score=state.get("validation_score", 0.0),
                previous_validation_score=state.get("previous_validation_score", 0.0),
                status=STATUS_LOOP_DETECTED,
            )
            return True, STATUS_LOOP_DETECTED, reason

        return False, None, None

    @classmethod
    def detect_sequence_pattern(
        cls, history: list[str], state: AgentState | None = None
    ) -> tuple[bool, str | None]:
        """Detects repeating sequence patterns in recent agent transitions.

        Returns (is_loop, pattern_str). Loop is detected ONLY if progress has stagnant or stopped.
        """
        if len(history) < 4:
            return False, None

        # Clean agent names
        clean_agents = [h.replace("supervisor->", "").strip() for h in history]

        # Check cycle length 2 (A->B->A->B)
        cycle2_detected = False
        pattern2_str = ""
        if len(clean_agents) >= 4:
            if clean_agents[-1] == clean_agents[-3] and clean_agents[-2] == clean_agents[-4]:
                cycle2_detected = True
                pattern2_str = f"{clean_agents[-2]} -> {clean_agents[-1]}"

        # Check cycle length 3 (A->B->C->A->B->C)
        cycle3_detected = False
        pattern3_str = ""
        if len(clean_agents) >= 6:
            if (
                clean_agents[-1] == clean_agents[-4]
                and clean_agents[-2] == clean_agents[-5]
                and clean_agents[-3] == clean_agents[-6]
            ):
                cycle3_detected = True
                pattern3_str = f"{clean_agents[-3]} -> {clean_agents[-2]} -> {clean_agents[-1]}"

        if not (cycle2_detected or cycle3_detected):
            return False, None

        pattern_found = pattern2_str if cycle2_detected else pattern3_str

        # If state is provided, check if measurable progress was achieved during refinement
        if state is not None:
            stagnant_count = state.get("stagnant_iterations_count", 0)
            pending_queries = state.get("search_queries", [])
            scraped_docs = [d for d in state.get("scraped_documents", []) if d.get("usable")]
            evidence = state.get("evidence", [])

            # If new pending queries exist and stagnant_count is 0, progress is being made.
            if pending_queries and stagnant_count == 0:
                return False, None

            # If evidence has been accumulated and stagnant_count < 2, allow continuation
            if len(evidence) > 0 and stagnant_count < 2 and len(scraped_docs) > 0:
                return False, None

        return True, pattern_found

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
