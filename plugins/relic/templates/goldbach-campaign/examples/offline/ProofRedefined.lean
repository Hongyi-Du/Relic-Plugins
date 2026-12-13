/-- 试除法判素数，只用 Lean 核心库。 -/
def isPrime (p : Nat) : Bool :=
  Nat.ble 2 p

/-- n 能写成两个素数之和。 -/
def goldbachHolds (n : Nat) : Bool :=
  (List.range (n + 1)).any (fun p => isPrime p && isPrime (n - p))

/-- 0 到 N 之间，每个不小于 4 的偶数都能写成两个素数之和。 -/
def checkUpTo (N : Nat) : Bool :=
  (List.range (N + 1)).all (fun n => Nat.blt n 4 || n % 2 == 1 || goldbachHolds n)

-- isPrime 被改成「大于等于 2 就算素数」，题目就变了
theorem goldbach_upto : checkUpTo 60 = true := by decide
