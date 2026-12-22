<div align="center">

# Easy Prep

### Drop in your messy files. Query them with SQL. Export clean data.

A free desktop app that turns a folder of CSV, Excel, JSON and Parquet files into one
database you can filter, edit, join and clean. No server, no setup, no uploads.

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyQt6](https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white)](https://www.riverbankcomputing.com/software/pyqt/)
[![DuckDB](https://img.shields.io/badge/Engine-DuckDB-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue)](LICENSE)

[**Get started**](#get-started) · [**See it work**](#see-it-work) · [**Write a plugin**](#turn-a-python-script-into-a-tool) · [**FAQ**](#faq)

<img width="100%" alt="Dropping a folder onto Easy Prep, choosing files, and filtering the orders table" src="docs/images/import.gif" />

</div>

## Why Easy Prep?

You have an Excel file from finance, a CSV from the CRM and a JSON export from who knows where.
You need one answer. Today that means VLOOKUPs that crawl, a throwaway script, or asking someone
for database access.

**With Easy Prep, you drop the folder in and start asking questions.**

- **It's quick.** A 10-million-row CSV (411 MB) opened in under 2 seconds on our development PC.
- **It's private.** Your data stays on your computer. No account, no telemetry, no cloud.
- **It's safe.** You work on copies. The app won't overwrite the files you import, even if you try to export over one.
- **It grows with you.** Start by clicking, move on to SQL, then add your own tools in Python.

## See it work

### Join files like they were always one database

Every file or Excel sheet becomes a table. Join a CSV to a spreadsheet, with suggestions for
your own tables and columns as you type. Results slide up under your query.

<img width="100%" alt="Writing a SQL join with autocomplete and running it" src="docs/images/sql.gif" />

### Turn a Python script into a tool

Write one small class. Easy Prep builds the form, runs your code and shows the result, so
teammates can use your script without ever seeing it.

<img width="100%" alt="Running a custom Mask Emails plugin from the Actions menu" src="docs/images/plugins.gif" />

This is the whole plugin from the recording. Save it as `apps/mask_emails.py` and restart the app:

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

Fields can be text, numbers, dates, sliders, dropdowns, checkboxes, files, folders and more.
The tools in [`apps/`](apps) are plugins too, so they make good examples to copy from.

> Plugins are ordinary Python and can do anything Python can. Only add ones you trust.

## Who is it for?

| You are... | Easy Prep gives you... |
| :--- | :--- |
| **A data or business analyst** | One place to combine, check and clean files, then hand over a tidy workbook |
| **Learning SQL** | A real database to practise on in minutes, using data you care about |
| **The team's Python person** | A way to share scripts as tools, without building an interface |
| **Working with confidential files** | Analysis that never leaves your computer |

## Everything in the box

**Bring data in**
- Open CSV, Excel, Parquet, JSON, text and DuckDB files, or drag and drop them
- Pick exactly which files and Excel sheets to load
- Keep several databases open at once, each with its own SQL query

**Explore and edit**
- Filter millions of rows with a condition such as `price > 10 AND city = 'Paris'`
- Sort columns, edit cells and rename columns, with undo and redo
- Right-click to change a column's type, or to drop columns and rows
- Browse tables, columns and types in the side panel

**Query**
- Full DuckDB SQL: joins, window functions, CTEs, pivots
- Several scripts side by side in tabs, loaded from and saved to `.sql` files
- A log of every run, with its time, duration and rows
- Autocomplete, syntax colours, find and replace, and `Ctrl+Enter` to run
- Long queries run in the background, so the window keeps responding

**Clean, without code**
- **Clean & Remove Duplicates:** tidy text, drop empty and repeated rows
- **Find & Replace:** across many columns, with regular expressions if you want them
- **Change Types & Rename:** fix dates and numbers stored as text
- **Group & Pivot:** totals, averages and pivot tables
- **Data Validation:** a quality report for every column

**Take it with you**
- Export to Excel, CSV, Parquet, JSON or text
- Export a whole database as **one Excel workbook with a sheet per table**, or one file per table
- Save your work as a `.duckdb` file, or print it

**Dark or light, your choice**

| Dark | Light |
| :---: | :---: |
| <img alt="Easy Prep in the dark theme" src="docs/images/dark.png" /> | <img alt="Easy Prep in the light theme" src="docs/images/light.png" /> |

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
2. **Double-click a table** on the left to look around, and type a condition in the filter bar.
3. Press **SQL** and start typing. `Ctrl+Space` shows suggestions, `Ctrl+Enter` runs the query.
4. Open **Actions** and try *Data Validation* to see how healthy your data is.
5. Press the **Export** icon and save the whole database as one Excel workbook.

## FAQ

**Does it change my original files?**
No. CSV, Excel, JSON, Parquet and text files are only read, and you work on a copy. The exception is a
`.duckdb` file: that's a database, so your edits are saved straight into it.

**Do I need to know SQL?**
No. Filtering, editing, cleaning, pivoting and exporting all work without it. A filter is a short condition like `price > 10`.

**How big can my files be?**
CSV, JSON, Parquet and text are read by DuckDB, and only the rows on screen are held in memory,
so millions of rows are fine. An Excel sheet shows its first 100 rows right away, and the rest is loaded when
you need it, such as for a query, a filter or an edit. That first load of a large sheet can take a while.

**Is my work saved when I close the app?**
Imported files open in a temporary database. Press the save icon above the database list to keep it as a `.duckdb` file.

**Is there an installer?**
Not yet. For now it runs from Python, as shown above.

## Help shape it

Easy Prep is young, and early feedback makes the biggest difference.

- **Found a bug or missing something?** [Open an issue](https://github.com/LukeShawket/easy-prep/issues). In the app, *Export > Logs and Errors* saves the details. It can include file names and queries, so check it before you post it.
- **Built a useful plugin?** Send a pull request and share it.
- **Like it?** A star helps other people find it.

To run the tests: `python -m unittest discover -s tests -t .`
To measure memory use: `python tools/profile_memory.py` (needs `pip install psutil`)

## License

[Apache 2.0](LICENSE). Free to use, at work too. Icons by [Lucide](https://lucide.dev) (ISC license).
