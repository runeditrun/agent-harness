"""Print what each source has cost and brought in to date, from a CSV of readings. Reads one file, changes nothing.

Columns: source,measure,from,to,value,currency,read. One row is one total over [from,to), or `unknown`.
A value ending in ~ is a figure its read calls partial.
"""
import csv
import datetime
import decimal
import sys

COUNTS = ("visits", "inquiries", "signups", "customers")
MONEY = ("spend", "money_in", "refunds", "costs")
SHOWN = ("spend", *COUNTS, "money_in", "refunds", "costs")
COLUMNS = ["source", "measure", "from", "to", "value", "currency", "read"]


def load(path):
    with open(path, newline="", encoding="utf-8") as file:
        rows = csv.DictReader(file)
        if rows.fieldnames != COLUMNS:
            sys.exit("The first line must be " + ",".join(COLUMNS))
        table = {}
        for row in rows:
            try:
                add(table, row)
            except (ValueError, decimal.InvalidOperation, AttributeError, TypeError) as error:
                sys.exit(f"line {rows.line_num}: {error or 'not a number'}")
    return table


def add(table, row):
    source, measure, value, currency, read = (row[key].strip() for key in ("source", "measure", "value", "currency", "read"))
    if not source or not read or None in row:
        raise ValueError("needs a source, a read (where the figure came from) and seven columns")
    if measure not in SHOWN:
        raise ValueError(f"measure is one of {', '.join(SHOWN)}")
    start, end = (datetime.date.fromisoformat(row[key].strip()) for key in ("from", "to"))
    if start >= end:
        raise ValueError("`to` is the day after the last day counted")
    amount = None if value == "unknown" else decimal.Decimal(value.removesuffix("~"))
    if amount is not None and (not amount.is_finite() or amount < 0 or (measure in COUNTS and amount % 1)):
        raise ValueError("value is a plain figure of zero or more (a refund goes under refunds), with ~ if partial, or unknown")
    if (measure in COUNTS and currency) or (measure in MONEY and amount is not None and not currency):
        raise ValueError("money needs a currency, a count has none")
    readings = table.setdefault(source, {}).setdefault(measure, [])
    for a, b, _, other, _ in readings:
        if start < b and a < end and (other == currency or not (other and currency)):
            raise ValueError(f"{source} {measure} already has a row over some of these days: replace it, or it counts twice")
    readings.append((start, end, amount, currency, value.endswith("~")))


def gaps(readings, start, end):
    """The spans of [start,end) that no known figure covers."""
    missing = []
    for a, b in sorted((a, b) for a, b, amount, *_ in readings if amount is not None):
        if a > start:
            missing.append((start, a))
        start = max(start, b)
    return missing + ([(start, end)] if start < end else [])


def days(start, end):
    return f"{start} to {end - datetime.timedelta(days=1)}"


def cell(sums, partial):
    text = "; ".join(f"{amount} {currency}".strip() for currency, amount in sorted(sums.items()))
    return text + ("~" if partial else "")


def main(path):
    print("| source | days read | " + " | ".join(name.replace("_", " ") for name in SHOWN) + " | left |")
    print("|---" * (len(SHOWN) + 3) + "|")
    notes = []
    for source, measures in load(path).items():
        start = min(row[0] for rows in measures.values() for row in rows)
        end = max(row[1] for rows in measures.values() for row in rows)
        cells, left, blank, partial = [], {}, [], False
        for name in SHOWN:
            known = [row for row in measures.get(name, []) if row[2] is not None]
            if not known:
                cells.append("unknown")
                blank += [name] if name in MONEY else []
                continue
            sums = {}
            for _, _, amount, currency, _ in known:
                sums[currency] = sums.get(currency, 0) + amount
            missing = {currency: gaps([row for row in known if row[3] == currency], start, end) for currency in sorted(sums)}
            for currency, spans in missing.items():
                if spans:
                    label = f"{name} {currency}".strip().replace("_", " ")
                    notes.append(f"{source}: {label} unknown for {', '.join(days(*span) for span in spans)}")
            part = [row for row in known if row[4]]
            notes += [f"{source}: {name.replace('_', ' ')} partial over {days(*row[:2])}, per its read" for row in part]
            short = bool(part) or any(missing.values())
            cells.append(cell(sums, short))
            if name in MONEY:
                partial = partial or short
                for currency, amount in sums.items():
                    left[currency] = left.get(currency, 0) + (amount if name == "money_in" else -amount)
        cells.append("unknown: no " + ", ".join(blank).replace("_", " ") if blank else cell(left, partial))
        print(f"| {source} | {days(start, end)} | " + " | ".join(cells) + " |")
    print("\nleft = money in - refunds - spend - costs. ~ = part of it is unknown:")
    print("\n".join("- " + note for note in notes) or "- none")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: source-money.py <file.csv>")
    main(sys.argv[1])
