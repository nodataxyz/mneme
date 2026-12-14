#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["polars==2.2.0"]
# ///
"""Aggregate friction records (extract.py output) into tables for the retro skill.

Prints markdown. Joins on the shared keys: session, repo, tool, sig, skill, fp.
Test sessions are left out unless --include-tests.
Usage: summarize.py DIR [--include-tests]
"""

import os
import sys
from collections import Counter

import polars as pl  # ty: ignore[import-not-found]  # installed by uv run --script

pl.Config.set_tbl_formatting("MARKDOWN")
pl.Config.set_tbl_hide_dataframe_shape(True)
pl.Config.set_tbl_hide_column_data_types(True)
pl.Config.set_fmt_str_lengths(120)
pl.Config.set_tbl_width_chars(1000)


def show(title: str, df: pl.DataFrame, all_rows: bool = False) -> None:
    """Print a table under its heading; past 40 rows, elided unless all_rows."""
    print(f"\n### {title}\n")
    with pl.Config(tbl_rows=-1 if all_rows else 40):
        print(df if df.height else "(none)")


# Per group: how many records, in how many sessions.
COUNTED = (pl.len().alias("n"), pl.col("session").n_unique().alias("sessions"))


def evidence(n: int = 3) -> pl.Expr:
    """A few `session8@timestamp:line` references per group."""
    return (
        (
            pl.col("session").str.slice(0, 8)
            + "@"
            + pl.col("ts").str.slice(0, 16)
            + ":"
            + pl.col("line").cast(pl.Utf8)
        )
        .head(n)
        .str.join(", ")
        .alias("evidence")
    )


