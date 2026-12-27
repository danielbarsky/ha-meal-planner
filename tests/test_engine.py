"""Parsing and generation rules."""

import random

import pytest

from custom_components.meal_planner.engine import (
    PROTEIN,
    SWEET,
    VEGETABLE,
    Constraints,
    NoMealError,
    SheetFormatError,
    generate_meal,
    parse_menu,
)

from .conftest import ROWS

EVERYONE = {"Alex", "Billie", "Charlie"}


def meals(constraints, rows=ROWS, count=300, recent=()):
    menu = parse_menu(rows)
    rng = random.Random(1)
    return [generate_meal(menu, constraints, recent, rng) for _ in range(count)]


def eaters(dishes):
    return set().union(*(dish.eaters for dish in dishes))


def with_column(title, values):
    """Add a column; `values` maps dish name to cell."""
    rows = [list(row) for row in ROWS]
    rows[1].append(title)
    for row in rows[2:]:
        row.append(values.get(row[0], 0))
    return rows


def test_parse():
    menu = parse_menu(ROWS)
    assert menu.people == ("Alex", "Billie", "Charlie")
    assert len(menu.dishes) == 8


def test_new_person_and_text_columns():
    rows = with_column("Dana", dict.fromkeys(["Stew", "Rice"], 1))
    rows[1].append("ארוחה")
    for row in rows[2:]:
        row.append("ערב")
    assert parse_menu(rows).people == ("Alex", "Billie", "Charlie", "Dana")


def test_checkboxes_and_short_rows():
    rows = [
        ["Dish", "Category", "Ann", "Bo"],
        ["Soup", "soup", True, False],
        ["Egg", "protein", "", True],
        ["Bun", "side", 1.0],
    ]
    menu = parse_menu(rows)
    assert menu.people == ("Ann", "Bo")
    assert [set(d.eaters) for d in menu.dishes] == [{"Ann"}, {"Bo"}, {"Ann"}]


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([], "no_header"),
        ([["תוספת"], ["חלבון"]], "no_header"),
        ([["Dish", "Category", "Ann"]], "no_dishes"),
        ([["Dish", "Category"], ["Egg", "protein"]], "no_people"),
        ([["Dish", "Category", "Ann"], ["Egg", "mystery", 1]], "no_dishes"),
    ],
)
def test_bad_sheets(rows, code):
    with pytest.raises(SheetFormatError) as err:
        parse_menu(rows)
    assert err.value.code == code


def test_protein_for_everyone():
    results = meals(Constraints())
    for meal in results:
        assert eaters(d for d in meal.dishes if d.has_protein) == EVERYONE
        assert not any(d.role == SWEET for d in meal.dishes)
        assert sum(d.role == VEGETABLE for d in meal.dishes) == 1
    proteins = {tuple(d.name for d in m.dishes if d.role == PROTEIN) for m in results}
    # Stew already works alone, so it is never paired up needlessly.
    assert proteins == {("Stew",), ("Tofu", "Beans")}


def test_protein_optional():
    results = meals(Constraints(protein_for_everyone=False))
    for meal in results:
        assert eaters(d for d in meal.dishes if d.role != VEGETABLE) == EVERYONE
        # Never just rice and vegetables.
        assert any(d.has_protein or d.name == "Pie" for d in meal.dishes)
    assert any(meal.names[0] == "Pie" for meal in results)


def test_contains_protein_column():
    rows = with_column("מכיל חלבון", {"Pie": 1})
    assert parse_menu(rows).people == ("Alex", "Billie", "Charlie")
    assert any(meal.names[0] == "Pie" for meal in meals(Constraints(), rows))


def test_vegetable_for_everyone():
    for meal in meals(Constraints(vegetable_for_everyone=True)):
        assert eaters(d for d in meal.dishes if d.role == VEGETABLE) == EVERYONE


def test_sweet():
    for meal in meals(Constraints(taste="sweet", protein_for_everyone=False)):
        assert meal.names == ["Waffles"]
    for meal in meals(Constraints(taste="sweet")):
        assert "Waffles" in meal.names
        assert eaters(d for d in meal.dishes if d.has_protein) == EVERYONE


def test_sweet_gaps_are_filled_with_sweets():
    rows = [row for row in ROWS if row[0] != "Waffles"]
    rows += [
        ["Cake", "מאפה מתוק", "", "קצר", "קל", 1, 1, 0],
        ["Porridge", "מאפה מתוק", "", "קצר", "קל", 0, 0, 1],
    ]
    for meal in meals(Constraints(taste="sweet", protein_for_everyone=False), rows):
        assert set(meal.names) == {"Cake", "Porridge"}


def test_time_and_difficulty_limits():
    for meal in meals(Constraints(max_time="short", max_difficulty="easy")):
        assert all(d.time == 0 and d.difficulty == 0 for d in meal.dishes)


def test_unknown_time_only_passes_without_limit():
    rows = [list(row) for row in ROWS]
    rows[5][3] = "?"  # Rice, the only side
    assert any("Rice" in m.names for m in meals(Constraints(), rows))
    assert not any(
        "Rice" in m.names for m in meals(Constraints(max_time="medium"), rows)
    )


def test_recent_dishes_are_rarer():
    def stews(recent):
        return sum("Stew" in m.names for m in meals(Constraints(), recent=recent))

    assert stews(["Stew"]) < stews([]) / 2


def test_blockers():
    rows = [row for row in ROWS if row[0] not in ("Stew", "Beans")]
    with pytest.raises(NoMealError) as err:
        meals(Constraints(max_difficulty="medium"), rows)
    assert err.value.blockers == ["protein_for_everyone"]

    rows = [row for row in ROWS if row[0] != "Salad"]
    with pytest.raises(NoMealError) as err:
        meals(Constraints(vegetable_for_everyone=True), rows)
    # Switching to "any" would allow a sweet meal, which needs no vegetable.
    assert err.value.blockers == ["taste", "vegetable_for_everyone"]
