<div align="center">

<img width="96" alt="" src="assets/app-icon.png" />

# Retlik

### Query your files like a database.

A free desktop app for working with data. Open CSV, Excel, JSON and Parquet files as tables, clean them without code,<br/>
query them with SQL, and connect to your live databases. Add your own tools as plugins if you need more.

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyQt6](https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white)](https://www.riverbankcomputing.com/software/pyqt/)
[![DuckDB](https://img.shields.io/badge/Engine-DuckDB-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue)](LICENSE)

[**Website**](https://lukeshawket.github.io/retlik-site/) · [**What it does**](#what-it-does) · [**Get started**](#get-started) · [**Write a plugin**](#write-a-plugin) · [**FAQ**](#faq)

<img width="100%" alt="Retlik with two tables open, joined by a SQL query, and the result below" src="docs/images/light.png" />

</div>

## Why Retlik?

Your data is spread over a few spreadsheets, a folder of CSV exports and a database on a server. Retlik puts all of it
in one window, where every file, sheet and server table is a table you can browse, clean and join.

| You want to... | In Retlik |
| :--- | :--- |
| Look through a big file | Open it, then browse and filter millions of rows |
| Clean or compare tables | Use one of 14 built-in tools, without code |
| Combine files | Join them with a tool, or with SQL |
| Use data from a server | Connect to it, and copy its tables or use them live |
| Do something it can't do yet | Add a [plugin](#write-a-plugin), yours or someone else's |

**You don't need to know Python or SQL.** SQL is there when you want it, and Python is only for writing your own plugins.

## What it does

### Open a whole folder at once

Drop it on the window and pick the files and Excel sheets you want.

<img width="100%" alt="Dropping a folder onto Retlik, choosing files, and filtering the orders table" src="docs/images/import.gif" />

- **Quick:** a 10-million-row CSV (411 MB) opened in under 2 seconds on our development PC
- **Safe:** you work on copies, and the app won't overwrite the files you import
- **Private:** no account, no telemetry, no cloud. The usage report on the Home page is counted on your
  own computer, in `.easyprep/usage.json` in your user folder. Delete that file to start over

### Join files like they were always one database

Every file or Excel sheet becomes a table. Join a CSV to a spreadsheet, with suggestions for
your own tables and columns as you type.

<img width="100%" alt="Writing a SQL join with autocomplete and running it" src="docs/images/sql.gif" />

- Full DuckDB SQL: joins, window functions, CTEs, pivots
- Several scripts side by side in tabs, loaded from and saved to `.sql` files
- A log of every run, with its time, duration and rows

### Clean and edit without code

- Filter millions of rows with a condition such as `price > 10 AND city = 'Paris'`
- No header row, or not sure? The app asks when a file looks unusual, and **Header Row...** in the menu of a table
  fixes it any time. Columns without a name become `column_1`, `column_2` and so on
- Edit cells, rename columns, change types, and drop rows or columns, with undo and redo
- Use the built-in tools, right from the **Actions** tab:

| Tool | What it does |
| :--- | :--- |
| **Join Tables** | Look up matching rows in another table, like VLOOKUP but for whole tables. Also finds the rows without a match |
| **Stack Tables** | Put tables below each other, such as one file for every month |
| **Compare Tables** | List what was added, removed and changed since an older version |
| **Data Validation** | Report likely problems in every column, or list each cell that breaks your rules |
| **Clean & Remove Duplicates** | Trim text, fix capitals, drop empty and repeated rows |
| **Fill Empty Cells** | With a value, the cell above or below, or an average |
| **Split & Combine** | Split `x\|y\|z` into columns or rows, or combine columns into one |
| **Extract Date Parts** | Add the year, month, weekday and so on of a date |
| **Group & Pivot** and **Unpivot Columns** | Summarize groups, and turn columns into rows |
| **Keep Top Rows** | Such as the last order of every customer |
| **Mask Sensitive Data** | Hide names, emails and card numbers before you share |
| **Find & Replace**, **Change Types & Rename** | For the rest |

### Work with your database servers

Press the plug icon, or click a saved server in the panel or on the Home page. Pick tables from any schema, then choose:

- **Copy** them into your workspace, which is the default. The copies are yours to change.
- **Use them live**, up to 10 per server. They stay where they are, and you can browse them, run tools on them and
  join them with your own files: `SELECT * FROM orders JOIN shop_live.public.customers USING (id)`

| Server | What it needs |
| :--- | :--- |
| PostgreSQL, MySQL, MariaDB, SQLite, DuckDB | Nothing. The first connection of a kind may download a DuckDB extension |
| SQL Server, Oracle, Snowflake | A Python driver. The app shows the command that installs it |
| IBM Informix, other ODBC databases | `pyodbc`, and the ODBC driver of the database's maker |
| Anything else with a SQLAlchemy dialect | The package with that dialect |

- **Your permissions count:** if your account may write, SQL can change live tables, and **Copy to Server...** and **Save**
  can add new ones. If it may only read, the app says so and changes nothing
- Live tables of servers that need a driver are read whole each time you open or query them, so copy very large ones
- With **Remember credentials**, passwords go into your system's own password store, never into a file of the app

### Keep tables apart with schemas

Everything you open goes into `main`, so you never have to think about schemas. If you want them, right-click the
database and choose **New Schema...**, then pick it when you save a result.

### Hand over the result

- **Quick export:** one click saves the rows you see as a CSV file in Downloads. The settings can switch it to all rows
- Export to Excel, CSV, Parquet, JSON or text
- Right-click a single table to export just that one
- Export a whole database as **one Excel workbook with a sheet per table**
- Save your work as a `.duckdb` file, or print it

### Dark or light, your choice

<img width="100%" alt="Retlik in the dark theme" src="docs/images/dark.png" />

## Who is it for?

| You are... | Retlik gives you... |
| :--- | :--- |
| **A data or business analyst** | One place to combine, check and clean files, and to automate what you repeat |
| **Learning SQL** | A real database to practise on in minutes, using data you care about |
| **Working with confidential files** | Analysis that stays on your computer |
| **The team's Python person** | A way to hand over scripts as tools, without building an interface |

## Get started

### Windows installer

Download `Retlik-Setup-<version>.exe` from the [latest release](https://github.com/LukeShawket/retlik/releases/latest) and run it.
It brings its own Python, needs no administrator rights, and installs for your Windows account only.

The installer isn't code-signed yet, so Windows SmartScreen may warn about an unknown publisher. To check your download,
compare its SHA-256 with the `.sha256` file of the release: `Get-FileHash .\Retlik-Setup-<version>.exe`.

Uninstalling keeps the plugins you added, in `%LOCALAPPDATA%\Programs\Retlik\apps`, and your settings, in `.easyprep` in your user folder.

### From source

You need [Python 3.12 or newer](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads).

**Windows**

```powershell
git clone https://github.com/LukeShawket/retlik.git
cd retlik
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python main.py
```

**macOS and Linux**

```bash
git clone https://github.com/LukeShawket/retlik.git
cd retlik
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
venv/bin/python main.py
```

Then drop a file on the window. That's it.

> Retlik is developed and tested on Windows. Its building blocks also run on macOS and Linux,
> but we haven't tested it there yet. If you try it, [tell us how it went](https://github.com/LukeShawket/retlik/issues).

### Your first five minutes

1. **Drop in a folder** with a few data files and press **Import**.
2. Open the **Actions** tab and run *Data Validation*. It lists likely problems in every column.
3. Open the **SQL Editor** tab and try `SELECT * FROM ` with the name of one of your tables. No SQL? Filter the rows in **Data View** instead.
4. Go back to **Actions** and summarize a table with *Group & Pivot*.
5. Press the **Export** icon and save the result.

## Write a plugin

Plugins add your own tools to Retlik. Using one takes no code. Writing one takes a little Python: you write the part
that matters, and the app does the rest.

<img width="100%" alt="Running a custom Mask Emails plugin from the Actions menu" src="docs/images/plugins.gif" />

| You write | Retlik takes care of |
| :--- | :--- |
| A list of the inputs you need | The form, with column pickers, sliders, dates and required fields |
| A function that takes a table and returns one | Opening CSV, Excel, JSON, Parquet and DuckDB files |
| | Showing the result, with filtering, sorting and undo |
| | Exporting, printing and a log of every run |

No interface code, no framework to learn, and nothing to register. Drop a `.py` file in a folder and it's in the menu.

This is the whole plugin from the recording. Save it as `mask_emails.py`, open **Actions > Choose Tool > Add Plugins...**, pick it with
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

**That's all of it.** Your plugin is now in the **Actions** tab. To share it, send a teammate
the file to add the same way. The app keeps its own copy in `apps/`, so add the file again after you change it.

The same window hides tools you don't need from the menu, and removes the ones you added.

### Use every table, not just the open one

`df` is the open table as a pandas DataFrame. To work across tables, give a field `"options": "tables"`. The user
picks a database, a schema and a table: from the database that is open, **others that are open, and the live tables of
your servers**. `self.tables` has the picked ones as DataFrames, by name:

```python
class AddFromTable:
    b_name = "Add From Another Table"
    title = "Add From Another Table"
    description = "Look up matching rows in another table, and add its columns."
    input_schema = [
        {"id": "key", "type": "select", "label": "Match this column",
         "options": "columns", "required": True},
        {"id": "other", "type": "select", "label": "With the table",
         "options": "tables", "required": True},
        {"id": "other_key", "type": "select", "label": "On its column",
         "options": "columns", "table": "other", "required": True},
    ]

    def start_app(self, df=None, db=None):
        other = self.tables[self.inputs["other"]]
        return df.merge(other, how="left", left_on=self.inputs["key"],
                        right_on=self.inputs["other_key"], suffixes=("", "_other"))
```

`"table": "other"` makes a field list the columns of the table that was picked there. With the type `multiselect`,
the user can pick several tables, even from different databases, for example to stack them. The names are as short as
they can be: `orders`, `hr.people` for another schema, and `archive.main.orders` for another database.

If you prefer SQL, `db` is a live [DuckDB](https://duckdb.org/) connection to your own database, as in
`db.sql("SELECT id FROM customers").df()`. It doesn't reach servers or other databases, so use `self.tables` for those.

### What a form can have

| Field | `type` |
| :--- | :--- |
| Text | `text`, `textarea` |
| Numbers | `int`, `float`, `slider` |
| Choices | `select`, `radio`, `multiselect`, `checkbox` |
| Dates | `date`, `datetime` |
| Files | `file`, `folder` |

- `"options": "columns"` fills a list with the columns of the open table, or of the one picked in the field that `"table"` names.
- `"options": "tables"` fills a list with every table. The picked ones arrive in `self.tables`, by name.
- `"required"`, `"default"`, `"help"`, `"min"` and `"max"` do what they say.
- `"visible_if": {"field": "other_id"}` shows a field only when it matters.
- What the user picks arrives in `self.inputs`, by `id`.

A plugin runs in the background, so the window keeps responding. That also means `start_app` must not
open windows of its own, for example with PyQt or `plt.show()`: return a DataFrame instead.

From 50,000 rows on, counting every table it was given, a plugin gets a process of its own, so that even heavy pandas work can't slow down the
window, and **Cancel** stops it at once. A plugin that uses `db` always runs inside the app, because DuckDB lets
only one process have a database open.

If a plugin fails, the error goes to the log and the app keeps running. A mistake in the form is reported when you add it, or when the app starts.

**Learn from working examples.** The tools that come with the app are plugins too. Start with
[`top_rows.py`](apps/top_rows.py), which is short, or [`join_tables.py`](apps/join_tables.py) for one that uses other tables.

> Plugins are ordinary Python and can do anything Python can. Only add ones you trust.

## FAQ

**Do I need to know Python?**
No. Filtering, editing, cleaning, pivoting and exporting work without it, and so do plugins that someone else wrote.
Python is only for making your own.

**Do my teammates need Python installed?**
Not on Windows: the [installer](#windows-installer) brings everything. On macOS and Linux, for now, yes.

**Can a plugin use other Python packages?**
Yes. Install them in the same `venv` as the app, or for the installed app with
`& "$env:LOCALAPPDATA\Programs\Retlik\python\python.exe" -m pip install <package>`. Everyone who uses the plugin needs them too.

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

Retlik is young, and early feedback makes the biggest difference.

- **Built a useful plugin?** Send a pull request and share it.
- **Tired of a repetitive data task?** [Open an issue](https://github.com/LukeShawket/retlik/issues) and describe it. It may make a good plugin.
- **Found a bug?** [Report it](https://github.com/LukeShawket/retlik/issues). In the app, *Export > Logs and Errors* saves the details. It can include file names and queries, so check it before you post it.
- **Like it?** A star helps other people find it.

To run the tests: `python -m unittest discover -s tests -t .`
(those for PostgreSQL and MySQL need a server: see `tests/test_connections.py`)
SQL Server, Oracle, Snowflake and Informix are not covered by tests against a real server yet.
To measure memory use: `python tools/profile_memory.py` (needs `pip install psutil`)

## License

The source code of Retlik is under [Apache 2.0](LICENSE). Free to use, at work too. Icons by [Lucide](https://lucide.dev) (ISC license).

The Windows installer also contains Python, PyQt6 (GPL v3) and other packages, each under its own license.
Because of PyQt6, the installed bundle as a whole is distributed under the GPL v3. See [THIRD_PARTY.md](packaging/THIRD_PARTY.md).
