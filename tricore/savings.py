# -*- coding: utf-8 -*-
"""儲蓄任務鏈（企劃書模組 1）：任務狀態機 + 分眾設定檔。

* 青年（YOUTH）：任務解鎖、徽章、進度即時回饋（遊戲化）。
* 熟齡（SENIOR）：大字提醒、扣款前提醒、簡化步驟、更長冷卻緩衝。

任務狀態機：

    LOCKED → ACTIVE → IN_PROGRESS → COMPLETED → BADGE_UNLOCKED

非法轉換會拋 :class:`InvalidTransition`，確保前端與後端共用同一套狀態契約。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# ---- 分眾設定檔（對應企劃書第 5 頁「分眾設定檔」）----
SEGMENT_PROFILES: Dict[str, Dict[str, Any]] = {
    "YOUTH": {
        "segment": "YOUTH",
        "label": "青年模式",
        "font_scale": 1.0,
        "cooldown_seconds": 3,
        "feedback_style": "badge",
        "show_big_text": False,
        "deduct_confirm": False,
        "greeting": "挑戰任務已解鎖，存下第一筆就有徽章！",
    },
    "SENIOR": {
        "segment": "SENIOR",
        "label": "熟齡模式",
        "font_scale": 1.35,
        "cooldown_seconds": 5,
        "feedback_style": "big_text_reminder",
        "show_big_text": True,
        "deduct_confirm": True,
        "greeting": "字體已放大，扣款前會再提醒您一次，請安心操作。",
    },
}

# 狀態機
STATES = ["LOCKED", "ACTIVE", "IN_PROGRESS", "COMPLETED", "BADGE_UNLOCKED"]
TRANSITIONS: Dict[str, set] = {
    "LOCKED": {"ACTIVE"},
    "ACTIVE": {"IN_PROGRESS"},
    "IN_PROGRESS": {"COMPLETED"},
    "COMPLETED": {"BADGE_UNLOCKED"},
    "BADGE_UNLOCKED": set(),
}

BADGES: Dict[str, str] = {
    "FIRST_DEPOSIT": "首次儲蓄徽章",
    "HALF_GOAL": "達成一半徽章",
    "GOAL_REACHED": "目標達成徽章",
    "STREAK_7": "連續 7 天徽章",
}


class InvalidTransition(Exception):
    """任務狀態機收到非法轉換。"""


class InvalidAmount(Exception):
    """存入或目標金額不合法。"""


@dataclass
class SavingsTask:
    task_id: str
    title: str
    goal_amount: float
    saved_amount: float = 0.0
    state: str = "LOCKED"
    deposits: List[Dict[str, Any]] = field(default_factory=list)
    badges: List[str] = field(default_factory=list)
    streak_days: int = 0

    @property
    def progress(self) -> float:
        if self.goal_amount <= 0:
            return 0.0
        return min(1.0, self.saved_amount / self.goal_amount)

    @property
    def progress_percent(self) -> int:
        return round(self.progress * 100)

    @property
    def remaining(self) -> float:
        return round(max(0.0, self.goal_amount - self.saved_amount), 2)

    @property
    def badge_names(self) -> List[str]:
        return [BADGES.get(b, b) for b in self.badges]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["progress"] = round(self.progress, 4)
        data["progress_percent"] = round(self.progress * 100)
        data["remaining"] = round(max(0.0, self.goal_amount - self.saved_amount), 2)
        data["badge_names"] = [BADGES.get(b, b) for b in self.badges]
        return data


def get_profile(segment: str) -> Dict[str, Any]:
    return SEGMENT_PROFILES.get(segment, SEGMENT_PROFILES["YOUTH"])


def create_task(task_id: str, title: str, goal_amount: float) -> SavingsTask:
    if goal_amount is None or float(goal_amount) <= 0:
        raise InvalidAmount("目標金額必須大於 0")
    return SavingsTask(task_id=task_id, title=title, goal_amount=float(goal_amount))


def _transition(task: SavingsTask, new_state: str) -> None:
    allowed = TRANSITIONS.get(task.state, set())
    if new_state not in allowed:
        raise InvalidTransition(
            f"任務「{task.title}」不可從 {task.state} 轉換到 {new_state}"
        )
    task.state = new_state


def start_task(task: SavingsTask) -> SavingsTask:
    if task.state == "LOCKED":
        _transition(task, "ACTIVE")
    return task


def _feedback(task: SavingsTask, segment: str) -> Dict[str, Any]:
    pct = round(task.progress * 100)
    if task.state in ("COMPLETED", "BADGE_UNLOCKED") or task.saved_amount >= task.goal_amount:
        if segment == "SENIOR":
            return {
                "tone": "big_text",
                "title": "恭喜您，已達成儲蓄目標！",
                "message": (
                    f"您已累積 {task.saved_amount:,.0f} 元，"
                    f"目標 {task.goal_amount:,.0f} 元，做得很好。"
                ),
                "badge": None,
            }
        return {
            "tone": "badge",
            "title": "任務完成！",
            "message": f"進度 100%，解鎖「{BADGES['GOAL_REACHED']}」",
            "badge": "GOAL_REACHED",
        }

    if segment == "SENIOR":
        return {
            "tone": "big_text",
            "title": f"目前進度 {pct}%",
            "message": (
                f"已存 {task.saved_amount:,.0f} 元，"
                f"距離目標還差 {max(0.0, task.goal_amount - task.saved_amount):,.0f} 元。"
            ),
            "badge": None,
        }
    return {
        "tone": "progress",
        "title": f"進度 {pct}%",
        "message": (
            f"再存 {max(0.0, task.goal_amount - task.saved_amount):,.0f} 元就達標，繼續加油！"
        ),
        "badge": task.badges[-1] if task.badges else None,
    }


def deposit(
    task: SavingsTask,
    amount: float,
    *,
    segment: str = "YOUTH",
    day: Optional[int] = None,
) -> tuple[SavingsTask, Dict[str, Any]]:
    """存入一筆金額並推進狀態機，回傳 (任務, 分眾回饋)。"""
    if amount is None or float(amount) <= 0:
        raise InvalidAmount("存入金額必須大於 0")

    # LOCKED → ACTIVE → IN_PROGRESS
    if task.state == "LOCKED":
        _transition(task, "ACTIVE")
    if task.state == "ACTIVE":
        _transition(task, "IN_PROGRESS")
    if task.state != "IN_PROGRESS":
        raise InvalidTransition(f"任務目前為 {task.state}，無法再存入款項")

    amount = float(amount)
    task.saved_amount += amount
    task.deposits.append({"amount": round(amount, 2), "day": day})

    if len(task.deposits) == 1 and "FIRST_DEPOSIT" not in task.badges:
        task.badges.append("FIRST_DEPOSIT")
    if task.progress >= 0.5 and "HALF_GOAL" not in task.badges:
        task.badges.append("HALF_GOAL")

    if task.saved_amount >= task.goal_amount:
        _transition(task, "COMPLETED")
        if "GOAL_REACHED" not in task.badges:
            task.badges.append("GOAL_REACHED")
        # 青年模式：完成後直接解鎖徽章；熟齡模式以大字祝賀呈現，不強制遊戲化
        if segment == "YOUTH":
            _transition(task, "BADGE_UNLOCKED")

    feedback = _feedback(task, segment)
    return task, feedback


def claim_badge(task: SavingsTask, badge_id: str) -> SavingsTask:
    """青年模式於 COMPLETED 狀態手動領取徽章。"""
    if task.state != "COMPLETED":
        raise InvalidTransition("需先完成任務（COMPLETED）才能領取徽章")
    if badge_id not in BADGES:
        raise KeyError(f"未知徽章：{badge_id}")
    if badge_id not in task.badges:
        task.badges.append(badge_id)
    _transition(task, "BADGE_UNLOCKED")
    return task
