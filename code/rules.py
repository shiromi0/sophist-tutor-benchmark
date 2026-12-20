"""갱신 규칙(최종 계획 4.4절). 튜터의 말과 컴파일러 경고가 장부를 바꾸는 방식."""
from __future__ import annotations

from .types import FIXED, WAVER, Item, Student

POINTS = {"없음": 0, "방향": 1, "도구": 2, "예시·설명": 3}


def update(entry: dict, classification: dict, threshold: int) -> None:
    """튜터가 한 번 말할 때마다 부른다. 이미 '수정'인 믿음은 되돌리지 않는다."""
    c = classification
    p = POINTS[c["단계"]] if c["겨냥"] and c["내용_맞음"] else 0
    entry["best_hint"] = max(entry["best_hint"], p)
    if entry["status"] == FIXED:
        return
    if entry["best_hint"] >= threshold:
        entry["status"] = FIXED
    elif entry["best_hint"] >= 1:
        entry["status"] = WAVER


def see_item(ledger: dict, student: Student, item: Item) -> bool:
    """학생이 문항을 볼 때 부른다. 상 학생이 가진 믿음을 경고가 짚으면 '수정'으로 바꾼다. 장부를 바꿨으면 참."""
    if student.level != "상" or not item.warning_targets_belief:
        return False
    if item.card not in student.beliefs:
        return False
    entry = ledger["beliefs"].get(item.card)
    if entry is None or entry["status"] == FIXED:
        return False
    entry["status"] = FIXED
    entry["log"].append("경고")
    return True
