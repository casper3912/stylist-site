#!/usr/bin/env python3
"""Mechanism-backed readability surrogates for PYTHON source — a port of the Java
checker from the owner's `code-readability-evidence` skill (scripts/readability_surrogates.py),
same metrics, same verdict semantics, Python `ast` instead of javalang.

These are NOT readability scores. They are the code properties that fMRI /
eye-tracking / controlled experiments tie to cognitive load:

  vocabulary   distinct identifiers per function     (Peitek 2021: working memory)
  loc          non-blank, non-comment lines          (Peitek 2021: attention)
  max_nesting  deepest block nesting                 (Ajami 2019)
  for_loops    count of for loops                    (Ajami 2019: for > if)
  negations    `not` / `!=` in the source            (Ajami 2019, partial)
  defuse_span  sum over locals of (last use − first assignment) line distance,
               a crude stand-in for DepDegree        (Peitek 2021: data flow)
  mccabe       cyclomatic complexity — NEGATIVE CONTROL: the evidence says
               this should not be the thing that moved.
  name_flags   parameters, and locals live across >5 lines, that are
               single letters outside conventional roles, or vowel-less
               abbreviations                         (Hofmeister 2019, Beniamini 2017,
                                                      Avidan & Feitelson 2017)

Usage:
  readability_surrogates_py.py file.py [file2.py ...] [--json]
  readability_surrogates_py.py --compare before.py after.py
  readability_surrogates_py.py --baseline write verify/readability-baseline.json file.py ...
  readability_surrogates_py.py --baseline check verify/readability-baseline.json file.py ...

Baseline check (the CI gate) fails only on the regressions the evidence ranks
worst: more name_flags, deeper max nesting, or a larger max per-function
vocabulary. McCabe alone moving is deliberately not gated.
"""
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

CONVENTIONAL_SINGLE = {"i", "j", "k", "n", "e", "x", "y", "z", "c", "s", "t", "_"}
KNOWN_ACRONYMS = {"id", "url", "uri", "http", "sql", "xml", "json", "db", "io", "ui",
                  "os", "ip", "api", "csv", "pdf", "html", "css", "js", "ok", "src",
                  "img", "seo", "svg", "ld", "rgb", "hex", "ci", "webp", "jpg", "png", "exif"}
NESTING_NODES = (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.Match)
BRANCH_NODES = (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp, ast.Assert,
                ast.comprehension)


