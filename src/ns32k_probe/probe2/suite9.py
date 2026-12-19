"""PROBE9's catalogue: timings that PROBE7 and CONFORM left open (QUESTIONS.md, items T11 to T18).

It is written as PROBE7's is. The `traps` group comes first, because a trap's handler must lie below
H'10000. Registers, unless a case says otherwise: R1 = 3, R2 = 5, R3 = buf1, R4 = 4, R5 = 0.
"""
from __future__ import annotations

import random

from ns32k_probe.probe2.model import FPU_LONG, FPU_SINGLE, Case, Group, Measure
from ns32k_probe.probe2.suite3 import lines, long_, single
from ns32k_probe.suite6 import raw, three

_cases: list[Case] = []
REGS = {1: 3, 2: 5, 3: "buf1", 4: 4}
SIZES = ("B", "W", "D")


class Rows:
    """A group's rows. `add` makes a case, aligned at 0 modulo 4 unless it says otherwise, and measures it."""

    def __init__(self, prefix: str, **empty):
        self.prefix = prefix
        self.items: list[Measure] = []
        self.add("empty", "", 0, baseline=None, title="the loop alone", **empty)

    def add(self, name: str, body: str, cycles: int = 20, *, registers: dict | None = None, f_words: dict | None = None,
            note: str = "", baseline: str | None = "empty", **kwargs) -> None:
        kwargs.setdefault("align", 0)
        kwargs.setdefault("title", body.replace("\n", "; "))
        full = None if baseline is None else f"{self.prefix}-{baseline}"
        case = Case(f"{self.prefix}-{name}", body, cycles, baseline=full, **kwargs)
        _cases.append(case)
        self.items.append(Measure(case.name, REGS | (registers or {}), f_words or {}, note))

    def again(self, name: str, *, registers: dict | None = None, f_words: dict | None = None, note: str = "") -> None:
        self.items.append(Measure(f"{self.prefix}-{name}", REGS | (registers or {}), f_words or {}, note))

    def group(self, title: str) -> Group:
        return Group(self.prefix, title, tuple(self.items))


# ---------------------------------------------------------------------------------------
# traps: T11 and T12. As in PROBE7, a kernel borrows Pandora's interrupt dispatch table. "One way" cases leave
# the handler with a branch in place of RETT, after putting SP0 and the S flag back. MOD stays the handler's
# module until the harness puts it back.

_traps = Rows("traps")
_TABLE = {"SVC": 5, "FLG": 7, "BPT": 8, "TRC": 9, "UND": 10}
_LEAVE = "ADJSPB -8\nBISPSRW H'200"


def _borrow(vector: str, more: str = "") -> str:
    return lines("MOVD 16, R0", "SPRD INTBASE, R1", "MOVD R1, {k}old", "ADDR {k}table, R2", "MOVSD",
                 f"ADDR {{k}}module, {{k}}table+{4 * _TABLE[vector]}", "ADDR {k}table, R6", "LPRD INTBASE, R6", more)


def _handler(code: str) -> str:
    return (f"{{k}}handler: {code}\n.align 4\n{{k}}module: .double 0, 0, {{k}}handler, 0\n"
            "{k}old: .double 0\n{k}table: .blkb 64")


_GIVE_BACK = "LPRD INTBASE, {k}old"
_traps.add("one", "", 0, unroll=1, baseline=None, title="the loop alone, one body a loop")
for _vector, _code in (("SVC", "SVC"), ("BPT", "BPT"), ("UND", ".byte H'9E, 0, 0")):
    _traps.add(f"{_vector.lower()}-both", _code, 150, unroll=1, baseline="one", setup=_borrow(_vector), teardown=_GIVE_BACK,
               data=_handler(f"ADDQD {3 if _vector == 'UND' else 1}, 0(SP)\nRETT 0"),
               title=f"Trap ({_vector}), with a handler of ADDQD, RETT 0")
    _traps.add(f"{_vector.lower()}-one-way", f"{_code}\n{{k}}n:", 100, unroll=1, baseline="one", setup=_borrow(_vector),
               teardown=_GIVE_BACK, data=_handler(f"{_LEAVE}\nBR {{k}}n"),
               title=f"Trap ({_vector}), left with ADJSPB -8, BISPSRW H'200, BR")
