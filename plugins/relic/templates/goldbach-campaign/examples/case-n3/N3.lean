/-- 反例核查：N = 3 时，D(3) = (3 - 1) / (3 - 2) = 2，而声称的上界是 2·log 3 / log 3 + 1 = 3。
    整数化后就是：2 的平方不超过 3 不成立。 -/
theorem estimate_fails_at_3 : ¬ ((2 : Nat) ^ 2 ≤ 2 * 1 + 1) := by decide
