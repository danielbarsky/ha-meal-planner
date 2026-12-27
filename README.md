# Meal Planner for Home Assistant

Picks a family meal from a Google Sheet, on request. The sheet lists your dishes
and who eats them; the integration combines them so everyone has something to eat.

It uses plain rules, not AI. The sheet stays private: it is read with a Google
service account that has view-only access, and only when you ask for a meal.

## The sheet

One row per dish. Column order does not matter, and Hebrew or English names work.

| Column | Hebrew header | English header | Values |
|---|---|---|---|
| Dish (required) | `מאכל` | `Dish` | any text |
| Category (required) | `קטגוריה` | `Category` | see below |
| Method | `אופן הכנה` | `Method` | any text |
| Time | `זמן הכנה` | `Time` | `קצר` / `בינוני` / `ארוך`, or `short` / `medium` / `long` |
| Difficulty | `רמת קושי` | `Difficulty` | `קל` / `בינוני` / `קשה`, or `easy` / `medium` / `hard` |
| Contains protein | `מכיל חלבון` | `Contains protein` | `1` for dishes such as pizza that should count as protein |
| One per person | the person's name | the person's name | `1` if they eat it, `0` if not (checkboxes work too) |

Any other column that holds only `1` and `0` is treated as a person, so adding
someone to the sheet is enough. Other columns are ignored.

Categories used: `חלבון` protein, `תוספת` side, `ירקות` vegetables, `סלט` salad,
`מאפה מלוח` savory pastry, `מאפה מתוק` sweet pastry, `מרק` soup. Dishes in any
other category are never picked.

## Google setup

1. In the [Google Cloud console](https://console.cloud.google.com/), enable the
   **Google Sheets API** in a project.
2. Create a service account. It needs no project roles.
3. Under **Keys**, create a JSON key and download it.
4. Share the sheet with the service account's email address as a **Viewer**.

The sheet must be a real Google Sheet, not an Excel file stored in Drive.

## Installation

1. In HACS, open **Custom repositories**, add this repository as an
   **Integration**, and download it.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration > Meal Planner**.
4. Paste the sheet link, upload the JSON key, and choose the tab.

To change the sheet, tab or key later, use **Reconfigure** on the integration.

## Using it

The device has a **Generate meal** button, a **Meal** sensor, and these defaults:

| Setting | Initial value |
|---|---|
| Sweet or savory | savory |
| Protein for everyone | on |
| Vegetable for everyone | off |
| Maximum preparation time | long (no limit) |
| Maximum difficulty | hard (no limit) |

The `meal_planner.generate` action can override any of them for a single run:

```yaml
action: meal_planner.generate
data:
  taste: sweet
  protein_for_everyone: false
response_variable: dinner
```

`dinner.meal` is the meal as text, `dinner.dishes` lists each dish with who eats
it, and `dinner.people` lists each person's dishes. The sensor has the same
details as attributes.

### How a meal is built

- **Savory:** a side, savory pastry or soup, with up to two proteins and usually
  one vegetable. A second protein is added only when one does not suit everyone.
- **Sweet:** a sweet dish, plus protein if the protein rule is on, or a second
  sweet dish if one does not suit everyone.
- Everyone always gets at least one dish that is not just a vegetable.
- Dishes from the last seven meals are less likely to come up again.
- If nothing fits, the error says which setting to relax.
- If Google cannot be reached, the last good copy of the sheet is used and
  `from_cached_sheet` is `true`.

## Privacy

The key, the sheet link and a cached copy of the dish list are stored in Home
Assistant's `.storage` folder, which is included in Home Assistant backups. They
are sent nowhere except to Google. Deleting the integration deletes them.

## Development

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-test.txt
.venv/bin/pytest
```

The tests use made-up people and dishes. Never commit a real sheet or key;
`.gitignore` blocks the usual file types.
