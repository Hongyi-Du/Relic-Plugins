/-- 试除法判素数，只用 Lean 核心库。 -/
def isPrime (p : Nat) : Bool :=
  Nat.ble 2 p && (List.range p).all (fun d => Nat.blt d 2 || p % d != 0)

/-- n 能写成两个素数之和。 -/
def goldbachHolds (n : Nat) : Bool :=
  (List.range (n + 1)).any (fun p => isPrime p && isPrime (n - p))

/-- 0 到 N 之间，每个不小于 4 的偶数都能写成两个素数之和。 -/
def checkUpTo (N : Nat) : Bool :=
  (List.range (N + 1)).all (fun n => Nat.blt n 4 || n % 2 == 1 || goldbachHolds n)

/-- 局部结果：4 和 6 满足（不是目标本身）。 -/
theorem four_and_six : goldbachHolds 4 = true ∧ goldbachHolds 6 = true := by decide
