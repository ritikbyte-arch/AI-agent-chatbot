"""Deterministic, source-verified HIS field calculation engines."""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def round2(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def round_away_from_zero(value: float, decimals: int = 0) -> float:
    decimals = max(0, min(10, int(decimals)))
    if decimals == 0:
        return float(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    quant = Decimal(1).scaleb(-decimals)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def calculate_grn_line(
    *,
    qty: float,
    rate: float,
    mrp: float,
    packing: float = 1.0,
    free_qty: float = 0.0,
    deal_buy: float = 0.0,
    deal_free: float = 0.0,
    disc_per: float = 0.0,
    disc_amt: float = 0.0,
    grn_disc_per: float = 0.0,
    spcl_disc_per: float = 0.0,
    gst_per: float = 0.0,
    gst_type: str = "CGST & SGST",
) -> dict[str, Any]:
    """Exact Stock Receiving (GRN) / PO line arithmetic matching HIS grnCalc.ts."""
    if qty <= 0 or packing <= 0 or rate < 0 or mrp < 0:
        raise ValueError("qty and packing must be positive; rate and mrp must be non-negative.")
    effective_qty = (deal_buy * qty) / (deal_buy + deal_free) if deal_buy > 0 and deal_free > 0 else qty
    gross = round2(rate * effective_qty)
    if disc_per > 0:
        disc = round2((gross * min(100.0, disc_per)) / 100.0)
    elif disc_amt > 0:
        disc = round2(min(gross, disc_amt))
    else:
        disc = round2((gross * min(100.0, max(0.0, grn_disc_per))) / 100.0)
    spcl = round2(((gross - disc) * min(100.0, max(0.0, spcl_disc_per))) / 100.0)
    taxable = round2(gross - disc - spcl)
    gst = round2((taxable * min(100.0, max(0.0, gst_per))) / 100.0)
    net = round2(taxable + gst)
    units = (qty + max(0.0, free_qty)) * packing
    unit_cost = round2(net / units) if units > 0 else 0.0
    mrp_unit = round2((mrp * (qty + max(0.0, free_qty))) / units) if units > 0 else 0.0
    if gst_type.upper() == "IGST":
        tax_split = {"igst": gst, "cgst": 0.0, "sgst": 0.0}
    else:
        half = round2(gst / 2.0)
        tax_split = {"cgst": half, "sgst": round2(gst - half), "igst": 0.0}
    payable = round(net)
    return {
        "effective_qty": round2(effective_qty),
        "gross": gross,
        "discount": disc,
        "special_discount": spcl,
        "taxable_amount": taxable,
        "gst_amount": gst,
        "tax_split": tax_split,
        "net_amount": net,
        "payable_rounded": payable,
        "round_off": round2(payable - net),
        "total_units": round2(units),
        "unit_cost": unit_cost,
        "mrp_per_unit": mrp_unit,
    }


def calculate_billing_line(
    *,
    qty: int = 1,
    rate: float,
    discount_per: float | None = None,
    discount_amt: float | None = None,
    paid_amount: float = 0.0,
    advance_adjusted: float = 0.0,
) -> dict[str, Any]:
    """Exact OPD/IPD Billing line arithmetic matching HIS helperFunction.ts."""
    if qty < 1 or rate < 0:
        raise ValueError("qty must be >= 1 and rate must be >= 0.")
    gross = round2(qty * rate)
    if discount_amt is not None and discount_amt > 0:
        disc = round2(min(gross, max(0.0, discount_amt)))
        disc_pct = round2((disc / gross) * 100.0) if gross > 0 else 0.0
    else:
        disc_pct = round2(min(100.0, max(0.0, discount_per or 0.0)))
        disc = round2((gross * disc_pct) / 100.0)
    net = round2(gross - disc)
    balance_due = round2(max(0.0, net - max(0.0, paid_amount) - max(0.0, advance_adjusted)))
    return {
        "qty": qty,
        "rate": round2(rate),
        "gross_amount": gross,
        "discount_percent": disc_pct,
        "discount_amount": disc,
        "net_amount": net,
        "paid_amount": round2(max(0.0, paid_amount)),
        "advance_adjusted": round2(max(0.0, advance_adjusted)),
        "balance_due": balance_due,
    }


def calculate_age_from_dob(dob_iso: str, *, reference_date: date | None = None) -> dict[str, int]:
    """Compute AgeYears (0-130), AgeMonths (0-11), AgeDays (0-31) from YYYY-MM-DD."""
    ref = reference_date or date.today()
    dob = date.fromisoformat(dob_iso)
    if dob > ref:
        raise ValueError("DOB cannot be in the future.")
    years = ref.year - dob.year
    months = ref.month - dob.month
    days = ref.day - dob.day
    if days < 0:
        prev_month_last_day = (ref.replace(day=1) - timedelta(days=1)).day
        days += prev_month_last_day
        months -= 1
    if months < 0:
        months += 12
        years -= 1
    if years > 130:
        raise ValueError("Age (years) cannot exceed 130 in HIS registration schema.")
    return {"age_years": years, "age_months": months, "age_days": days}


def calculate_dob_from_age(
    *,
    years: int = 0,
    months: int = 0,
    days: int = 0,
    reference_date: date | None = None,
) -> str:
    """Derive YYYY-MM-DD DOB from HIS AgeYears/AgeMonths/AgeDays."""
    if not (0 <= years <= 130 and 0 <= months <= 11 and 0 <= days <= 31):
        raise ValueError("HIS requires AgeYears 0-130, AgeMonths 0-11, AgeDays 0-31.")
    ref = reference_date or date.today()
    target_year = ref.year - years
    target_month = ref.month - months
    while target_month <= 0:
        target_month += 12
        target_year -= 1
    import calendar
    max_day = calendar.monthrange(target_year, target_month)[1]
    base = date(target_year, target_month, min(ref.day, max_day))
    dob = base - timedelta(days=days)
    return dob.isoformat()


_FORMULA_FUNCS: dict[str, tuple[int, int]] = {
    "min": (1, 50),
    "max": (1, 50),
    "pow": (2, 2),
    "sqrt": (1, 1),
    "abs": (1, 1),
    "log": (1, 1),
    "ln": (1, 1),
    "exp": (1, 1),
    "round": (1, 2),
}


def _tokenize_formula(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    i = 0
    while i < len(expr):
        c = expr[i]
        if c.isspace():
            i += 1
        elif c.isdigit() or (c == "." and i + 1 < len(expr) and expr[i + 1].isdigit()):
            start = i
            dot = False
            while i < len(expr) and (expr[i].isdigit() or (expr[i] == "." and not dot)):
                if expr[i] == ".":
                    dot = True
                i += 1
            tokens.append(("N", expr[start:i]))
        elif c.isalpha() or c == "_":
            start = i
            while i < len(expr) and (expr[i].isalnum() or expr[i] == "_"):
                i += 1
            tokens.append(("I", expr[start:i]))
        elif c in "+-*/^(),":
            tokens.append(("S", c))
            i += 1
        else:
            raise ValueError(f"Character '{c}' is not allowed in a formula.")
    return tokens


def evaluate_lab_formula(
    expression: str,
    *,
    observations: dict[int, float | None] | None = None,
    age_years: float | None = None,
    age_months: float | None = None,
    age_days: float | None = None,
) -> float | None:
    """Safe AST parser and evaluator matching HIS labFormulaEngine.ts."""
    obs = observations or {}
    tokens = _tokenize_formula(expression.strip())
    if not tokens:
        raise ValueError("Formula is empty.")
    pos = 0

    def peek() -> tuple[str, str] | None:
        return tokens[pos] if pos < len(tokens) else None

    def expect(sym: str) -> None:
        nonlocal pos
        tok = peek()
        if tok != ("S", sym):
            raise ValueError(f"Expected '{sym}'.")
        pos += 1

    def parse_expr() -> tuple:
        node = parse_term()
        while (tok := peek()) in (("S", "+"), ("S", "-")):
            pos_op = tok[1]
            _advance()
            node = ("bin", pos_op, node, parse_term())
        return node

    def _advance() -> tuple[str, str]:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_term() -> tuple:
        node = parse_unary()
        while (tok := peek()) in (("S", "*"), ("S", "/")):
            op = tok[1]
            _advance()
            node = ("bin", op, node, parse_unary())
        return node

    def parse_unary() -> tuple:
        if peek() == ("S", "-"):
            _advance()
            return ("neg", parse_unary())
        if peek() == ("S", "+"):
            _advance()
            return parse_unary()
        return parse_power()

    def parse_power() -> tuple:
        node = parse_primary()
        if peek() == ("S", "^"):
            _advance()
            return ("bin", "^", node, parse_unary())
        return node

    def parse_primary() -> tuple:
        tok = peek()
        if tok is None:
            raise ValueError("Formula is incomplete.")
        kind, text = tok
        if kind == "N":
            _advance()
            return ("num", float(text))
        if tok == ("S", "("):
            _advance()
            inner = parse_expr()
            expect(")")
            return inner
        if kind == "I":
            _advance()
            lower = text.lower()
            if lower == "obs":
                expect("(")
                id_tok = peek()
                if not id_tok or id_tok[0] != "N" or not id_tok[1].isdigit() or int(id_tok[1]) <= 0:
                    raise ValueError("obs() requires a positive integer observation id.")
                obs_id = int(id_tok[1])
                _advance()
                expect(")")
                return ("obs", obs_id)
            if lower in _FORMULA_FUNCS:
                lo, hi = _FORMULA_FUNCS[lower]
                expect("(")
                args = []
                if peek() != ("S", ")"):
                    args.append(parse_expr())
                    while peek() == ("S", ","):
                        _advance()
                        args.append(parse_expr())
                expect(")")
                if not (lo <= len(args) <= hi):
                    raise ValueError(f"{lower}() expects {lo}..{hi} arguments.")
                return ("call", lower, args)
            upper = text.upper()
            if upper in ("AGE", "AGE_MONTHS", "AGE_DAYS"):
                return ("var", upper)
            raise ValueError(f"Unknown variable or function '{text}'.")
        raise ValueError(f"Unexpected '{text}'.")

    ast = parse_expr()
    if pos < len(tokens):
        raise ValueError(f"Unexpected '{tokens[pos][1]}'.")

    def eval_node(node: tuple) -> float | None:
        tag = node[0]
        if tag == "num":
            return node[1]
        if tag == "obs":
            return obs.get(node[1])
        if tag == "var":
            return {"AGE": age_years, "AGE_MONTHS": age_months, "AGE_DAYS": age_days}.get(node[1])
        if tag == "neg":
            val = eval_node(node[1])
            return None if val is None else -val
        if tag == "bin":
            _, op, left, right = node
            a, b = eval_node(left), eval_node(right)
            if a is None or b is None:
                return None
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                return None if b == 0 else a / b
            if op == "^":
                return math.pow(a, b)
        if tag == "call":
            _, fn, arg_nodes = node
            vals = [eval_node(item) for item in arg_nodes]
            if any(v is None for v in vals):
                return None
            nums = [float(v) for v in vals if v is not None]
            if fn == "min":
                return min(nums)
            if fn == "max":
                return max(nums)
            if fn == "pow":
                return math.pow(nums[0], nums[1])
            if fn == "sqrt":
                return None if nums[0] < 0 else math.sqrt(nums[0])
            if fn == "abs":
                return abs(nums[0])
            if fn == "log":
                return None if nums[0] <= 0 else math.log10(nums[0])
            if fn == "ln":
                return None if nums[0] <= 0 else math.log(nums[0])
            if fn == "exp":
                return math.exp(nums[0])
            if fn == "round":
                return round_away_from_zero(nums[0], int(nums[1]) if len(nums) > 1 else 0)
        return None

    result = eval_node(ast)
    return result if result is not None and math.isfinite(result) else None
