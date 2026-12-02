"""Email review list: messages from real people that the owner wants to look at personally
instead of having them deleted in a bulk cleanup.

    data/reports/email-review/<date>.md   readable list (sender, subject, date, Gmail link)
"""
from __future__ import annotations

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..settings import paths
from .common import now_local


class ReviewItem(BaseModel):
    sender: str = Field(description="Display name and address, e.g. 'Jane Doe <jane@x.com>'")
    subject: str
    date: str = Field(default="", description="Date as shown, e.g. 2025-03-14")
    message_id: str = ""
    link: str = Field(default="", description="Gmail web link from the search result, if any")


@tool
def save_email_review_list(items: list[ReviewItem], account: str = "personal", note: str = "") -> str:
    """Append emails from real people to today's review list for the owner (nothing is
    deleted). Call in batches; duplicates by message_id are skipped. Returns the file path."""
    folder = paths().reports / "email-review"
    folder.mkdir(parents=True, exist_ok=True)
    day = now_local().date().isoformat()
    path = folder / f"{day}.md"
    seen = set()
    if path.exists():
        seen = {line.rsplit("`", 2)[-2] for line in path.read_text(encoding="utf-8").splitlines()
                if line.startswith("|") and line.count("`") >= 2}
    else:
        path.write_text(f"# Emails to review — {day}\n\nFrom real people; kept out of the bulk cleanup. "
                        "Nothing here was deleted.\n\n| Date | From | Subject | Account | Link | id |\n"
                        "|---|---|---|---|---|---|\n", encoding="utf-8")
    added = 0
    with path.open("a", encoding="utf-8") as fh:
        if note:
            fh.write(f"\n> {note}\n\n")
        for it in items:
            if it.message_id and it.message_id in seen:
                continue
            clean = [x.replace("|", "/").replace("\n", " ").strip() for x in (it.date, it.sender, it.subject)]
            link = f"[open]({it.link})" if it.link else ""
            fh.write(f"| {clean[0]} | {clean[1]} | {clean[2]} | {account} | {link} | `{it.message_id}` |\n")
            seen.add(it.message_id)
            added += 1
    return f"added {added} to {path}"


TOOLS = [save_email_review_list]
