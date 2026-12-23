# Changelog

Versions follow [Semantic Versioning](https://semver.org): while it starts with 0, anything may still change.
The number is `APP_VERSION` in `models/brand.py`.

## 0.1.0 - 2026-12-23

The first release of Retlik, formerly Easy Prep, and the first with a Windows installer.

**Download `Retlik-Setup-0.1.0.exe` below and run it.** For 64-bit Windows 10 (1809 or newer) and Windows 11.
You don't need Python or administrator rights.

> The installer isn't code-signed yet, so Windows SmartScreen may warn about an unknown publisher.
> The `.sha256` file is there to check your download.

- **Plugins:** one Python class that takes a DataFrame becomes a tool with a form, a result table and export
- **14 built-in tools:** join, stack, compare, validate, clean, fill, split, pivot, mask and more
- **Files:** CSV, Excel, JSON, Parquet, text and DuckDB, whole folders at once
- **SQL editor** on DuckDB, with autocomplete, tabs and a log of every run
- **Servers:** copy or use live tables of PostgreSQL, MySQL, MariaDB and SQLite. SQL Server, Oracle, Snowflake
  and ODBC databases need an extra driver, and haven't been tested against a real server yet
- **Private:** no account, no telemetry, no cloud

This is an early version. [Tell me what breaks or what is missing](https://github.com/LukeShawket/retlik/issues).

The bundle contains PyQt6 and is distributed under the GPL v3. Retlik's own source code is under Apache 2.0.
