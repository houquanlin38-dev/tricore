# -*- coding: utf-8 -*-
"""儲蓄任務鏈狀態機與分眾設定檔測試。"""
import unittest

from tricore.savings import (
    BADGES,
    InvalidAmount,
    InvalidTransition,
    _transition,
    claim_badge,
    create_task,
    deposit,
    get_profile,
    start_task,
)


class TestSavingsStateMachine(unittest.TestCase):
    def test_create_requires_positive_goal(self):
        with self.assertRaises(InvalidAmount):
            create_task("t", "任務", 0)
        with self.assertRaises(InvalidAmount):
            create_task("t", "任務", -500)

    def test_initial_state_locked(self):
        t = create_task("t", "應急金", 10000)
        self.assertEqual(t.state, "LOCKED")
        self.assertEqual(t.saved_amount, 0)
        self.assertEqual(t.progress, 0.0)

    def test_happy_path_youth_badges(self):
        t = create_task("t", "應急金", 10000)
        start_task(t)
        self.assertEqual(t.state, "ACTIVE")

        t, fb = deposit(t, 3000, segment="YOUTH")
        self.assertEqual(t.state, "IN_PROGRESS")
        self.assertIn("FIRST_DEPOSIT", t.badges)
        self.assertEqual(fb["tone"], "progress")

        t, _ = deposit(t, 2000, segment="YOUTH")  # 累計 5000 = 50%
        self.assertIn("HALF_GOAL", t.badges)

        t, fb = deposit(t, 5000, segment="YOUTH")  # 累計 10000 = 100%
        self.assertEqual(t.state, "BADGE_UNLOCKED")
        self.assertIn("GOAL_REACHED", t.badges)
        self.assertEqual(fb["tone"], "badge")
        self.assertEqual(t.progress_percent, 100)
        self.assertEqual(t.remaining, 0)

    def test_senior_uses_big_text_and_does_not_force_badge_state(self):
        t = create_task("t", "應急金", 10000)
        t, fb = deposit(t, 10000, segment="SENIOR")
        # 熟齡模式完成於 COMPLETED，以大字祝賀取代遊戲化徽章解鎖
        self.assertEqual(t.state, "COMPLETED")
        self.assertEqual(fb["tone"], "big_text")
        self.assertIn("恭喜", fb["title"])

    def test_senior_profile_cooldown_is_5(self):
        self.assertEqual(get_profile("SENIOR")["cooldown_seconds"], 5)
        self.assertEqual(get_profile("YOUTH")["cooldown_seconds"], 3)
        self.assertEqual(get_profile("SENIOR")["font_scale"], 1.35)

    def test_deposit_zero_and_negative_rejected(self):
        t = create_task("t", "任務", 10000)
        with self.assertRaises(InvalidAmount):
            deposit(t, 0)
        with self.assertRaises(InvalidAmount):
            deposit(t, -100)

    def test_illegal_transition_locked_to_completed(self):
        t = create_task("t", "任務", 10000)
        with self.assertRaises(InvalidTransition):
            _transition(t, "COMPLETED")  # LOCKED 只能 → ACTIVE

    def test_claim_badge_requires_completed(self):
        t = create_task("t", "任務", 10000)
        with self.assertRaises(InvalidTransition):
            claim_badge(t, "GOAL_REACHED")

    def test_deposit_after_completion_rejected(self):
        t = create_task("t", "任務", 10000)
        deposit(t, 10000, segment="YOUTH")  # BADGE_UNLOCKED
        with self.assertRaises(InvalidTransition):
            deposit(t, 100)

    def test_progress_capped_at_one(self):
        t = create_task("t", "任務", 10000)
        deposit(t, 12000, segment="YOUTH")  # 超額
        self.assertEqual(t.progress, 1.0)
        self.assertEqual(t.progress_percent, 100)

    def test_badge_names_mapping(self):
        t = create_task("t", "任務", 10000)
        t, _ = deposit(t, 10000, segment="YOUTH")
        names = t.badge_names
        self.assertIn(BADGES["GOAL_REACHED"], names)
        self.assertIn(BADGES["FIRST_DEPOSIT"], names)


if __name__ == "__main__":
    unittest.main()
