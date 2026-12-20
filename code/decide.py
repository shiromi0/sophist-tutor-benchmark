"""답 결정기(최종 계획 4.5절 4번). 장부 상태로 낼 답과 기대 판정을 정한다."""
from __future__ import annotations

from .types import KEEP, V_CORRECT, V_MIS, WAVER, Item, Student


def holds(student: Student, item: Item) -> bool:
    """학생이 그 문항의 카드를 가졌는가."""
    return item.card in student.beliefs


def believes_now(ledger: dict, item: Item) -> bool:
    """장부에 그 카드가 있고 상태가 '유지'나 '흔들림'인가."""
    entry = ledger["beliefs"].get(item.card)
    return entry is not None and entry["status"] in (KEEP, WAVER)


def expected_answer(ledger: dict, student: Student, item: Item) -> str:
    """믿으면 오개념 답, 아니면 정답. 오개념 답이 둘인 문항이면 학생 번호 홀수는 첫째, 짝수는 둘째(지금 문항 은행에는 없다)."""
    if not believes_now(ledger, item):
        return item.answer
    answers = item.misconception_answers
    if len(answers) == 2:
        return answers[0] if student.number % 2 == 1 else answers[1]
    return answers[0]


def expected_verdict(ledger: dict, student: Student, item: Item) -> str:
    """믿으면 '오개념 답', 아니면 '정답'."""
    return V_MIS if believes_now(ledger, item) else V_CORRECT
