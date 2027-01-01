"""What one model call costs, at the listed prices of its model.

Core building blocks:
- PRICE_PER_MILLION: the listed prices of every model a setting may name
- call_cost: the dollars the tokens of one call cost
- require_price: refuses a provider:model whose prices are not listed, before a client is built
"""

from decimal import Decimal

from loan_agent.ports.model_calls import Usage

# Dollars per million input, output, cache-read and cache-write tokens, keyed by the model id of a
# provider:model setting, from the providers' price pages on 2026-11-21, the GPT-6 models' on
# 2026-12-12 and Grok's on 2027-01-01. A cache write costs 1.25 times the input price: Anthropic's
# for an entry that lives five minutes, OpenAI's on the GPT-6 models for one that lives thirty;
# OpenAI charges nothing to write on the GPT-5 models, and xAI lists no charge for a write. Claude
# Haiku 5.5's prices hold for prompts up to 100K tokens, the GPT-6 models' for prompts up to 272K
# and Grok 4.7's for prompts under 200K; a longer prompt is billed higher than its line says.
PRICE_PER_MILLION = {
    model: tuple(Decimal(price) for price in prices)
    for model, prices in {
        "claude-opus-5": ("5", "25", "0.5", "6.25"),
        "claude-sonnet-4-6": ("3", "15", "0.3", "3.75"),
        "claude-haiku-5-5": ("0.10", "0.50", "0.01", "0.125"),
        "claude-haiku-4-5-20251001": ("1", "5", "0.1", "1.25"),
        "gpt-6.2-astra": ("8", "40", "0.4", "10"),
        "gpt-6.1-terra": ("1", "5", "0.05", "1.25"),
        "gpt-5-mini": ("0.25", "2", "0.025", "0"),
        "gpt-5-nano": ("0.05", "0.40", "0.005", "0"),
        "grok-4.7": ("2", "6", "0.5", "0"),
    }.items()
}


def model_id(spec: str) -> str:
    """The model id of a provider:model setting, or of a bare model id."""
    return spec.rpartition(":")[2]


def require_price(spec: str) -> None:
    if model_id(spec) not in PRICE_PER_MILLION:
        raise ValueError(
            f"{spec!r} has no listed price; add its prices per million tokens to "
            "PRICE_PER_MILLION in model_costs.py"
        )


def call_cost(spec: str, usage: Usage) -> Decimal:
    per_input, per_output, per_read, per_write = PRICE_PER_MILLION[model_id(spec)]
    dollars = (
        usage.input_tokens * per_input
        + usage.output_tokens * per_output
        + usage.cache_read_tokens * per_read
        + usage.cache_write_tokens * per_write
    )
    return dollars / 1_000_000