def main() -> None:
    out = sys.argv[1]
    include_tests = "--include-tests" in sys.argv
    if os.path.getsize(f"{out}/records.jsonl") == 0:
        print("No friction records in the period.")
        return
    sess = pl.read_ndjson(f"{out}/sessions.jsonl", infer_schema_length=None)
    rec = pl.read_ndjson(f"{out}/records.jsonl", infer_schema_length=None)
    optional = {"value": pl.Int64, "exit_code": pl.Int64}
    optional |= dict.fromkeys(
        ["sig", "category", "tool", "skill", "fp", "target"], pl.Utf8
    )
    for c, dtype in optional.items():  # extract.py leaves out empty fields
        if c not in rec.columns:
            rec = rec.with_columns(pl.lit(None, dtype).alias(c))

    print("## Corpus\n")
    print(
        sess.group_by("agent", pl.col("test").fill_null("real"))
        .len()
        .sort("agent", "test")
    )
    main_s = sess.filter(pl.col("agent") == "main")
    show(
        "Test classification (main transcripts)",
        main_s.group_by(pl.col("test").fill_null("real"), "repo")
        .agg(pl.len().alias("n"), pl.col("human_prompts").sum().alias("prompts"))
        .sort("test", "n", descending=[False, True]),
    )
    suspects = main_s.filter(
        pl.col("test").is_null() & pl.col("test_suspect").is_not_null()
    )
    show(
        "Test suspects (started by another session, <= 2 prompts; kept as real)",
        suspects.select(
            pl.col("session").str.slice(0, 8),
            "repo",
            "human_prompts",
            pl.col("start").str.slice(0, 16),
            "title",
        ),
    )

    if not include_tests:
        rec = rec.filter(pl.col("test").is_null())
        sess = sess.filter(pl.col("test").is_null())
    real_main = sess.filter(pl.col("agent") == "main")
    prompts = rec.filter((pl.col("kind") == "prompt") & (pl.col("agent") == "main"))
    calls = rec.filter(pl.col("kind") == "call")
    print(
        f"\nIn the period: real main sessions: {real_main.height}, "
        f"subagent transcripts: {sess.height - real_main.height}, "
        f"human prompts: {prompts.height}, tool calls: {calls.height}"
    )

    show(
        "Tool calls", calls.group_by("tool").len().sort("len", descending=True).head(12)
    )

    edits = calls.filter(
        pl.col("tool").is_in(["Edit", "Write"]) | pl.col("category").is_not_null()
    ).with_columns(pl.coalesce("category", "tool").alias("method"))
    show(
        "File writes by method",
        edits.group_by("method").agg(*COUNTED).sort("n", descending=True),
    )
    perm = rec.filter(pl.col("kind") == "permission")
    show(
        "Permission denials",
        perm.group_by("category", "agent")
        .agg(
            *COUNTED,
            pl.col("sig").drop_nulls().unique().head(4).str.join("; ").alias("sigs"),
            evidence(),
        )
        .sort("n", descending=True),
    )

    err = rec.filter(pl.col("kind") == "tool_error")
    show(
        "Tool errors by category",
        err.group_by("category")
        .agg(
            *COUNTED,
            pl.col("tool").unique().head(4).str.join(",").alias("tools"),
            evidence(),
        )
        .sort("n", descending=True),
    )
    show(
        "Bash errors by signature (n>=3)",
        err.filter(pl.col("tool") == "Bash")
        .group_by("sig")
        .agg(
            *COUNTED,
            pl.col("category").unique().str.join(",").alias("cats"),
        )
        .filter(pl.col("n") >= 3)
        .sort("n", descending=True),
    )
    show(
        "Repeated identical errors (same fingerprint, n>=3)",
        err.group_by("fp")
        .agg(
            *COUNTED,
            pl.col("category").first(),
            pl.col("sig").first(),
            evidence(2),
        )
        .filter(pl.col("n") >= 3)
        .sort("n", descending=True)
        .head(15),
    )

    hooks = rec.filter(pl.col("kind") == "hook_block")
    show(
        "Hook blocks",
        hooks.group_by("tool", "category", "target", "repo")
        .agg(*COUNTED)
        .sort("n", descending=True)
        .head(15),
    )

    codes = (
        hooks.filter(pl.col("sig").is_not_null())
        .with_columns(pl.col("sig").str.split(","))
        .explode("sig")
    )
    show(
        "Lint rule codes behind hook blocks",
        codes.group_by("sig").agg(*COUNTED).sort("n", descending=True).head(15),
    )

    retry = rec.filter(pl.col("kind") == "retry")
    show(
        "Retries after an error",
        retry.group_by("tool", "sig").agg(*COUNTED).sort("n", descending=True).head(15),
    )

    intr = rec.filter(
        pl.col("kind").is_in(
            [
                "interrupt",
                "correction_cue",
                "possible_crash",
                "unanswered_call",
                "api_error",
                "refusal_fallback",
                "warning",
            ]
        )
    )
    show(
        "Interrupts, corrections, crashes (flagged spots)",
        intr.group_by("kind", "category")
        .agg(
            *COUNTED,
            evidence(6),
        )
        .sort("kind", "n", descending=[False, True]),
    )

    waits = rec.filter(pl.col("kind") == "wait")
    park = 8 * 3_600_000  # longer than 8 h: the session was parked, not blocked
    show(
        "Time waiting on the user",
        waits.group_by("category")
        .agg(
            pl.len().alias("n"),
            (pl.col("value").filter(pl.col("value") <= park).sum() / 3_600_000)
            .round(1)
            .alias("hours_excl_parked"),
            (pl.col("value").median() / 60_000).round(1).alias("median_min"),
            (pl.col("value") > 30 * 60_000).sum().alias("over_30min"),
            (pl.col("value") > park).sum().alias("parked_over_8h"),
        )
        .sort("hours_excl_parked", descending=True),
    )
    show(
        "Waits by repo (hours, parked waits left out)",
        waits.filter(pl.col("value") <= park)
        .group_by("repo")
        .agg(
            pl.len().alias("n"),
            (pl.col("value").sum() / 3_600_000).round(1).alias("hours"),
        )
        .sort("hours", descending=True)
        .head(12),
    )
    slow = rec.filter(pl.col("kind") == "slow_file_tool")
    show(
        "File tools slower than 15 s (likely a permission prompt)",
        slow.group_by("tool", "repo")
        .agg(
            pl.len().alias("n"),
            (pl.col("value").median() / 1000).round(0).alias("median_s"),
        )
        .sort("n", descending=True),
    )

    comp = rec.filter(pl.col("kind") == "compaction")
    show(
        "Compactions",
        comp.group_by("category").agg(*COUNTED),
    )

    skills = pl.concat(
        [
            calls.filter(pl.col("tool") == "Skill").select(
                "session", "skill", pl.lit("Skill tool").alias("via")
            ),
            rec.filter(pl.col("kind") == "command").select(
                "session", "skill", pl.lit("slash").alias("via")
            ),
        ]
    )
    show(
        "Skill and command use",
        skills.group_by("skill")
        .agg(
            *COUNTED,
            pl.col("via").unique().str.join(",").alias("via"),
        )
        .sort("n", descending=True)
        .head(30),
    )
    serr = err.filter(pl.col("tool") == "Skill")
    show(
        "Skill tool errors",
        serr.group_by("category").agg(pl.len().alias("n"), evidence()),
    )
    show(
        "Agent (subagent) types",
        calls.filter(pl.col("tool") == "Agent")
        .group_by("target")
        .len()
        .sort("len", descending=True),
    )

    bash = calls.filter(pl.col("tool") == "Bash").sort("file", "line")
    show(
        "Top Bash signatures",
        bash.group_by("sig").agg(*COUNTED).sort("n", descending=True).head(30),
    )

    # repeated command sequences: 3-grams of consecutive Bash signatures, counted across sessions
    grams: Counter[tuple[str, ...]] = Counter()
    gram_sessions: dict[tuple[str, ...], set[str]] = {}
    for (session, _), g in bash.group_by("session", "file", maintain_order=True):
        sigs = [s for s in g["sig"].to_list() if s]
        for i in range(len(sigs) - 2):
            gram = tuple(sigs[i : i + 3])
            if len(set(gram)) == 1:
                continue
            grams[gram] += 1
            gram_sessions.setdefault(gram, set()).add(session)
    rows = [
        {"sequence": " → ".join(k), "n": v, "sessions": len(gram_sessions[k])}
        for k, v in grams.items()
        if len(gram_sessions[k]) >= 3
    ]
    show(
        "Repeated 3-step Bash sequences (>=3 sessions)",
        pl.DataFrame(rows).sort("sessions", "n", descending=True).head(25)
        if rows
        else pl.DataFrame(),
    )

    per = (
        rec.filter(
            pl.col("kind").is_in(
                ["permission", "tool_error", "hook_block", "interrupt", "retry"]
            )
        )
        .group_by("session")
        .agg(pl.len().alias("friction"))
    )
    activity = rec.group_by("session").agg(
        (pl.col("kind") == "prompt").sum().alias("prompts"),
        (pl.col("kind") == "call").sum().alias("tool_calls"),
    )
    top = (
        real_main.select("session", "repo", "title", "start")
        .join(activity, on="session", how="left")
        .join(per, on="session", how="left")
        .with_columns(
            pl.col("friction").fill_null(0),
            (
                pl.col("friction").fill_null(0)
                / pl.col("tool_calls").fill_null(0).clip(1)
                * 100
            )
            .round(1)
            .alias("per_100_calls"),
        )
        .sort("friction", descending=True)
    )
    show(
        "Sessions by friction (main + their subagents)",
        top.with_columns(
            pl.col("session").str.slice(0, 8), pl.col("start").str.slice(0, 16)
        ).head(15),
    )

    peers = rec.filter(pl.col("kind") == "peer")
    show(
        "Cross-session messages received, by sender (uds: local, bridge: remote)",
        peers.group_by("category", "target")
        .agg(*COUNTED)
        .sort("n", descending=True)
        .head(15),
    )

    show(
        "Counts by kind and signature (copy into the report: the trend lasts, "
        "transcripts do not)",
        rec.filter(~pl.col("kind").is_in(["call", "command", "prompt"]))
        .group_by("kind", "category", "sig")
        .agg(*COUNTED)
        .filter(pl.col("n") >= 2)
        .sort("kind", "n", descending=[False, True]),
        all_rows=True,
    )

    spots = rec.filter(
        pl.col("kind").is_in(
            ["permission", "interrupt", "correction_cue", "possible_crash"]
        )
        | (pl.col("kind") == "tool_error") & pl.col("category").str.contains("feedback")
    )
    show(
        "Flagged spots to judge (spot.py <file> <line>)",
        spots.sort("ts").select(
            pl.col("ts").str.slice(0, 16),
            pl.col("session").str.slice(0, 8),
            "kind",
            "category",
            "sig",
            "file",
            "line",
        ),
        all_rows=True,
    )


if __name__ == "__main__":
    main()
