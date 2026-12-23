# What the Windows installer contains

Retlik's own source code is under the [Apache License 2.0](https://github.com/LukeShawket/retlik/blob/main/LICENSE).
The installer adds the packages below, unchanged. PyQt6 is under the GPL v3, so the installed
bundle as a whole is distributed under the terms of the GPL v3.

| Package | License | Source code |
| :--- | :--- | :--- |
| Python | PSF License | https://www.python.org/downloads/source/ |
| PyQt6, PyQt6-sip | GPL v3 | https://pypi.org/project/PyQt6/#files |
| Qt 6 | LGPL v3 | https://download.qt.io/official_releases/qt/ |
| DuckDB | MIT | https://github.com/duckdb/duckdb |
| pandas, NumPy | BSD 3-Clause | https://github.com/pandas-dev/pandas, https://github.com/numpy/numpy |
| Apache Arrow (pyarrow) | Apache 2.0 | https://github.com/apache/arrow |
| openpyxl, keyring | MIT | https://pypi.org/project/openpyxl/, https://pypi.org/project/keyring/ |
| xlrd | BSD | https://pypi.org/project/xlrd/ |
| Lucide icons | ISC | https://lucide.dev |
| Microsoft Visual C++ runtime | Microsoft redistributable | |

The exact versions, and the full license of every package, are in the
`python\Lib\site-packages\*.dist-info` folders of the installed app.