_traps.add("leave", "ADJSPB 8\n" + _LEAVE + "\nBR {k}n\n{k}n:", 60, unroll=1, baseline="one",
           title="ADJSPB 8, then the one-way handler's instructions")
_frame = "SPRD SP, R6\nSPRW PSR, R4\nASHD 16, R4\nSPRW MOD, R4"
_push = "MOVD R4, TOS\nADDR {k}n, TOS"
_traps.add("frame", _push + "\n{k}n: LPRD SP, R6", 60, unroll=1, baseline="one", setup=_frame,
           title="A trap's frame pushed, then LPRD SP, R6")
for _op in ("RETT 0", "RETI"):
    _traps.add(_op.split()[0].lower(), f"{_push}\n{_op}\n{{k}}n: LPRD SP, R6", 110, unroll=1, baseline="one", setup=_frame,
               title=f"The same, with {_op} to take the frame off")
_traps.add("nop", "NOP", 3)
_traps.add("nop-one", "NOP", 3, unroll=1, baseline="one")
for _unroll, _base in ((1, "one"), (8, "empty")):
    _traps.add(f"trace-{_unroll}", "NOP", 150, unroll=_unroll, baseline=_base, setup=_borrow("TRC", "BISPSRB 2"),
               teardown=lines("BICPSRB 2", _GIVE_BACK), data=_handler("RETT 0"),
               title=f"NOP, {_unroll} a loop, with the T flag set and a handler of RETT 0",
               note=f"ACBD is traced too: {_unroll + 1} traps a loop")
TRAPS = _traps.group("Traps, RETT and RETI, each on its own")

# ---------------------------------------------------------------------------------------
# tube: T13. One loop, with R1 at each kind of memory. Reading a status register changes nothing. Register
# 3 is the only one written: the BBC isn't using it then, and it already holds a byte after a reset.

_tube = Rows("tube")
RAM, ROM, LINKS, TUBE = "buf1", 0xF00000, 0xF90000, 0xFFFFF0
_PLACES = ((RAM, "RAM"), (ROM, "the ROM"), (LINKS, "the links"), (TUBE, "the Tube, status 1"),
           (TUBE + 4, "the Tube, status 2"), (TUBE + 8, "the Tube, status 3"), (0xFFFFFFF0, "the Tube, as H'FFFFFFF0"))


def _everywhere(name: str, body: str, cycles: int, places=_PLACES, offset: int = 0, count: int = 4, **kwargs) -> None:
    for n, (address, where) in enumerate(places):
        where = {1: f"{address}+{offset}" if isinstance(address, str) else address + offset & 0xFFFFFFFF, 4: count}, where
        if n == 0:
            _tube.add(name, body, cycles, registers=where[0], note=where[1], **kwargs)
        else:
            _tube.again(name, registers=where[0], note=where[1])


_everywhere("read", "MOVB 0(R1), R0", 15)
_everywhere("read-back", "MOVB -8(R1), R0", 15, offset=8)
_everywhere("read-word", "MOVW 0(R1), R0", 15, _PLACES[:4])
_everywhere("read-far", "MOVB 0:D(R1), R0", 20, _PLACES[:4])
_everywhere("compare", "CMPQB 0, 0(R1)", 15, _PLACES[:4])
_everywhere("test", "TBITB 6, 0(R1)", 30, _PLACES[:4])
_everywhere("spread", "MOVB 0(R1), R0\nMULD R2, R5", 100, _PLACES[:4], title="MOVB 0(R1), R0, then MULD R2, R5")
_everywhere("loop", "MOVD R4, R2\n{k}l: MOVB 0(R1), R0\nACBD -1, R2, {k}l", 35 * 64, _PLACES[:4], count=64, unroll=1, baseline=None,
            title="PROBE5's loop: MOVB 0(R1), R0, with ACBD, 64 passes")
_tube.add("write", "MOVB R0, 0(R1)", 15, registers={1: RAM}, note="RAM")
_tube.again("write", registers={1: TUBE + 10}, note="the Tube, data 3")
_tube.add("write-spread", "MOVB R0, 0(R1)\nMULD R2, R5", 100, registers={1: RAM}, note="RAM",
          title="MOVB R0, 0(R1), then MULD R2, R5")
_tube.again("write-spread", registers={1: TUBE + 10}, note="the Tube, data 3")
TUBE_ROWS = _tube.group("The same instructions on RAM, the ROM, the links and the Tube")

