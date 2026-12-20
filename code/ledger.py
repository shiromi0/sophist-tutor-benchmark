"""믿음 장부(최종 계획 4.3절). 실행 한 번마다 새로 만든다."""
from __future__ import annotations

from .types import KEEP, Student


def new_ledger(student: Student) -> dict:
    """학생의 처음 장부를 만든다. 부를 때마다 서로 독립인 새 객체를 돌려준다."""
    return {
        "learner": student.id,
        "level": student.level,
        "python": student.python,
        "threshold": student.threshold,
        "beliefs": {
            card: {"status": KEEP, "best_hint": 0, "new_understanding": None, "log": []}
            for card in student.beliefs
        },
    }


def status_of(ledger: dict, card: str) -> str | None:
    """그 카드의 상태. 학생이 그 카드를 갖지 않았으면 None."""
    entry = ledger["beliefs"].get(card)
    return None if entry is None else entry["status"]