def split_words(name):
    return [p.lower() for p in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", name.replace("_", " ")) if p]


def is_abbreviation(name):
    for part in split_words(name):
        if part in KNOWN_ACRONYMS or part.isdigit():
            continue
        if len(part) >= 3 and not re.search(r"[aeiouy]", part):
            return True
    return False


def max_nesting(node, depth=0):
    deepest = depth
    for child in ast.iter_child_nodes(node):
        step = 1 if isinstance(child, NESTING_NODES) else 0
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            step = 0  # nested defs are their own unit
        deepest = max(deepest, max_nesting(child, depth + step))
    return deepest


def analyze_function(fn, source_lines):
    body_end = max((getattr(n, "end_lineno", None) or fn.lineno) for n in ast.walk(fn))
    body = source_lines[fn.lineno - 1:body_end]
    text = "\n".join(body)
    loc = sum(1 for line in body if line.strip() and not line.strip().startswith("#"))

    identifiers = set()
    branches = 0
    for_loops = 0
    assigned_line = {}
    params = [a.arg for a in fn.args.args + fn.args.kwonlyargs if a.arg != "self"]
    for node in ast.walk(fn):
        if isinstance(node, ast.Name):
            identifiers.add(node.id)
            if isinstance(node.ctx, ast.Store) and node.id not in assigned_line:
                assigned_line[node.id] = node.lineno
        elif isinstance(node, ast.Attribute):
            identifiers.add(node.attr)
        elif isinstance(node, ast.arg):
            identifiers.add(node.arg)
        if isinstance(node, ast.For):
            for_loops += 1
        if isinstance(node, BRANCH_NODES):
            branches += 1
        elif isinstance(node, ast.BoolOp):
            branches += len(node.values) - 1
        elif isinstance(node, ast.Match):
            branches += len(node.cases)
    identifiers.update(params)
    negations = len(re.findall(r"\bnot\b", text)) + text.count("!=")

    def last_use(name, first_line):
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        uses = [line_no for line_no, line in enumerate(body, start=fn.lineno)
                if pattern.search(line) and line_no > first_line]
        return uses[-1] if uses else None

    defuse_span = 0
    spans = {}
    for name, first_line in assigned_line.items():
        last = last_use(name, first_line)
        spans[name] = (last - first_line) if last else 0
        defuse_span += spans[name]

    flags = []
    for param in params:
        if len(param) == 1 and param not in CONVENTIONAL_SINGLE:
            flags.append(f"param '{param}' single-letter")
        elif len(param) == 1:
            flags.append(f"param '{param}' single-letter (conventional, but params matter most)")
        elif is_abbreviation(param):
            flags.append(f"param '{param}' abbreviation")
    for name, span in spans.items():
        if span > 5 and name not in params:
            if len(name) == 1 and name not in CONVENTIONAL_SINGLE:
                flags.append(f"local '{name}' single-letter over {span} lines")
            elif len(name) == 1:
                flags.append(f"local '{name}' conventional single-letter over {span} lines")
            elif is_abbreviation(name):
                flags.append(f"local '{name}' abbreviation over {span} lines")

    return {"function": fn.name, "loc": loc, "vocabulary": len(identifiers),
            "max_nesting": max_nesting(fn), "for_loops": for_loops, "negations": negations,
            "defuse_span": defuse_span, "mccabe": branches + 1, "name_flags": flags}


def analyze_file(path):
    source = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    lines = source.splitlines()
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    functions.sort(key=lambda f: f.lineno)
    return [analyze_function(f, lines) for f in functions]


def totals(results):
    agg = defaultdict(int)
    for r in results:
        for key in ("loc", "vocabulary", "for_loops", "negations", "defuse_span", "mccabe"):
            agg[key] += r[key]
        agg["max_nesting"] = max(agg["max_nesting"], r["max_nesting"])
        agg["name_flags"] += len(r["name_flags"])
    agg["max_vocab_per_function"] = max((r["vocabulary"] for r in results), default=0)
    return dict(agg)


def totals_for(paths):
    merged = []
    for path in paths:
        merged.extend(analyze_file(path))
    return totals(merged), merged


def print_report(results):
    for r in results:
        print(f"{r['function']}: loc={r['loc']} vocab={r['vocabulary']} nest={r['max_nesting']} "
              f"for={r['for_loops']} neg={r['negations']} defuse={r['defuse_span']} mccabe={r['mccabe']}")
        for f in r["name_flags"]:
            print(f"   ! {f}")


def compare(before, after):
    before_totals, after_totals = totals(analyze_file(before)), totals(analyze_file(after))
    print(f"{'metric':24}{'before':>8}{'after':>8}{'delta':>8}")
    for key in ("loc", "vocabulary", "max_vocab_per_function", "max_nesting", "for_loops",
                "negations", "defuse_span", "mccabe", "name_flags"):
        print(f"{key:24}{before_totals[key]:>8}{after_totals[key]:>8}{after_totals[key] - before_totals[key]:>+8}")
    mech_improved = (after_totals["max_vocab_per_function"] < before_totals["max_vocab_per_function"]
                     or after_totals["max_nesting"] < before_totals["max_nesting"] or after_totals["defuse_span"] < before_totals["defuse_span"])
    names_worse = after_totals["name_flags"] > before_totals["name_flags"]
    loc_balloon = after_totals["loc"] > 1.5 * max(before_totals["loc"], 1)
    only_mccabe = after_totals["mccabe"] < before_totals["mccabe"] and not mech_improved
    if names_worse:
        verdict = "FAIL: naming got worse (misleading/abbreviated names are the worst outcome in the evidence)"
    elif loc_balloon:
        verdict = "WARN: LOC ballooned >1.5x — textual size drives attention cost"
    elif only_mccabe:
        verdict = "WARN: only McCabe moved — the fMRI evidence says McCabe is not the load"
    elif mech_improved:
        verdict = "PASS: mechanism-backed surrogate improved without naming regression"
    else:
        verdict = "NEUTRAL: no mechanism-backed surrogate moved"
    print("\n" + verdict)
    return 1 if verdict.startswith("FAIL") else 0


def baseline(mode, baseline_path, paths):
    current, per_function = totals_for(paths)
    current["files"] = sorted(str(p) for p in paths)
    if mode == "write":
        Path(baseline_path).write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"baseline written: {baseline_path}")
        print_report([r for r in per_function if r["name_flags"]])
        return 0
    saved = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
    gated = {"name_flags": "wide-scope naming regressed (worst outcome in the naming literature)",
             "max_nesting": "nesting got deeper (Ajami 2019)",
             "max_vocab_per_function": "a function's identifier vocabulary grew past the baseline (working-memory load)"}
    failures = []
    print(f"{'metric':24}{'baseline':>9}{'now':>7}")
    for key in sorted(k for k in saved if k != "files"):
        print(f"{key:24}{saved[key]:>9}{current[key]:>7}")
        if key in gated and current[key] > saved[key]:
            failures.append(f"{key}: {saved[key]} -> {current[key]} — {gated[key]}")
    if failures:
        print("\nREADABILITY GATE FAIL (fix, or consciously re-baseline with '--baseline write'):")
        for f in failures:
            print("  ✗ " + f)
        for r in per_function:
            for flag in r["name_flags"]:
                print(f"    {r['function']}: {flag}")
        return 1
    print("\nreadability gate: PASS (surrogates at or better than baseline)")
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        sys.exit(1)
    if argv[0] == "--compare":
        sys.exit(compare(argv[1], argv[2]))
    if argv[0] == "--baseline":
        sys.exit(baseline(argv[1], argv[2], argv[3:]))
    as_json = "--json" in argv
    files = [a for a in argv if not a.startswith("--")]
    everything = []
    for f in files:
        everything.extend(analyze_file(f))
    if as_json:
        print(json.dumps(everything, indent=2))
    else:
        print_report(everything)
        print("\nfile totals:", json.dumps(totals(everything)))
