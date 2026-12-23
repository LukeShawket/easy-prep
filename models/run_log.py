from dataclasses import dataclass, field
from datetime import datetime

SUCCESS = "Success"
FAILED = "Failed"
CANCELLED = "Cancelled"


@dataclass(frozen=True)
class RunEntry:
    """One execution of a query or tool."""

    status: str
    seconds: float
    message: str
    rows: str = ""  # such as "120 checked" or "3 affected"
    time: datetime = field(default_factory=datetime.now)  # when it started

    @property
    def duration_text(self) -> str:
        if self.seconds < 1:
            return f"{self.seconds * 1000:,.0f} ms"
        if self.seconds < 60:
            return f"{self.seconds:.2f} s"
        minutes, seconds = divmod(round(self.seconds), 60)
        return f"{minutes} min {seconds} s"