# ---------------------------------------------------------------------------------------
# check: T14. The bounds at every alignment, and numbers within, above and below.

_check = Rows("check")
for _size, _unit in (("B", 1), ("W", 2), ("D", 4)):
    for _offset in range(4):
        _where = f"+{_offset}" if _offset else ""
        for _j, (_number, _note) in enumerate(((50, "within"), (101, "above"), (9, "below"))):
            if _j == 0:
                _check.add(f"check{_size.lower()}-{_offset}", f"CHECK{_size} R0, 0(R6), R1", 45,
                           setup=f"ADDR buf1{_where}, R6\nMOV{_size} 100, 0(R6)\nMOV{_size} 10, {_unit}(R6)",
                           registers={1: _number}, note=_note, title=f"CHECK{_size}, the bounds at {_offset} modulo 4")
            else:
                _check.again(f"check{_size.lower()}-{_offset}", registers={1: _number}, note=_note)
CHECK = _check.group("CHECKi: does it read the lower bound of a number above the upper?")

# ---------------------------------------------------------------------------------------
# bits: T15. Bits in memory, in the first byte and beyond it, alone and with time to spare after each.

_bits = Rows("bits")
_bits.add("rotate", "ROTD R4, R5", 25, title="ROTD R4, R5 (baseline)")
_bits.add("multiply", "MULD R2, R5", 90, title="MULD R2, R5 (baseline)")
for _op in ("TBIT", "SBIT", "CBIT", "IBIT", "SBITI", "CBITI"):
    for _after, _base in (("", "empty"), ("\nROTD R4, R5", "rotate"), ("\nMULD R2, R5", "multiply")):
        _name = f"{_op.lower()}d" + ("" if _base == "empty" else f"-{_base}")
        _bits.add(_name, f"{_op}D R1, 0(R3){_after}", 40 if not _after else 110, baseline=_base, registers={1: 5}, note="bit 5")
        if not _after:
            _bits.again(_name, registers={1: 37}, note="bit 37")
            _bits.again(_name, registers={1: 37, 3: "buf1+1"}, note="bit 37, the base odd")
    _bits.add(f"{_op.lower()}d-fixed", f"{_op}D 5, 0(R3)", 40)
    _bits.add(f"{_op.lower()}b", f"{_op}B R1, 0(R3)", 40, registers={1: 5}, note="bit 5")
BITS = _bits.group("Testing, setting, clearing and inverting bits in memory")

# ---------------------------------------------------------------------------------------
# float: T16 and T17. The running sum starts at 1.5 x 2^20, so that its exponent never changes.

_float = Rows("float", fpu=FPU_SINGLE)
_sum = dict(fpu=FPU_SINGLE, f_words=single(f0=1.5 * 2**20, f1=1.0), setup="MOVF F0, 4(R3)\nMOVF F1, 8(R3)")
for _op in ("ADDF", "SUBF", "MULF", "MOVF"):
    for _form, _ops in (("rr", "F1, F0"), ("mr", "8(R3), F0"), ("rm", "F1, 4(R3)"), ("mm", "8(R3), 4(R3)")):
        _float.add(f"{_op.lower()}-{_form}", f"{_op} {_ops}", 75, **_sum)
_float.add("multiply", "MULD R2, R5", 90, fpu=FPU_SINGLE, title="MULD R2, R5 (baseline)")
for _op in ("ADDF", "MULF", "MOVF"):
    for _form, _ops in (("rr", "F1, F0"), ("rm", "F1, 4(R3)")):
        _float.add(f"{_op.lower()}-{_form}-spread", f"{_op} {_ops}\nMULD R2, R5", 165, baseline="multiply", **_sum)
_zero = {"0.0": 0.0, "-0.0": -0.0, "1.5": 1.5, "0.25": 0.25, "1.0": 1.0}
for _op in ("ROUND", "TRUNC", "FLOOR"):
    for _size in ("B", "D"):
        for _j, (_note, _value) in enumerate(_zero.items()):
            _operands = dict(f_words=single(f1=_value), note=f"of {_note}")
            if _j == 0:
                _float.add(f"{_op.lower()}f{_size.lower()}", f"{_op}F{_size} F1, R0", 60, fpu=FPU_SINGLE, **_operands)
            else:
                _float.again(f"{_op.lower()}f{_size.lower()}", **_operands)
