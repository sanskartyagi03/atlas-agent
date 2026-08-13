"""LLM Provider abstraction supporting Gemini API and Mock Provider for deterministic testing."""

import json
import re
from abc import ABC, abstractmethod
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import settings
from app.core.logging import logger
from app.exceptions.errors import LLMProviderError
from app.schemas.agent import EvidenceItem, ExecutionMetadata
from app.schemas.research import FinalReport, ResearchOutput, ResearchPlan, ValidationResult
from app.schemas.routing import SupervisorDecision

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Abstract base interface for LLM operations."""

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        system_prompt: str = "",
    ) -> T:
        """Generates structured output conforming strictly to a Pydantic model."""
        pass

    @abstractmethod
    async def generate_text(
        self,
        prompt: str,
        system_prompt: str = "",
    ) -> str:
        """Generates freeform text content."""
        pass


class MockLLMProvider(LLMProvider):
    """Deterministic Mock LLM provider for cost-free, fast testing without API credentials."""

    def __init__(self) -> None:
        self.call_count = 0

    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        system_prompt: str = "",
    ) -> T:
        self.call_count += 1
        logger.info("mock_llm_structured_call", schema=response_schema.__name__)

        if response_schema == SupervisorDecision:
            # Parse last transition from Recent History in prompt context
            history_match = re.search(r"Recent History:\s*(\[.*?\])", prompt, re.DOTALL)
            last_agent = ""
            if history_match:
                try:
                    history_list = eval(history_match.group(1))
                    if history_list and isinstance(history_list, list):
                        last_agent = str(history_list[-1]).replace("supervisor->", "")
                except Exception:
                    pass

            if not last_agent or last_agent == "planner" or "Plan Steps: []" in prompt:
                if "Plan Steps: []" in prompt or "Not formulated" in prompt:
                    return SupervisorDecision(
                        next_agent="planner",
                        reason="No research plan exists yet.",
                        should_finish=False,
                    )
                return SupervisorDecision(
                    next_agent="search",
                    reason="Initial search queries need to be executed.",
                    should_finish=False,
                )
            elif last_agent == "search":
                return SupervisorDecision(
                    next_agent="scraper",
                    reason="Unscraped search URLs are waiting.",
                    should_finish=False,
                )
            elif last_agent == "scraper":
                return SupervisorDecision(
                    next_agent="data_processor",
                    reason="Scraped text requires deterministic cleaning.",
                    should_finish=False,
                )
            elif last_agent == "data_processor":
                return SupervisorDecision(
                    next_agent="researcher",
                    reason="Analyze cleaned text and extract structured evidence.",
                    should_finish=False,
                )
            elif last_agent == "researcher":
                return SupervisorDecision(
                    next_agent="validator",
                    reason="Must evaluate quality and completeness with validator before writer.",
                    should_finish=False,
                )
            elif last_agent == "validator":
                if "Validation Passed: True" in prompt:
                    return SupervisorDecision(
                        next_agent="writer",
                        reason="Validation passed. Ready to generate final report.",
                        should_finish=False,
                    )
                elif "Pending Search Queries: ['" in prompt:
                    return SupervisorDecision(
                        next_agent="search",
                        reason="Validation incomplete; execute pending search queries.",
                        should_finish=False,
                    )
                else:
                    return SupervisorDecision(
                        next_agent="writer",
                        reason="Validation incomplete; search queries exhausted.",
                        should_finish=False,
                    )
            else:
                return SupervisorDecision(
                    next_agent="writer",
                    reason="Sufficient research completed.",
                    should_finish=False,
                )

        elif response_schema == ResearchPlan:
            topic = "Research Topic"
            if "query:" in prompt.lower():
                topic_match = re.search(r"query:\s*(.+)", prompt, re.IGNORECASE)
                if topic_match:
                    topic = topic_match.group(1).strip()
            return ResearchPlan(
                objective=f"Analyze and produce an evidence-based synthesis for: {topic}",
                steps=[
                    "Identify key concepts and architecture",
                    "Gather market and implementation facts",
                    "Evaluate trade-offs and performance characteristics",
                    "Synthesize findings and actionable recommendations",
                ],
                search_queries=[
                    f"{topic} PostgreSQL relational architecture trade-offs",
                    f"{topic} MongoDB document architecture trade-offs",
                ],
            )

        elif response_schema == ResearchOutput:
            # Parse XML tags from prompt context passed by format_documents_for_llm
            urls = re.findall(r"<source_url>(.*?)</source_url>", prompt)
            titles = re.findall(r"<title>(.*?)</title>", prompt)
            contents = re.findall(r"<content>\s*(.*?)\s*</content>", prompt, re.DOTALL)

            evidence_items: list[EvidenceItem] = []
            findings: list[str] = []

            for i in range(min(len(urls), len(contents))):
                src_url = urls[i].strip()
                src_title = titles[i].strip() if i < len(titles) else "Retrieved Web Source"
                doc_text = contents[i].strip()

                if src_url and doc_text:
                    sentences = [s.strip() for s in doc_text.split(".") if s.strip()]
                    excerpt = (sentences[0] + ".") if sentences else doc_text[:150]
                    claim = f"Verified finding from {src_title}: {excerpt[:90]}"

                    evidence_items.append(
                        EvidenceItem(
                            claim=claim,
                            source_url=src_url,
                            source_title=src_title,
                            quote_or_excerpt=excerpt,
                            confidence=0.95,
                        )
                    )
                    findings.append(f"Grounded finding from {src_title}: {excerpt[:120]}")

            if not evidence_items:
                return ResearchOutput(
                    findings=[],
                    evidence=[],
                    contradictions=[],
                    gaps=["No usable web content available to extract grounded evidence."],
                    sufficient_information=False,
                )

            return ResearchOutput(
                findings=findings,
                evidence=evidence_items,
                contradictions=[],
                gaps=[],
                sufficient_information=True,
            )

        elif response_schema == ValidationResult:
            # Multi-round validation logic:
            # If Usable Scraped Documents Count is 0 or 1 on a comparison task -> Fail round 1
            docs_count_match = re.search(r"Successful Documents Count:\s*(\d+)", prompt)
            doc_count = int(docs_count_match.group(1)) if docs_count_match else 0

            is_comparison = "compare" in prompt.lower() or "vs" in prompt.lower()

            if doc_count < 2 and is_comparison:
                return ValidationResult(
                    passed=False,
                    completeness_score=0.55,
                    evidence_score=0.75,
                    source_diversity_score=0.50,
                    missing_information=[
                        "Requires MongoDB document architecture source for complete comparison."
                    ],
                    reason="Validation failed: single-source comparison incomplete.",
                    recommended_next_action="search_more",
                )
            elif doc_count == 0 or "Evidence Items Count: 0" in prompt:
                return ValidationResult(
                    passed=False,
                    completeness_score=0.30,
                    evidence_score=0.0,
                    source_diversity_score=0.0,
                    missing_information=["No verified evidence found in retrieved web sources."],
                    reason="Validation failed: zero evidence items.",
                    recommended_next_action="search_more",
                )

            return ValidationResult(
                passed=True,
                completeness_score=0.92,
                evidence_score=0.90,
                source_diversity_score=0.90,
                reason="Research objective satisfied with grounded multi-source evidence.",
                recommended_next_action="finish",
            )

        elif response_schema == FinalReport:
            # Parse source URLs and claims using regex safely
            sources = list(
                dict.fromkeys(re.findall(r"(mock://[a-zA-Z0-9\-_]+|https?://[^\s'\"\]]+)", prompt))
            )
            claims = re.findall(r"['\"]claim['\"]\:\s*['\"](.*?)['\"]", prompt)

            evidence_list: list[EvidenceItem] = []
            for i, src in enumerate(sources):
                claim_text = claims[i] if i < len(claims) else f"Grounded evidence from {src}"
                evidence_list.append(
                    EvidenceItem(
                        claim=claim_text,
                        source_url=src,
                        source_title=src.replace("mock://", "").title(),
                        quote_or_excerpt=claim_text,
                        confidence=0.95,
                    )
                )

            has_evidence = len(sources) > 0

            findings = (
                [f"Grounded finding: {e.claim}" for e in evidence_list]
                if has_evidence
                else ["No verified findings could be grounded from usable web content."]
            )

            return FinalReport(
                task="Autonomous Research Task",
                summary=(
                    "The research confirms technological capabilities and "
                    "architectural trade-offs grounded in verified web evidence."
                    if has_evidence
                    else (
                        "Atlas could not retrieve enough reliable evidence to produce "
                        "a supported conclusion."
                    )
                ),
                findings=findings,
                evidence=evidence_list,
                contradictions=[],
                limitations=[],
                sources=sources,
                research_status="COMPLETED" if has_evidence else "INSUFFICIENT_EVIDENCE",
                validation_passed=has_evidence,
                termination_reason="VALIDATED" if has_evidence else "NO_USABLE_EVIDENCE",
                execution=ExecutionMetadata(
                    iterations=12,
                    llm_calls=18,
                    search_queries=2,
                    pages_scraped=len(sources),
                    execution_time_seconds=0.0,
                    termination_reason="VALIDATED" if has_evidence else "NO_USABLE_EVIDENCE",
                    completed=has_evidence,
                ),
            )

        raise LLMProviderError(f"MockLLMProvider does not support schema: {response_schema}")

    async def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        self.call_count += 1
        return "Mock LLM text response synthesized successfully."


class GeminiLLMProvider(LLMProvider):
    """Production Gemini API provider utilizing google-genai SDK."""

    def __init__(
        self,
        api_key: str = "",
        model_name: str = "gemini-2.5-flash",
    ) -> None:
        self.api_key = api_key or settings.llm_api_key
        self.model_name = model_name or settings.llm_model
        if not self.api_key:
            raise LLMProviderError("LLM_API_KEY is required for GeminiLLMProvider")
        self.client = genai.Client(api_key=self.api_key)

    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        system_prompt: str = "",
    ) -> T:
        try:
            config = types.GenerateContentConfig(
                system_instruction=system_prompt if system_prompt else None,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=0.1,
            )

            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )

            if not response.text:
                raise LLMProviderError("Gemini API returned an empty response.")

            parsed_json = json.loads(response.text)
            return response_schema.model_validate(parsed_json)

        except Exception as exc:
            logger.error("gemini_structured_error", error=str(exc))
            raise LLMProviderError(f"Gemini generation failed: {exc}") from exc

    async def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        try:
            config = types.GenerateContentConfig(
                system_instruction=system_prompt if system_prompt else None,
                temperature=0.2,
            )
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )
            return response.text or ""
        except Exception as exc:
            logger.error("gemini_text_error", error=str(exc))
            raise LLMProviderError(f"Gemini text generation failed: {exc}") from exc


def get_llm_provider(
    provider_name: str = "",
    api_key: str = "",
    model_name: str = "",
) -> LLMProvider:
    """Factory helper to obtain configured LLM provider."""
    provider = provider_name or settings.llm_provider
    if provider == "mock" or not (api_key or settings.llm_api_key):
        logger.info("using_mock_llm_provider")
        return MockLLMProvider()
    return GeminiLLMProvider(api_key=api_key, model_name=model_name)
