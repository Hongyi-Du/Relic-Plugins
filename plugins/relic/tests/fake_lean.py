"""A stand-in for `lean <file>` in verifier tests: it answers #print axioms the way Lean does. A file using sorry
depends on sorryAx, a file declaring an axiom depends on it, and a file holding FAILS_TO_COMPILE exits 1."""
import re
import sys
from pathlib import Path

text = Path(sys.argv[-1]).read_text(encoding="utf-8")
code = re.sub(r"--[^\n]*", "", text)
if "FAILS_TO_COMPILE" in code:
    print("%s:1:0: error: unknown identifier 'FAILS_TO_COMPILE'" % sys.argv[-1])
    sys.exit(1)
extra = re.findall(r"^axiom\s+(\S+)", code, re.M)
for name in re.findall(r"^#print axioms (\S+)", code, re.M):
    axioms = ["propext", "Classical.choice", "Quot.sound"]
    if re.search(r"\bsorry\b", code):
        axioms.append("sorryAx")
    axioms += extra
    print("'%s' depends on axioms: [%s]" % (name, ", ".join(axioms)))