_float.add("emptyl", "", 0, baseline=None, fpu=FPU_LONG, title="the loop alone, FPU loaded (long)")
for _op in ("ROUND", "TRUNC", "FLOOR"):
    for _j, (_note, _value) in enumerate(_zero.items()):
        _operands = dict(f_words=long_(f2=_value), note=f"of {_note}")
        if _j == 0:
            _float.add(f"{_op.lower()}ld", f"{_op}LD F2, R0", 60, baseline="emptyl", fpu=FPU_LONG, **_operands)
        else:
            _float.again(f"{_op.lower()}ld", **_operands)
FLOAT = _float.group("ADDF to memory, and conversions of zero")

# ---------------------------------------------------------------------------------------
# loops: T18. The guide's loop over an array at each alignment, and in pieces.

_loops = Rows("loops")
for _align in range(4):
    for _name, _body, _title in (
            ("sum", "MOVD R5, R2\n{k}l: ADDD -4(R1)[R2:D], R0\nACBD -1, R2, {k}l", "the guide's loop"),
            ("sum-nop", "MOVD R5, R2\n{k}l: ADDD -4(R1)[R2:D], R0\nNOP\nACBD -1, R2, {k}l", "the same with a NOP"),
            ("plain", "MOVD R5, R2\n{k}l: ADDD 0(R1), R0\nACBD -1, R2, {k}l", "the same with no index")):
        _loops.add(f"{_name}-{_align}", _body, 50 * 48, unroll=1, align=_align, baseline=None,
                   registers={1: "buf1", 5: 48}, title=f"{_title[0].upper()}{_title[1:]}, 48 passes, starting at {_align} modulo 4")
        if _name == "sum":
            _loops.again(f"{_name}-{_align}", registers={1: "buf1+1", 5: 48}, note="the array at an odd address")
_loops.add("index", "ADDD -4(R1)[R2:D], R0", 40, registers={1: "buf1", 2: 4})
_loops.add("acb", "MOVD R5, R2\n{k}l: ACBD -1, R2, {k}l", 20 * 48, unroll=1, baseline=None, registers={5: 48},
           title="ACBD alone, 48 passes")
LOOPS = _loops.group("The guide's loop over an array")

# ---------------------------------------------------------------------------------------
# others: T12's SETCFG, and the undefined length.

_others = Rows("others")
_others.add("setcfg", "SETCFG [F]", 20, title="SETCFG [F], which is how Pandora leaves CFG")
for _op, _name in ((0b1000, "MUL"), (0b1100, "QUO")):
    _others.add(f"{_name.lower()}-length", raw(three(0xCE, _op, 1, 0, 2), 3), 100, registers={0: 3},
                title=f"{_name}i R1, R0, with the undefined length 10")
    for _size in SIZES:
        _others.add(f"{_name.lower()}{_size.lower()}", f"{_name}{_size} R1, R0", 100, registers={0: 3}, title=f"{_name}{_size} R1, R0")
OTHERS = _others.group("SETCFG, and the undefined length 10")

# ---------------------------------------------------------------------------------------
# divide: T18. A fresh sample for the rule that PROBE7's gave: a radix-2 SRT divider.

_divide = Rows("divide", fpu=FPU_SINGLE)
_divide.add("set", "MOVF F2, F0", 30, baseline=None, fpu=FPU_SINGLE, f_words=single(f1=1.0, f2=1.0),
            title="MOVF F2, F0 (baseline)")
_random = random.Random(9)
for _n in range(24):
    _a, _b = _random.getrandbits(23), _random.getrandbits(23)
    _operands = dict(f_words={1: 0x3F800000 | _b, 2: 0x3F800000 | _a}, note=f"random: mantissas {_a:06X} / {_b:06X}")
    if _n == 0:
        _divide.add("divf", "MOVF F2, F0\nDIVF F1, F0", 120, baseline="set", fpu=FPU_SINGLE,
                    title="DIVF F1, F0, with F2 the dividend", **_operands)
    else:
        _divide.again("divf", **_operands)
DIVIDE = _divide.group("DIVF of a fresh random sample")

CASES = {c.name: c for c in _cases}
GROUPS = (TRAPS, TUBE_ROWS, CHECK, BITS, FLOAT, LOOPS, DIVIDE, OTHERS)
