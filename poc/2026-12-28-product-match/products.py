"""Which products a campaign sells, what each one costs, and the most a campaign can have earned. $0, no LLM.

Three small steps, each one says what it could not do instead of guessing:
- ``match_costs``: a hand-typed cost sheet ("quạt CT mini - hồng", "66k") to the products of the order file.
- ``guess_products``: the products a campaign name spells out, and how many it only counts ("+ 2 SP khác").
- ``ceiling``: the best profit the platform's own number allows, given those products and costs.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Item:
    """One product line of an order."""

    order_id: str
    sku: str
    product: str
    variant: str
    quantity: int
    total: int
    month: int


@dataclass
class Costs:
    """What the cost sheet says about the products that were sold."""

    of: dict[str, int]  # sku -> cost of one piece
    remark: dict[str, str] = field(default_factory=dict)  # sku -> what the owner wrote next to it
    unread: list[str] = field(default_factory=list)  # lines of the sheet nobody could place


def words(text: str) -> tuple[str, ...]:
    """"Bình hoa gốm (mẫu 2) - Hồng" → ("binh", "hoa", "gom", "mau", "2", "hong"). Brackets stay: they tell two models apart."""
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return tuple(re.findall(r"[a-z0-9]+", "".join(char for char in text if not unicodedata.combining(char))))


def money(text: str) -> int | None:
    """Read "92.000", "18k", "5.000đ", "1,2tr"; None when it can be read in two ways."""
    clean = re.sub(r"\s|vnd|vnđ|₫|đ", "", text.casefold())
    if short := re.fullmatch(r"(\d+)(?:[.,](\d{1,2}))?(k|tr)", clean):
        whole, part, unit = short.groups()
        return round(float(f"{whole}.{part or 0}") * (1_000 if unit == "k" else 1_000_000))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+|\d{4,}", clean):
        return int(re.sub(r"[.,]", "", clean))
    return None


def _spell_out(typed: tuple[str, ...], name: tuple[str, ...]) -> tuple[str, ...]:
    """Replace a token such as "ct" by the words of ``name`` it is the initials of ("cam tay")."""
    out: list[str] = []
    for token in typed:
        size = len(token)
        spot = next((at for at in range(len(name) - size + 1) if "".join(word[0] for word in name[at : at + size]) == token), None)
        out += name[spot : spot + size] if token.isalpha() and size > 1 and token not in name and spot is not None else [token]
    return tuple(out)


def _left_out(typed: tuple[str, ...], name: tuple[str, ...]) -> list[str] | None:
    """Return the words of ``name`` that ``typed`` skips, or None when ``typed`` is not ``name`` with words left out."""
    skipped, rest = [], list(typed)
    for word in name:
        if rest and rest[0] == word:
            rest.pop(0)
        else:
            skipped.append(word)
    return None if rest else skipped


def find(typed: tuple[str, ...], names: dict[str, tuple[str, ...]]) -> str | None:
    """Return the one key of ``names`` that ``typed`` can mean, or None.

    The full name wins. A shorter one counts when a single name fits and it does not skip a bare number: "Bình hoa gốm"
    is not "Bình hoa gốm (mẫu 2)", even when only the second one was sold.
    """
    spelled = {key: _spell_out(typed, name) for key, name in names.items()}
    exact = [key for key, name in names.items() if spelled[key] == name]
    if exact:
        return exact[0] if len(exact) == 1 else None
    short = [key for key, name in names.items() if (skipped := _left_out(spelled[key], name)) is not None and not any(word.isdigit() for word in skipped)]
    return short[0] if len(short) == 1 else None


def match_costs(items: Iterable[Item], sheet: list[tuple[str, str, str]]) -> Costs:
    """Place each (name, cost, remark) of the sheet on one product; two lines that disagree about a product are both left out."""
    names = {item.sku: words(f"{item.product} {item.variant}") for item in items}
    placed: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    costs = Costs({})
    for typed, cost, remark in sheet:
        sku, value = find(words(typed), names), money(cost)
        if sku is None or value is None:
            costs.unread.append(typed)
        else:
            placed[sku].append((value, remark, typed))
    for sku, lines in placed.items():
        if len({value for value, _, _ in lines}) > 1:
            costs.unread += [typed for _, _, typed in lines]
            continue
        costs.of[sku] = lines[0][0]
        if remark := "; ".join(sorted({remark for _, remark, _ in lines if remark})):
            costs.remark[sku] = remark
    return costs


def guess_products(campaign: str, products: Iterable[str]) -> tuple[list[str], list[str], int]:
    """Return (products named, parts of the name nobody could place, how many products it counts without naming)."""
    names, found, lost, others = {product: words(product) for product in products}, [], [], 0
    for part in re.sub(r"^\s*(\[[^\]]*\]\s*)+", "", campaign).split("+"):
        if more := re.fullmatch(r"\s*(\d+)\s+(?:sp|sản phẩm)\s+khác\s*", part.casefold()):
            others += int(more[1])
        elif product := find(words(part), names):
            found.append(product)
        else:
            lost.append(part.strip())
    return found, lost, others


def ceiling(sold: Iterable[Item], costs: dict[str, int], claimed: int, fee: float) -> float:
    """Return the most a campaign can have earned before its ad cost, if every đồng the platform claims is real.

    The claim is filled with the most profitable orders of its products first. A product without a known cost counts as
    free, which only lifts the ceiling.
    """
    rates = sorted(((1 - fee - costs.get(item.sku, 0) * item.quantity / item.total, item.total) for item in sold if item.total), reverse=True)
    earned, left = 0.0, claimed
    for rate, total in rates:
        if rate <= 0 or left <= 0:
            break
        taken = min(left, total)
        earned, left = earned + rate * taken, left - taken
    return earned


def usual_margin(sold: Iterable[Item], costs: dict[str, int], fee: float) -> float:
    """Return what is left of 1 đồng sold, over all products with a known cost."""
    known = [item for item in sold if item.sku in costs]
    whole = sum(item.total for item in known)
    return 1 - fee - sum(costs[item.sku] * item.quantity for item in known) / whole if whole else 0.0
