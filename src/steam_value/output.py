"""Rendering: colorized terminal table, JSON, and CSV output."""

from __future__ import annotations

import csv
import io
import json
import os
import sys

STRONG_BUY_THRESHOLD = 3.0

GREEN = "\033[92m"
CYAN = "\033[96m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"

COLUMNS = ["rank", "name", "score", "H_eff", "E", "M", "T", "R", "price", "discount"]


def _use_color(no_color_flag: bool) -> bool:
    if no_color_flag or os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # enable ANSI escape processing on Windows consoles
    return True


def _row_dict(rank: int, r: dict) -> dict:
    return {
        "rank": rank,
        "name": r["name"],
        "score": round(r["score"], 2),
        "H_eff": round(r["h_eff"], 1),
        "E": round(r["e"], 2),
        "M": round(r["m"], 2),
        "T": round(r["t"], 2),
        "R": round(r["r"], 2),
        "price": round(r["price"], 2),
        "discount": r["discount_percent"],
    }


def render_json(results: list[dict]) -> str:
    return json.dumps([_row_dict(i + 1, r) for i, r in enumerate(results)], indent=2)


def render_csv(results: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for i, r in enumerate(results):
        writer.writerow(_row_dict(i + 1, r))
    return buf.getvalue()


def render_table(results: list[dict], *, no_color: bool = False) -> str:
    color = _use_color(no_color)
    headers = ["#", "Game", "Score", "H_eff", "E", "M", "T", "R", "Price", "Off"]
    rows = []
    for i, r in enumerate(results):
        d = _row_dict(i + 1, r)
        rows.append([
            str(d["rank"]),
            d["name"][:44],
            f"{d['score']:.2f}",
            f"{d['H_eff']:.1f}h",
            f"{d['E']:.2f}",
            f"{d['M']:.2f}",
            f"{d['T']:.2f}",
            f"{d['R']:.2f}",
            f"${d['price']:.2f}",
            f"-{d['discount']}%" if d["discount"] else "",
        ])
    widths = [max(len(h), *(len(row[i]) for row in rows)) if rows else len(h)
              for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            parts.append(cell.ljust(widths[i]) if i == 1 else cell.rjust(widths[i]))
        return "  ".join(parts).rstrip()

    lines = []
    header_line = fmt(headers)
    lines.append(f"{BOLD}{header_line}{RESET}" if color else header_line)
    lines.append("-" * len(header_line))
    for row, r in zip(rows, results):
        line = fmt(row)
        if color:
            if r["score"] >= STRONG_BUY_THRESHOLD:
                line = f"{GREEN}{line}{RESET}"
            elif r["score"] >= 1.5:
                line = f"{CYAN}{line}{RESET}"
            elif r["score"] < 1.0:
                line = f"{DIM}{line}{RESET}"
        lines.append(line)
    return "\n".join(lines)
