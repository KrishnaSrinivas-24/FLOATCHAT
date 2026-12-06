"""USD per 1M tokens (input, output), standard paid tier. Checked 2026-12-05.

Sources: https://ai.google.dev/gemini-api/docs/pricing (2.5 models, 3.5-flash);
https://openrouter.ai/google/gemini-3.5-flash-lite-20260721 (3.5-flash-lite, not on Google's page that day).
Local models (Ollama) cost $0 in API fees; electricity is not counted.
"""

from typing import Optional

PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


def cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
    if provider == "ollama":
        return 0.0
    price = PRICES.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 8)
