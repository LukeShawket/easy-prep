def short_error(error: Exception) -> str:
    """What went wrong, without the copy of the query that DuckDB adds below it."""
    lines = []
    for line in str(error).splitlines():
        if line.startswith("LINE "):
            break
        if line.strip():
            lines.append(line.strip())
    return " ".join(lines) or type(error).__name__
