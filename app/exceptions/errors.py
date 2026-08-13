"""Custom exceptions hierarchy for Atlas Agent."""


class AtlasError(Exception):
    """Base exception for all Atlas errors."""

    pass


class SearchProviderError(AtlasError):
    """Raised when web search operations fail unexpectedly."""

    pass


class ScrapeError(AtlasError):
    """Raised when web scraping or content extraction fails."""

    pass


class SSRFValidationError(ScrapeError):
    """Raised when a URL targets forbidden or internal network infrastructure."""

    pass


class LLMProviderError(AtlasError):
    """Raised when LLM calls fail or return unparseable formats after retries."""

    pass


class AgentBudgetExceededError(AtlasError):
    """Raised when workflow iteration, search, scrape, or time budgets are breached."""

    pass


class LoopDetectedError(AtlasError):
    """Raised when an endless loop or stagnant workflow cycle is identified."""

    pass


class ValidationFailureError(AtlasError):
    """Raised when research validation fails critical bounds."""

    pass
