#!/usr/bin/env python3
"""Price a period's Claude Code token usage at Anthropic API list prices.

What the period would have cost billed per token (ARCHITECTURE.md, retro, Cost):
one row per model and a total, as a markdown table for retro's Counts.

Usage: price.py (--week YYYY-Www | --since YYYY-MM-DD --until YYYY-MM-DD) [--root DIR]
Exits 1, naming the model or speed, on usage it has no price for: add its rates.

Prices: the claude-api skill (Claude Code 2.1.358, models table cached 2026-12-10),
USD per million tokens. Cache writes are 1.25x input (5-minute TTL) and 2x input
(1-hour TTL).
"""

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from extract import TRANSCRIPTS, parse_period, parse_ts, read_lines

MILLION = 1_000_000
CACHE_WRITE_5M_MULTIPLIER = 1.25
CACHE_WRITE_1H_MULTIPLIER = 2.0


@dataclass(frozen=True)
class Rates:
    """USD per million tokens for one model (for Haiku 5.5, one prompt-length tier)."""

    input: float
    output: float
    cache_read: float


RATES_BY_MODEL: dict[str, Rates] = {
    "claude-fable-5-2": Rates(8.00, 40.00, 0.20),
    "claude-mythos-5-2": Rates(8.00, 40.00, 0.20),
    "claude-fable-5-1": Rates(10.00, 50.00, 0.25),
    "claude-mythos-5-1": Rates(10.00, 50.00, 0.25),
    "claude-fable-5": Rates(10.00, 50.00, 1.00),
    "claude-opus-5-6": Rates(4.00, 20.00, 0.20),
    "claude-opus-5-5": Rates(4.00, 20.00, 0.20),
    "claude-opus-5": Rates(5.00, 25.00, 0.50),
    "claude-opus-4-8": Rates(5.00, 25.00, 0.50),
    "claude-opus-4-7": Rates(5.00, 25.00, 0.50),
    "claude-opus-4-6": Rates(5.00, 25.00, 0.50),
    "claude-sonnet-5-6": Rates(2.00, 10.00, 0.10),
    "claude-sonnet-5-5": Rates(2.00, 10.00, 0.10),
    "claude-sonnet-5": Rates(2.00, 10.00, 0.20),
    "claude-sonnet-4-6": Rates(3.00, 15.00, 0.30),
    "claude-haiku-4-5": Rates(1.00, 5.00, 0.10),
}
# Claude Haiku 5.5 has two rate cards, chosen by the prompt's length.
HAIKU_5_5 = "claude-haiku-5-5"
HAIKU_5_5_LONG_PROMPT_THRESHOLD = 100_000
HAIKU_5_5_SHORT_PROMPT_RATES = Rates(0.10, 0.50, 0.01)
HAIKU_5_5_LONG_PROMPT_RATES = Rates(0.50, 2.50, 0.05)
# Messages Claude Code writes itself (errors, interrupts): no API call.
SYNTHETIC_MODEL = "<synthetic>"


@dataclass
class Totals:
    """Token counts and cost summed over a group of API responses."""

    responses: int = 0
    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0

    def add(self, usage: dict, cost: float) -> None:
        """Count one response."""
        self.responses += 1
        self.input_tokens += usage.get("input_tokens", 0)
        self.cache_write_tokens += usage.get("cache_creation_input_tokens", 0)
        self.cache_read_tokens += usage.get("cache_read_input_tokens", 0)
        self.output_tokens += usage.get("output_tokens", 0)
        self.cost += cost


