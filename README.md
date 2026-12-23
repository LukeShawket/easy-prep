<div align="center">

# Easy Prep

### Turn your Python scripts into tools your team can click.

Write one small Python class. Easy Prep gives it a form, your data, a results table and an export button.<br/>
Around it is a free desktop app for messy CSV, Excel, JSON and Parquet files, with full SQL built in.

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyQt6](https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white)](https://www.riverbankcomputing.com/software/pyqt/)
[![DuckDB](https://img.shields.io/badge/Engine-DuckDB-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue)](LICENSE)

[**Write a plugin**](#write-a-plugin) · [**Get started**](#get-started) · [**Everything else it does**](#everything-else-it-does) · [**FAQ**](#faq)

<img width="100%" alt="Running a custom Mask Emails plugin from the Actions menu" src="docs/images/plugins.gif" />

</div>

## Why Easy Prep?

You wrote a script that fixes the monthly export. It works, but only for you. Everyone else sends you
the file and waits, because running it means a terminal, a file path and a setting on line 12.

**With Easy Prep, that script becomes a button.** You write the part that matters, and the app does the rest:

| You write | Easy Prep takes care of |
| :--- | :--- |
| A list of the inputs you need | The form, with column pickers, sliders, dates and required fields |
| A function that takes a table and returns one | Opening CSV, Excel, JSON, Parquet and DuckDB files |
| | Showing the result, with filtering, sorting, editing and undo |
| | Exporting, printing and a log of every run |

No interface code, no framework to learn, and nothing to register. Drop a `.py` file in a folder and it's in the menu.

## Write a plugin

This is the whole plugin from the recording. Save it as `mask_emails.py`, open **Actions > Add Plugins...**, pick it with
**Add Plugin** and press **Apply**:

```python
class MaskEmails:
    b_name = "Mask Emails"
    title = "Mask Emails"
    description = "Hide email addresses before you share a table."
    input_schema = [
        {"id": "columns", "type": "multiselect", "label": "Email columns",
         "options": "columns", "required": True},
        {"id": "keep", "type": "slider", "label": "Letters to keep",
         "min": 0, "max": 4, "default": 1},
        {"id": "domain", "type": "checkbox", "label": "Keep the domain", "default": True},
    ]

    def start_app(self, df=None, db=None):
        df = df.copy()
        pattern = rf"^(.{{0,{self.inputs['keep']}}})[^@]*@(.*)$"
        masked = r"\1***@\2" if self.inputs["domain"] else r"\1***"
        for column in self.inputs["columns"]:
            df[column] = df[column].astype(str).str.replace(pattern, masked, regex=True)
        return df
```

**That's all of it.** Your plugin is now in the **Actions** menu. To share it, send a teammate
the file to add the same way. The app keeps its own copy in `apps/`, so add the file again after you change it.

The same window hides tools you don't need from the menu, and removes the ones you added.

### Use every table, not just the open one

`df` is the open table as a pandas DataFrame. `db` is a live [DuckDB](https://duckdb.org/) connection to
the whole database, so a plugin can check one file against another:

```python
class UnknownCustomers:
    b_name = "Find Unknown Customers"
    title = "Find Unknown Customers"
    description = "List the rows whose customer is not in the customers table."
    input_schema = [
        {"id": "column", "type": "select", "label": "Customer ID column",
         "options": "columns", "required": True},
    ]

    def start_app(self, df=None, db=None):
        known = db.sql("SELECT id FROM customers").df()["id"]
        return df[~df[self.inputs["column"]].isin(known)]
```

### What a form can have

| Field | `type` |
| :--- | :--- |
| Text | `text`, `textarea` |
| Numbers | `int`, `float`, `slider` |
| Choices | `select`, `radio`, `multiselect`, `checkbox` |
| Dates | `date`, `datetime` |
| Files | `file`, `folder` |

- `"options": "columns"` fills a list with the columns of the open table.
- `"required"`, `"default"`, `"help"`, `"min"` and `"max"` do what they say.
- `"visible_if": {"field": "other_id"}` shows a field only when it matters.
- What the user picks arrives in `self.inputs`, by `id`.

A plugin runs in the background, so the window keeps responding. That also means `start_app` must not
open windows of its own, for example with PyQt or `plt.show()`: return a DataFrame instead.

From 50,000 rows on, a plugin gets a process of its own, so that even heavy pandas work can't slow down the
window, and **Cancel** stops it at once. A plugin that uses `db` always runs inside the app, because DuckDB lets
only one process have a database open.

If a plugin fails, the error goes to the log and the app keeps running. A mistake in the form is reported when you add it, or when the app starts.

**Learn from working examples.** The tools that come with the app are plugins too. Start with
[`data_validation.py`](apps/data_validation.py), which is 50 lines, or [`clean_data.py`](apps/clean_data.py) for a longer form.

> Plugins are ordinary Python and can do anything Python can. Only add ones you trust.

## Everything else it does

Plugins need good data to work on, so the rest of the app gets it ready. Much of it needs no code at all.

### Join files like they were always one database

Every file or Excel sheet becomes a table. Join a CSV to a spreadsheet, with suggestions for
your own tables and columns as you type.

<img width="100%" alt="Writing a SQL join with autocomplete and running it" src="docs/images/sql.gif" />

- Full DuckDB SQL: joins, window functions, CTEs, pivots
- Several scripts side by side in tabs, loaded from and saved to `.sql` files
- A log of every run, with its time, duration and rows

### Open a whole folder at once

Drop it on the window and pick the files and Excel sheets you want.

<img width="100%" alt="Dropping a folder onto Easy Prep, choosing files, and filtering the orders table" src="docs/images/import.gif" />

- **Quick:** a 10-million-row CSV (411 MB) opened in under 2 seconds on our development PC
- **Safe:** you work on copies, and the app won't overwrite the files you import
- **Private:** no account, no telemetry, no cloud. The usage report on the Home page is counted on your
  own computer, in `.easyprep/usage.json` in your user folder. Delete that file to start over

### Bring in tables from a live database

Press the plug icon to connect to **PostgreSQL**, **MySQL** or **SQLite**, and pick up to 10 tables at a time from
any of its schemas. They are copied into your workspace.

- **Read-only, always:** Easy Prep can't change anything in the database you connect to
- Passwords go into your system's own password store, never into a file of the app
- The first connection of each kind downloads a DuckDB extension, which needs internet access once

### Keep tables apart with schemas

Everything you open goes into `main`, so you never have to think about schemas. If you want them, right-click the
database and choose **New Schema...**, then pick it when you save a result.

### Clean and edit without code

- Filter millions of rows with a condition such as `price > 10 AND city = 'Paris'`
- Edit cells, rename columns, change types, and drop rows or columns, with undo and redo
- Use the built-in tools: **Clean & Remove Duplicates**, **Find & Replace**, **Change Types & Rename**, **Group & Pivot**, **Data Validation** and **Split by Delimiter**

### Hand over the result

- Export to Excel, CSV, Parquet, JSON or text
- Right-click a single table to export just that one
- Export a whole database as **one Excel workbook with a sheet per table**
- Save your work as a `.duckdb` file, or print it

**Dark or light, your choice**

| Dark | Light |
| :---: | :---: |
| <img alt="Easy Prep in the dark theme" src="docs/images/dark.png" /> | <img alt="Easy Prep in the light theme" src="docs/images/light.png" /> |

## Who is it for?

| You are... | Easy Prep gives you... |
| :--- | :--- |
| **The team's Python person** | A way to hand over scripts as tools, without building an interface |
| **A data or business analyst** | One place to combine, check and clean files, and to automate what you repeat |
| **Learning SQL** | A real database to practise on in minutes, using data you care about |
| **Working with confidential files** | Analysis that stays on your computer |

## Get started

You need [Python 3.12 or newer](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads).

**Windows**

```powershell
git clone https://github.com/LukeShawket/easy-prep.git
cd easy-prep
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python main.py
```

**macOS and Linux**

```bash
git clone https://github.com/LukeShawket/easy-prep.git
cd easy-prep
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
venv/bin/python main.py
```

Then drop a file on the window. That's it.

> Easy Prep is developed and tested on Windows. Its building blocks also run on macOS and Linux,
> but we haven't tested it there yet. If you try it, [tell us how it went](https://github.com/LukeShawket/easy-prep/issues).

### Your first five minutes

1. **Drop in a folder** with a few data files and press **Import**.
2. Open **Actions** and run *Data Validation*. You've just used a plugin.
3. **Save the Mask Emails example** above as `apps/mask_emails.py` and restart. It's in the menu.
4. Change something in it, such as the label or the default, and restart to see the form follow.
5. Press the **Export** icon and save the result.

## FAQ

**Do I need to know Python?**
No. Filtering, editing, cleaning, pivoting and exporting work without it, and so do plugins that someone else wrote.
Python is only for making your own.

**Do my teammates need Python installed?**
For now, yes. There's no installer yet, so everyone sets the app up as shown above. After that, they only click.

**Can a plugin use other Python packages?**
Yes. Install them in the same `venv` as the app. Everyone who uses the plugin needs them too.

**Does a plugin change my table?**
What it returns opens as a new result next to your table, and you decide whether to save it. The exception is
a plugin that writes through `db`, which can change your tables directly.

**How big can my files be?**
Browsing, filtering and SQL handle millions of rows, because only the rows on screen are held in memory.
A query result, and the table a plugin works on, are held in memory whole, so very large ones need enough of it.
An Excel sheet shows its first 100 rows right away, and loads the rest when you need it.

**Does it change my original files?**
No. CSV, Excel, JSON, Parquet and text files are only read. The exception is a `.duckdb` file: that's a
database, so your edits are saved straight into it.

**Is my work saved when I close the app?**
Imported files open in a temporary database. Press the save icon above the database list to keep it as a `.duckdb` file.

## Help shape it

Easy Prep is young, and early feedback makes the biggest difference.

- **Built a useful plugin?** Send a pull request and share it.
- **Tired of a repetitive data task?** [Open an issue](https://github.com/LukeShawket/easy-prep/issues) and describe it. It may make a good plugin.
- **Found a bug?** [Report it](https://github.com/LukeShawket/easy-prep/issues). In the app, *Export > Logs and Errors* saves the details. It can include file names and queries, so check it before you post it.
- **Like it?** A star helps other people find it.

To run the tests: `python -m unittest discover -s tests -t .`
(those for PostgreSQL and MySQL need a server: see `tests/test_connections.py`)
To measure memory use: `python tools/profile_memory.py` (needs `pip install psutil`)

## License

[Apache 2.0](LICENSE). Free to use, at work too. Icons by [Lucide](https://lucide.dev) (ISC license).
