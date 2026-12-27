"""Sheet parsing and meal generation. Pure Python, no Home Assistant imports."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
import random
from typing import Any

PROTEIN = "protein"
SIDE = "side"
VEGETABLE = "vegetable"
PASTRY = "savory_pastry"
SOUP = "soup"
SWEET = "sweet"
OTHER = "other"

TASTES = ["savory", "sweet", "any"]
TIMES = ["short", "medium", "long"]
DIFFICULTIES = ["easy", "medium", "hard"]

_HEADER_SEARCH_ROWS = 10
_RECENT_WEIGHT = 0.1
_TWO_PROTEINS_WEIGHT = 0.5
_MAX_PROTEINS = 2
_MAX_VEGETABLES = 3

_COLUMNS = {
    "dish": {"מאכל", "מנה", "dish", "food", "meal name"},
    "category": {"קטגוריה", "category"},
    "method": {"אופן הכנה", "method", "preparation"},
    "time": {"זמן הכנה", "time", "prep time", "preparation time"},
    "difficulty": {"רמת קושי", "difficulty"},
    "has_protein": {"מכיל חלבון", "contains protein", "has protein"},
}
_ROLES = {
    "חלבון": PROTEIN,
    "protein": PROTEIN,
    "תוספת": SIDE,
    "side": SIDE,
    "ירקות": VEGETABLE,
    "סלט": VEGETABLE,
    "vegetable": VEGETABLE,
    "vegetables": VEGETABLE,
    "salad": VEGETABLE,
    "מאפה מלוח": PASTRY,
    "savory pastry": PASTRY,
    "savoury pastry": PASTRY,
    "מרק": SOUP,
    "soup": SOUP,
    "מאפה מתוק": SWEET,
    "sweet pastry": SWEET,
    "sweet": SWEET,
}
_TIME_VALUES = {
    "קצר": 0, "short": 0,
    "בינוני": 1, "medium": 1,
    "ארוך": 2, "long": 2,
}  # fmt: skip
_DIFFICULTY_VALUES = {
    "קל": 0, "easy": 0,
    "בינוני": 1, "medium": 1,
    "קשה": 2, "hard": 2,
}  # fmt: skip
_YES = {"1", "true", "yes", "y", "x", "v", "✓", "✔", "כן"}
_NO = {"", "0", "false", "no", "n", "לא"}


class SheetFormatError(Exception):
    """The sheet cannot be read as a dish list. `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NoMealError(Exception):
    """No meal fits. `blockers` are settings that would fix it if relaxed."""

    def __init__(self, blockers: list[str]) -> None:
        super().__init__(", ".join(blockers))
        self.blockers = blockers


@dataclass(frozen=True)
class Dish:
    """One row of the sheet."""

    name: str
    category: str
    role: str
    eaters: frozenset[str]
    has_protein: bool = False
    method: str = ""
    time: int | None = None
    difficulty: int | None = None


@dataclass(frozen=True)
class Menu:
    """The parsed sheet."""

    people: tuple[str, ...]
    dishes: tuple[Dish, ...]


@dataclass(frozen=True)
class Constraints:
    """What a meal must satisfy. The field defaults are the initial settings."""

    taste: str = "savory"
    protein_for_everyone: bool = True
    vegetable_for_everyone: bool = False
    max_time: str = "long"
    max_difficulty: str = "hard"


@dataclass(frozen=True)
class Meal:
    """A generated meal."""

    dishes: tuple[Dish, ...]
    people: tuple[str, ...] = field(default=())

    @property
    def names(self) -> list[str]:
        return [dish.name for dish in self.dishes]

    def as_dict(self) -> dict[str, Any]:
        return {
            "meal": " + ".join(self.names),
            "dishes": [
                {
                    "name": dish.name,
                    "category": dish.category,
                    "method": dish.method,
                    "eaten_by": [p for p in self.people if p in dish.eaters],
                }
                for dish in self.dishes
            ],
            "people": {
                person: [d.name for d in self.dishes if person in d.eaters]
                for person in self.people
            },
        }


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _key(value: Any) -> str:
    return _text(value).casefold()


def _find_header(rows: Sequence[Sequence[Any]]) -> tuple[int, dict[str, int]]:
    for index, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        columns: dict[str, int] = {}
        for position, cell in enumerate(row):
            for name, aliases in _COLUMNS.items():
                if _key(cell) in aliases:
                    columns.setdefault(name, position)
        if "dish" in columns and "category" in columns:
            return index, columns
    raise SheetFormatError("no_header")


def parse_menu(rows: Sequence[Sequence[Any]]) -> Menu:
    """Turn raw sheet rows into a menu.

    Any extra column holding only yes/no style values is treated as a person,
    so adding someone to the sheet needs no configuration.
    """
    header_index, columns = _find_header(rows)
    header = rows[header_index]

    def cell(row: Sequence[Any], position: int | None) -> Any:
        if position is None or position >= len(row):
            return None
        return row[position]

    body = [
        row for row in rows[header_index + 1 :] if _text(cell(row, columns["dish"]))
    ]
    if not body:
        raise SheetFormatError("no_dishes")

    people: dict[str, int] = {}
    for position, title in enumerate(header):
        name = _text(title)
        if not name or position in columns.values() or name in people:
            continue
        values = {_key(cell(row, position)) for row in body}
        if values <= _YES | _NO and values & _YES:
            people[name] = position
    if not people:
        raise SheetFormatError("no_people")

    dishes: dict[str, Dish] = {}
    for row in body:
        name = _text(cell(row, columns["dish"]))
        category = _text(cell(row, columns["category"]))
        role = _ROLES.get(category.casefold(), OTHER)
        eaters = frozenset(
            person for person, pos in people.items() if _key(cell(row, pos)) in _YES
        )
        if not eaters or name in dishes:
            continue
        dishes[name] = Dish(
            name=name,
            category=category,
            role=role,
            eaters=eaters,
            has_protein=role == PROTEIN
            or _key(cell(row, columns.get("has_protein"))) in _YES,
            method=_text(cell(row, columns.get("method"))),
            time=_TIME_VALUES.get(_key(cell(row, columns.get("time")))),
            difficulty=_DIFFICULTY_VALUES.get(
                _key(cell(row, columns.get("difficulty")))
            ),
        )
    if not any(dish.role != OTHER for dish in dishes.values()):
        raise SheetFormatError("no_dishes")
    return Menu(tuple(people), tuple(dishes.values()))


def _within(level: int | None, limit: int, top: int) -> bool:
    """A dish with no recorded level only passes when there is no limit."""
    return limit >= top if level is None else level <= limit


def _eaters(dishes: Iterable[Dish]) -> frozenset[str]:
    return frozenset().union(*(dish.eaters for dish in dishes))


def _weight(dishes: Iterable[Dish], recent: frozenset[str], people: int) -> float:
    """Favour dishes more people eat and that were not served recently."""
    weight = 1.0
    for dish in dishes:
        weight *= len(dish.eaters) / people
        if dish.name in recent:
            weight *= _RECENT_WEIGHT
    return weight


def _mains(
    pool: list[Dish], constraints: Constraints, everyone: frozenset[str]
) -> list[tuple[Dish, ...]]:
    """Every base (side, pastry, soup or sweet) with the fewest proteins it needs."""
    roles = {
        "savory": {SIDE, PASTRY, SOUP},
        "sweet": {SWEET},
        "any": {SIDE, PASTRY, SOUP, SWEET},
    }[constraints.taste]
    proteins = [dish for dish in pool if dish.role == PROTEIN]
    options: list[tuple[Dish, ...]] = []

    for base in (dish for dish in pool if dish.role in roles):

        def fits(chosen: tuple[Dish, ...], base: Dish = base) -> bool:
            meal = (*chosen, base)
            if base.role == SIDE and not any(dish.has_protein for dish in meal):
                return False  # a side dish alone is not a meal
            if _eaters(meal) != everyone:
                return False
            return (
                not constraints.protein_for_everyone
                or _eaters(d for d in meal if d.has_protein) == everyone
            )

        if fits(()):
            options.append((base,))
            continue
        if base.role == SWEET and not constraints.protein_for_everyone:
            # Fill the gaps with a second sweet dish rather than a schnitzel.
            options.extend(
                (dish, base)
                for dish in pool
                if dish.role == SWEET and dish.name < base.name and fits((dish,))
            )
            continue
        # Only combine proteins that do not already work alone, so nobody
        # cooks a second one for no reason.
        remaining = []
        for dish in proteins:
            if fits((dish,)):
                options.append((dish, base))
            else:
                remaining.append(dish)
        options.extend(
            (*pair, base)
            for pair in combinations(remaining, _MAX_PROTEINS)
            if fits(pair)
        )
    return options


def _vegetables(
    pool: list[Dish], constraints: Constraints, everyone: frozenset[str]
) -> list[tuple[Dish, ...]]:
    vegetables = [dish for dish in pool if dish.role == VEGETABLE]
    if not constraints.vegetable_for_everyone:
        return [(dish,) for dish in vegetables] or [()]
    for size in range(1, _MAX_VEGETABLES + 1):
        if found := [
            combo
            for combo in combinations(vegetables, size)
            if _eaters(combo) == everyone
        ]:
            return found
    return []


def _generate(
    menu: Menu, constraints: Constraints, recent: frozenset[str], rng: random.Random
) -> Meal | None:
    everyone = frozenset(menu.people)
    max_time = TIMES.index(constraints.max_time)
    max_difficulty = DIFFICULTIES.index(constraints.max_difficulty)
    pool = [
        dish
        for dish in menu.dishes
        if _within(dish.time, max_time, len(TIMES) - 1)
        and _within(dish.difficulty, max_difficulty, len(DIFFICULTIES) - 1)
    ]

    mains = _mains(pool, constraints, everyone)
    if not mains:
        return None

    def pick(options: list[tuple[Dish, ...]]) -> tuple[Dish, ...]:
        weights = [
            _weight(option, recent, len(everyone))
            * (
                _TWO_PROTEINS_WEIGHT
                if sum(dish.role == PROTEIN for dish in option) > 1
                else 1
            )
            for option in options
        ]
        return rng.choices(options, weights)[0]

    # Vegetables only accompany savory meals; the rule must still hold up
    # front, or "any" would fail or pass depending on the draw.
    vegetables = _vegetables(pool, constraints, everyone)
    if not vegetables:
        mains = [main for main in mains if main[-1].role == SWEET]
        if not mains:
            return None
    main = pick(mains)
    extra = () if main[-1].role == SWEET else pick(vegetables)
    return Meal((*main, *extra), menu.people)


def generate_meal(
    menu: Menu,
    constraints: Constraints,
    recent: Iterable[str] = (),
    rng: random.Random | None = None,
) -> Meal:
    """Pick a random meal that satisfies every constraint."""
    rng = rng or random.Random()
    recent = frozenset(recent)
    if meal := _generate(menu, constraints, recent, rng):
        return meal

    relaxed = {
        "taste": "any",
        "protein_for_everyone": False,
        "vegetable_for_everyone": False,
        "max_time": TIMES[-1],
        "max_difficulty": DIFFICULTIES[-1],
    }
    raise NoMealError(
        [
            name
            for name, value in relaxed.items()
            if getattr(constraints, name) != value
            and _generate(menu, replace(constraints, **{name: value}), recent, rng)
        ]
    )