def rates_for(model: str, usage: dict) -> Rates:
    """The rates of one response; exits on a model with no known price."""
    if model == HAIKU_5_5:
        prompt_tokens = (
            usage.get("input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
        )
        if prompt_tokens > HAIKU_5_5_LONG_PROMPT_THRESHOLD:
            return HAIKU_5_5_LONG_PROMPT_RATES
        return HAIKU_5_5_SHORT_PROMPT_RATES
    if model not in RATES_BY_MODEL:
        sys.exit(f"price.py: no price for model {model!r}: add it to RATES_BY_MODEL")
    return RATES_BY_MODEL[model]


def price_response(model: str, usage: dict) -> float:
    """API list price in USD of one response's usage; exits on fast mode."""
    speed = usage.get("speed", "standard")
    if speed != "standard":
        sys.exit(f"price.py: speed {speed!r} is not priced (fast mode): add its rates")
    rates = rates_for(model, usage)
    cache_creation = usage.get("cache_creation")
    if cache_creation is None:  # older transcripts: no TTL breakdown, assume 5 minutes
        write_5m = usage.get("cache_creation_input_tokens", 0)
        write_1h = 0
    else:
        write_5m = cache_creation.get("ephemeral_5m_input_tokens", 0)
        write_1h = cache_creation.get("ephemeral_1h_input_tokens", 0)
    return (
        usage.get("input_tokens", 0) * rates.input
        + write_5m * rates.input * CACHE_WRITE_5M_MULTIPLIER
        + write_1h * rates.input * CACHE_WRITE_1H_MULTIPLIER
        + usage.get("cache_read_input_tokens", 0) * rates.cache_read
        + usage.get("output_tokens", 0) * rates.output
    ) / MILLION


def read_responses(
    root: Path, since: datetime, until: datetime
) -> Iterator[tuple[str, dict]]:
    """(model, usage) once per API response made in [since, until), across all files.

    Claude Code writes one line per content block, each with the response's full
    usage, and a resumed session or a remote-control copy repeats lines in another
    file: a response is its message id and request id. Files last modified before
    since are not opened (append-only).
    """
    seen: set[tuple[str | None, str | None]] = set()
    for path in sorted(root.rglob("*.jsonl")):
        if path.stat().st_mtime < since.timestamp():
            continue
        for line in read_lines(path):
            if '"usage"' not in line:
                continue  # most lines: left unparsed
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue  # a line cut by a crash, or being written
            message = record.get("message") or {}
            model, usage = message.get("model") or "", message.get("usage")
            if (
                record.get("type") != "assistant"
                or not usage
                or model == SYNTHETIC_MODEL
            ):
                continue
            key = (message.get("id"), record.get("requestId"))
            if key != (None, None):  # no ids (none seen so far): no copy to find
                if key in seen:
                    continue
                seen.add(key)
            moment = parse_ts(record.get("timestamp"))
            if moment and since <= moment < until:
                yield model, usage


def format_tokens(count: int) -> str:
    """A token count in millions."""
    return f"{count / MILLION:,.2f}M"


def format_row(name: str, totals: Totals) -> str:
    """One markdown table row."""
    cells = [
        name,
        str(totals.responses),
        format_tokens(totals.input_tokens),
        format_tokens(totals.cache_write_tokens),
        format_tokens(totals.cache_read_tokens),
        format_tokens(totals.output_tokens),
        f"{totals.cost:,.2f}",
    ]
    return "| " + " | ".join(cells) + " |"


def main() -> None:
    """Print the period's cost table."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--week", help="ISO week, YYYY-Www")
    parser.add_argument("--since", help="YYYY-MM-DD, inclusive")
    parser.add_argument("--until", help="YYYY-MM-DD, inclusive")
    parser.add_argument("--root", type=Path, default=TRANSCRIPTS)
    arguments = parser.parse_args()
    since, until = parse_period(arguments)
    by_model: dict[str, Totals] = defaultdict(Totals)
    total = Totals()
    for model, usage in read_responses(arguments.root, since, until):
        cost = price_response(model, usage)
        by_model[model].add(usage, cost)
        total.add(usage, cost)
    print("| model | responses | input | cache write | cache read | output | USD |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for model, totals in sorted(by_model.items(), key=lambda item: -item[1].cost):
        print(format_row(model, totals))
    print(format_row("total", total))


if __name__ == "__main__":
    main()
