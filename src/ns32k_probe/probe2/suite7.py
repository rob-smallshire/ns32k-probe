"""PROBE7's catalogue: the timings that PROBE2 to PROBE4 left out, collected while writing the
ns32000-guide site (QUESTIONS.md, items T1 to T10 and P1 to P25).

Most rows are one instruction, eight times a loop, aligned at 0 modulo 4. Where an instruction would
spoil its own operands, the body sets them again first, and the baseline times that alone. The
`traps` group comes first, because a trap's handler must lie below H'10000.

Registers, unless a case says otherwise: R1 = 3, R2 = 5, R3 = buf1, R4 = 4, R5 = 0.
"""
from __future__ import annotations

import random

from ns32k_probe.probe2.model import FPU_LONG, FPU_SINGLE, Case, Group, Measure, Sweep
from ns32k_probe.probe2.suite3 import lines, long_, single

_cases: list[Case] = []
REGS = {1: 3, 2: 5, 3: "buf1", 4: 4}
SIZES = ("B", "W", "D")


def case(name: str, body: str, cycles: int = 20, **kwargs) -> str:
    """Add a case, aligned at 0 modulo 4 unless it says otherwise, and return its name."""
    kwargs.setdefault("align", 0)
    kwargs.setdefault("title", body.replace("\n", "; "))
    _cases.append(Case(name, body, cycles, **kwargs))
    return name


class Rows:
    """A group's rows. `add` makes a case and measures it."""

    def __init__(self, prefix: str):
        self.prefix = prefix
        self.items: list[Measure | Sweep] = []
        self.add("empty", "", 0, baseline=None, title="the loop alone")

    def add(self, name: str, body: str, cycles: int = 20, *, registers: dict | None = None,
            f_words: dict | None = None, note: str = "", baseline: str | None = "empty", **kwargs) -> str:
        """`baseline` is the short name of a case in this group, or None."""
        full = None if baseline is None else f"{self.prefix}-{baseline}"
        name = case(f"{self.prefix}-{name}", body, cycles, baseline=full, **kwargs)
        self.items.append(Measure(name, REGS | (registers or {}), f_words or {}, note))
        return name

    def again(self, name: str, *, registers: dict | None = None, f_words: dict | None = None, note: str = "") -> None:
        """Measure a case of this group again, with other operands."""
        self.items.append(Measure(f"{self.prefix}-{name}", REGS | (registers or {}), f_words or {}, note))

    def group(self, title: str) -> Group:
        return Group(self.prefix, title, tuple(self.items))


# ---------------------------------------------------------------------------------------
# traps: T9. The kernel copies Pandora's interrupt dispatch table, points the entry for one trap at
# its own handler, and gives Pandora its table back afterwards. Interrupts are off meanwhile. The
# return address is that of the instruction that trapped, so the handler steps over it.

_traps = Rows("traps")
_TABLE = {"FLG": 7, "BPT": 8, "DVZ": 6, "UND": 10, "SVC": 5}


def _trap(name: str, vector: str, instruction: str, length: int, setup: str = "", title: str = "") -> None:
    _traps.add(
        name, instruction, 150, title=title or f"{instruction.replace(chr(10), '; ')}, and a handler of "
        f"ADDQD {length}, 0(SP); RETT 0",
        setup=lines("MOVD 16, R0", "SPRD INTBASE, R1", "MOVD R1, {k}old", "ADDR {k}table, R2", "MOVSD",
                    f"ADDR {{k}}module, {{k}}table+{4 * _TABLE[vector]}", "ADDR {k}table, R6", "LPRD INTBASE, R6",
                    "MOVD 100, R0", "MOVQD 0, R1", setup),
        teardown="LPRD INTBASE, {k}old",
        data=f"{{k}}handler: ADDQD {length}, 0(SP)\nRETT 0\n.align 4\n{{k}}module: .double 0, 0, {{k}}handler, 0\n"
             "{k}old: .double 0\n{k}table: .blkb 64")


_trap("svc", "SVC", "SVC", 1)
_trap("bpt", "BPT", "BPT", 1)
_trap("flag", "FLG", "FLAG", 1, "BISPSRB H'20")
_trap("dvz", "DVZ", "QUOD R1, R0", 3, title="QUOD R1, R0 by zero, and the handler")
_trap("dvz-deid", "DVZ", "DEID R1, R0", 3, title="DEID R1, R0 by zero, and the handler")
_trap("und", "UND", ".byte H'9E, 0, 0", 3, title="An undefined instruction (9E 00 00), and the handler")
_traps.add("step", "ADDQD 1, 0(R3)", 20, title="ADDQD 1, 0(R3): the handler's first instruction")
_traps.add("flag-clear", "FLAG", 10, setup="BICPSRB H'20", title="FLAG with F clear")
TRAPS = _traps.group("Traps, each with a short handler")

# ---------------------------------------------------------------------------------------
# calls: T8, P19 and P20. Pointers and tables lie near the start too.

_calls = Rows("calls")
_mod = "ADDR {k}mod1, R6\nLPRW MOD, R6"
_calls.add("cxpd", "CXPD {k}link", 60, setup="ADDR xmod, R6\nLPRW MOD, R6", title="CXPD to RXP 0 and back",
           data=".align 4\n{k}link: .word xmod, t_rxp")
_calls.add("cxp", "CXP EXT(0)", 60, setup=_mod, title="CXP to RXP 0 and back, through a second module",
           data=".align 4\n{k}mod1: .double buf1, {k}link, 0, 0\n{k}mod2: .double buf2, {k}link, 0, 0\n"
                "{k}link: .word {k}mod2, t_rxp")
_pointer = "ADDR t_ret, buf1\nLPRD SB, R3"
_calls.add("jsr-memory", "JSR 0(0(SB))", 45, setup=_pointer, title="JSR 0(0(SB)) to RET 0 and back")
_calls.add("jsr-absolute", "JSR @t_ret", 45, title="JSR @t_ret to RET 0 and back")
_calls.add("jsr-register", "JSR R6", 45, setup="ADDR t_ret, R6", title="JSR R6 to RET 0 and back")
_calls.add("jsr-index", "JSR 0(R6)[R5:B]", 45, setup="ADDR t_ret, R6", title="JSR 0(R6)[R5:B] to RET 0 and back")
_calls.add("ret-8", "ADJSPB 8\nBSR {k}r", 60, unroll=1, baseline=None, title="ADJSPB 8; BSR to RET 8 and back",
           data="{k}r: RET 8")
_calls.add("one", "", 0, unroll=1, baseline=None, title="the loop alone, one body a loop")
for _name, _body, _setup in (("jump-relative", "JUMP 0(R6)", "ADDR {k}n, R6"), ("jump-register", "JUMP R6", "ADDR {k}n, R6"),
                             ("jump-memory", "JUMP 0(0(SB))", "ADDR {k}n, buf1\nLPRD SB, R3"),
                             ("jump-absolute", "JUMP @{k}n", "")):
    _calls.add(_name, f"{_body}\n{{k}}n:", 20, unroll=1, baseline="one", setup=_setup,
               title=f"{_body.replace('{k}n', 'next')} to the next instruction")
for _size in ("B", "W", "D"):
    _calls.add(f"case{_size.lower()}-register", f"CASE{_size} R2", 20, registers={2: 2},
               title=f"CASE{_size} R2, to the next instruction")
_calls.add("casew-table", "{k}c: CASEW {k}t[R5:W]\n{k}n:", 25, unroll=1, baseline="one",
           title="CASEW table[R5:W], to the next instruction", data=".align 4\n{k}t: .word {k}n - {k}c")
_calls.add("cased-table", "{k}c: CASED {k}t[R5:D]\n{k}n:", 25, unroll=1, baseline="one",
           title="CASED table[R5:D], to the next instruction", data=".align 4\n{k}t: .double {k}n - {k}c")
CALLS = _calls.group("Calls and jumps in other modes, and tables for CASE")

# ---------------------------------------------------------------------------------------
# simple: T1 to T5, P13, P15 and P17.

_simple = Rows("simple")
for _op in ("ADD", "SUB", "ADDC", "SUBC", "AND", "OR", "XOR", "BIC", "CMP"):
    for _form, _ops in (("rr", "R1, R0"), ("mr", "4(R3), R0"), ("rm", "R1, 4(R3)"), ("mm", "4(R3), 8(R3)")):
        _simple.add(f"{_op.lower()}d-{_form}", f"{_op}D {_ops}", 25)
for _size in ("B", "W"):
    for _op in ("SUB", "CMP"):
        _simple.add(f"{_op.lower()}{_size.lower()}-rr", f"{_op}{_size} R1, R0", 5)
        _simple.add(f"{_op.lower()}{_size.lower()}-rm", f"{_op}{_size} R1, 4(R3)", 20)
for _op in ("ADDQ", "CMPQ", "MOVQ"):
    for _size in SIZES:
        _simple.add(f"{_op.lower()}{_size.lower()}-r", f"{_op}{_size} 1, R0", 5)
        _simple.add(f"{_op.lower()}{_size.lower()}-m", f"{_op}{_size} 1, 4(R3)", 20)
for _op in ("NEG", "ABS", "COM", "NOT"):
    for _form, _ops in (("rr", "R1, R0"), ("mr", "4(R3), R0"), ("rm", "R1, 4(R3)")):
        _simple.add(f"{_op.lower()}d-{_form}", f"{_op}D {_ops}", 20, setup="MOVD R1, 4(R3)")
        if _op in ("NEG", "ABS"):
            _simple.again(f"{_op.lower()}d-{_form}", registers={1: -3}, note="of -3")
for _size in ("B", "D"):
    for _form, _dest in (("r", "R0"), ("m", "4(R3)")):
        _simple.add(f"seq{_size.lower()}-{_form}", f"SEQ{_size} {_dest}", 15, setup="CMPQD 0, R5",
                    title=f"SEQ{_size} {_dest}: true")
        _simple.add(f"sne{_size.lower()}-{_form}", f"SNE{_size} {_dest}", 15, setup="CMPQD 0, R5",
                    title=f"SNE{_size} {_dest}: false")
for _op in ("MOVXBW", "MOVZBW", "MOVXBD", "MOVZBD", "MOVXWD", "MOVZWD"):
    for _form, _ops in (("rr", "R1, R0"), ("mr", "4(R3), R0"), ("rm", "R1, 4(R3)")):
        _simple.add(f"{_op.lower()}-{_form}", f"{_op} {_ops}", 15)
SIMPLE = _simple.group("Simple integer instructions, between registers and with memory")

# ---------------------------------------------------------------------------------------
# system: T6, T7's CVTP and CBITI, and T10.

_system = Rows("system")
for _reg, _size in (("FP", "D"), ("SP", "D"), ("SB", "D"), ("INTBASE", "D"), ("MOD", "W"), ("PSR", "W"), ("UPSR", "B")):
    _system.add(f"spr-{_reg.lower()}", f"SPR{_size} {_reg}, R0", 25)
    _system.add(f"spr-{_reg.lower()}-m", f"SPR{_size} {_reg}, 4(R3)", 30)
    _system.add(f"lpr-{_reg.lower()}", f"LPR{_size} {_reg}, R6", 25, setup=f"SPR{_size} {_reg}, R6")
    _system.add(f"lpr-{_reg.lower()}-m", f"LPR{_size} {_reg}, 4(R3)", 30, setup=f"SPR{_size} {_reg}, 4(R3)")
for _name, _ops in (("adjspb-i", "ADJSPB 0"), ("adjspd-r", "ADJSPD R5"), ("adjspd-m", "ADJSPD 4(R3)"),
                    ("bispsrb-i", "BISPSRB 1"), ("bicpsrb-i", "BICPSRB 1"), ("bispsrw-i", "BISPSRW 1"),
                    ("bicpsrw-i", "BICPSRW 1"), ("bispsrb-r", "BISPSRB R5"), ("bicpsrb-r", "BICPSRB R5"),
                    ("bispsrw-r", "BISPSRW R5"), ("bicpsrw-r", "BICPSRW R5")):
    _system.add(_name, _ops, 25, setup="MOVQD 0, 4(R3)")
for _name, _ops in (("r", "CVTP R1, 0(R3), R0"), ("absolute", "CVTP R1, @buf1, R0"), ("index", "CVTP R1, 0(R3)[R5:B], R0"),
                    ("m", "CVTP R1, 0(R3), 4(R3)")):
    _system.add(f"cvtp-{_name}", _ops, 25)
for _size in SIZES:
    _system.add(f"movsu{_size.lower()}", f"MOVSU{_size} 0(R3), 4(R3)", 45)
    _system.add(f"movus{_size.lower()}", f"MOVUS{_size} 0(R3), 4(R3)", 45)
    _system.add(f"mov{_size.lower()}-mm", f"MOV{_size} 0(R3), 4(R3)", 25, title=f"MOV{_size} 0(R3), 4(R3), to compare")
SYSTEM = _system.group("Processor registers, the PSR, CVTP and MOVSU")

# ---------------------------------------------------------------------------------------
# modes: P5 to P8 and P16.

_modes = Rows("modes")
_sp = "SPRD SP, R6"
_odd_sp = "SPRD SP, R6\nADDQD -5, R6\nLPRD SP, R6"
_modes.add("sp", "LPRD SP, R6", 25, setup=_sp, title="LPRD SP, R6 (baseline)")
for _size in SIZES:
    for _where, _setup in (("", _sp), ("-odd", _odd_sp)):
        _t = ", SP odd" if _where else ""
        _modes.add(f"push{_size.lower()}{_where}", f"MOV{_size} R1, TOS\nLPRD SP, R6", 40, baseline="sp", setup=_setup,
                   title=f"MOV{_size} R1, TOS{_t}")
        _modes.add(f"pop{_size.lower()}{_where}", f"MOV{_size} TOS, R0\nLPRD SP, R6", 40, baseline="sp", setup=_setup,
                   title=f"MOV{_size} TOS, R0{_t}")
# These three should leave SP alone, but if one didn't, SP would walk through the whole of memory.
# ADDD R1, TOS changes the top of the stack, which would otherwise be the harness's return address.
_modes.add("tos-rmw", "ADDD R1, TOS\nLPRD SP, R6", 50, baseline="sp", setup="ADJSPB 8\n" + _sp, title="ADDD R1, TOS")
_modes.add("tos-cmp", "CMPD R1, TOS\nLPRD SP, R6", 45, baseline="sp", setup=_sp, title="CMPD R1, TOS")
_modes.add("tos-add", "ADDD TOS, R0\nLPRD SP, R6", 45, baseline="sp", setup=_sp, title="ADDD TOS, R0")
_sb, _fp, _spb = "LPRD SB, R3", "LPRD FP, R3", "LPRD SP, R3"
_ptr = "ADDR buf1+16, buf1\nLPRD SB, R3"
_odd_ptr = "ADDR buf1+16, buf1+1\nLPRD SB, R3"
_ext = "ADDR xmod, R6\nLPRW MOD, R6"
for _name, _base, _setup in (
        ("register", "R3", ""), ("relative", "0(R3)", ""), ("absolute", "@buf1", ""), ("program", "buf1", ""),
        ("sb", "0(SB)", _sb), ("fp", "0(FP)", _fp), ("sp", "0(SP)", _spb), ("memory", "0(0(SB))", _ptr),
        ("external", "EXT(0)", _ext)):
    for _scale in ("B", "W", "D", "Q") if _name == "register" else ("B",):
        _modes.add(f"index-{_name}-{_scale.lower()}", f"MOVD {_base}[R4:{_scale}], R0", 35, setup=_setup)
    _modes.add(f"addr-{_name}", f"ADDR {_base}, R0", 20, setup=_setup)
_modes.add("index-tos-b", "MOVD TOS[R4:B], R0\nLPRD SP, R6", 60, baseline="sp", setup=_sp, title="MOVD TOS[R4:B], R0")
_modes.add("addr-tos", "ADDR TOS, R0\nLPRD SP, R6", 45, baseline="sp", setup=_sp, title="ADDR TOS, R0")
for _scale in ("B", "W", "D", "Q"):
    _modes.add(f"addr-index-{_scale.lower()}", f"ADDR 0(R3)[R4:{_scale}], R0", 25)
_modes.add("addr-index-register", "ADDR R3[R4:B], R0", 25)
_modes.add("addr-to-memory", "ADDR 0(R3), 4(R3)", 25)
for _name, _body, _setup, _title in (
        ("memory", "MOVD 0(0(SB)), R0", _ptr, ""),
        ("memory-odd", "MOVD 0(1(SB)), R0", _odd_ptr, " (an odd pointer)"),
        ("memory-odd-data", "MOVD 1(0(SB)), R0", _ptr, " (odd data)"),
        ("memory-w1", "MOVD 0(0:W(SB)), R0", _ptr, ""), ("memory-w2", "MOVD 0:W(0(SB)), R0", _ptr, ""),
        ("memory-ww", "MOVD 0:W(0:W(SB)), R0", _ptr, ""), ("memory-dd", "MOVD 0:D(0:D(SB)), R0", _ptr, ""),
        ("memory-dest", "MOVD R1, 4(0(SB))", _ptr, ""), ("external", "MOVD EXT(0)+0, R0", _ext, ""),
        ("external-dest", "MOVD R1, EXT(0)+4", _ext, ""),
        ("external-far", "MOVD EXT(0)+100, R0", _ext, "")):
    _modes.add(_name, _body, 35, setup=_setup, title=_body + _title)
_modes.add("external-odd-link", "MOVD EXT(0)+0, R0", 45, title="EXT(0)+0, with the link table at an odd address",
           setup="ADDR {k}mod, R6\nLPRW MOD, R6\nADDR buf1, {k}link+1",
           data=".align 4\n{k}mod: .double buf1, {k}link+1, 0, 0\n{k}link: .double 0, 0")
for _name, _dest, _setup in (("sb", "4(SB)", _sb), ("fp", "4(FP)", _fp), ("sp", "4(SP)", _spb), ("absolute", "@buf1+4", ""),
                             ("relative", "4(R3)", "")):
    _modes.add(f"store-{_name}", f"MOVD R1, {_dest}", 20, setup=_setup)
    _modes.add(f"add-{_name}", f"ADDD R1, {_dest}", 25, setup=_setup)
MODES = _modes.group("The stack top, scaled index on every base, and memory space modes")

# ---------------------------------------------------------------------------------------
# loops: P9 and P12.

_loops = Rows("loops")
for _size in SIZES:
    _s = _size.lower()
    _loops.add(f"set-r-{_s}", f"MOVQ{_size} 1, R0", 5, title=f"MOVQ{_size} 1, R0 (baseline)")
    _loops.add(f"set-m-{_s}", f"MOVQ{_size} 1, 4(R3)", 15, title=f"MOVQ{_size} 1, 4(R3) (baseline)")
    for _way, _start in (("taken", 1), ("not-taken", -1)):
        _loops.add(f"acb{_s}-r-{_way}", f"MOVQ{_size} {_start}, R0\nACB{_size} 1, R0, *+3", 25, baseline=f"set-r-{_s}",
                   title=f"ACB{_size} 1, R0, to the next instruction: {_way.replace('-', ' ')}")
        _loops.add(f"acb{_s}-m-{_way}", f"MOVQ{_size} {_start}, 4(R3)\nACB{_size} 1, 4(R3), *+4", 40,
                   baseline=f"set-m-{_s}",
                   title=f"ACB{_size} 1, 4(R3), to the next instruction: {_way.replace('-', ' ')}")
for _align in (0, 1):
    _name = f"sum-{_align}"
    for _count in (4, 16, 48):
        if _count == 4:
            _loops.add(_name, "MOVD R5, R2\n{k}l: ADDD -4(R1)[R2:D], R0\nACBD -1, R2, {k}l", 53 * 16, unroll=1,
                       align=_align, baseline=None, registers={1: "buf1", 5: _count}, note=f"{_count} elements",
                       title="The guide's loop over an array, at an " + ("odd" if _align else "even") + " address")
        else:
            _loops.again(_name, registers={1: "buf1", 5: _count}, note=f"{_count} elements")
LOOPS = _loops.group("ACB in every length and in memory, and the guide's loop over an array")

# ---------------------------------------------------------------------------------------
# frames: P21. SP and FP go back to where they were after every body.

_frames = Rows("frames")
_frames.add("sp", "LPRD SP, R6", 25, setup=_sp, title="LPRD SP, R6 (baseline)")
_frames.add("sp-fp", "LPRD SP, R6\nLPRD FP, R5", 50, setup=_sp, registers={5: "buf1"},
            title="LPRD SP, R6; LPRD FP, R5 (baseline)")
for _n, _list in enumerate(("[]", "[R0]", "[R0, R1]", "[R0, R1, R2, R3]")):
    _frames.add(f"save-{_n}", f"SAVE {_list}\nLPRD SP, R6", 90, baseline="sp", setup=_sp, title=f"SAVE {_list}")
    _frames.add(f"restore-{_n}", f"RESTORE {_list}\nLPRD SP, R6", 90, baseline="sp", setup=_sp,
                title=f"RESTORE {_list}")
    _frames.add(f"enter-{_n}", f"ENTER {_list}, 8\nLPRD SP, R6", 100, baseline="sp", setup=_sp,
                title=f"ENTER {_list}, 8")
    _frames.add(f"exit-{_n}", f"LPRD SP, R6\nLPRD FP, R5\nEXIT {_list}", 120, baseline="sp-fp", setup=_sp,
                registers={5: "buf1"}, title=f"EXIT {_list}")
FRAMES = _frames.group("SAVE, RESTORE, ENTER and EXIT, each alone")

# ---------------------------------------------------------------------------------------
# multiply: P2, P3 and P4.

_multiply = Rows("multiply")
_multiply.add("set-r", "MOVD R2, R0", 4, title="MOVD R2, R0 (baseline)")
_multiply.add("set-m", "MOVD R2, 4(R3)", 13, title="MOVD R2, 4(R3) (baseline)")
for _size in SIZES:
    _s = _size.lower()
    _multiply.add(f"mul{_s}-mm", f"MUL{_size} 4(R3), 8(R3)", 100, setup="MOVQD 1, 4(R3)\nMOVQD 1, 8(R3)")
    _multiply.add(f"mul{_s}-ir", f"MUL{_size} 1, R0", 90, registers={0: 1})
    for _op, _first in (("MEI", 3), ("DEI", 16)):
        _fill = f"MOVD {_first}, 0(R3)\nMOVQD 0, 8(R3)\nMOVQD 0, 12(R3)"
        _multiply.add(f"{_op.lower()}{_s}-rr", f"{_op}{_size} R1, R4", 120, registers={1: _first, 4: 0, 5: 0})
        _multiply.add(f"{_op.lower()}{_s}-mr", f"{_op}{_size} 0(R3), R4", 120, setup=_fill, registers={4: 0, 5: 0})
        _multiply.add(f"{_op.lower()}{_s}-rm", f"{_op}{_size} R1, 8(R3)", 120, setup=_fill, registers={1: _first})
        _multiply.add(f"{_op.lower()}{_s}-mm", f"{_op}{_size} 0(R3), 8(R3)", 130, setup=_fill)
for _op in ("QUO", "REM", "DIV", "MOD"):
    _regs = {1: 7, 2: 100}
    _multiply.add(f"{_op.lower()}d-rr", f"MOVD R2, R0\n{_op}D R1, R0", 130, baseline="set-r", registers=_regs)
    _multiply.add(f"{_op.lower()}d-mr", f"MOVD R2, R0\n{_op}D 0(R3), R0", 140, baseline="set-r", registers=_regs,
                  setup="MOVD R1, 0(R3)")
    _multiply.add(f"{_op.lower()}d-rm", f"MOVD R2, 4(R3)\n{_op}D R1, 4(R3)", 150, baseline="set-m", registers=_regs)
    _multiply.add(f"{_op.lower()}b-rm", f"MOVD R2, 4(R3)\n{_op}B R1, 4(R3)", 110, baseline="set-m", registers=_regs)
MULTIPLY = _multiply.group("Multiplying and dividing, with operands in memory")

# ---------------------------------------------------------------------------------------
# shifts: P14, and the times of B12's long counts.

_shifts = Rows("shifts")
for _size in SIZES:
    _shifts.add(f"ash{_size.lower()}-r", f"ASH{_size} R1, R0", 40, registers={0: 1, 1: 0})
    _bits = {"B": 8, "W": 16, "D": 32}[_size]
    for _count in dict.fromkeys((1, -1, _bits - 1, 1 - _bits, _bits, -_bits, _bits + 1, 32, 64, 127, -128)):
        _shifts.again(f"ash{_size.lower()}-r", registers={1: _count}, note=f"by {_count}")
for _op in ("LSH", "ROT"):
    _shifts.add(f"{_op.lower()}d-r", f"{_op}D R1, R0", 40, registers={0: 1, 1: 0})
    for _count in (1, 31, 32, 33, -32, 127, -128):
        _shifts.again(f"{_op.lower()}d-r", registers={1: _count}, note=f"by {_count}")
for _op, _size in (("ASH", "B"), ("ASH", "W"), ("ASH", "D"), ("LSH", "D"), ("ROT", "D")):
    _name = f"{_op.lower()}{_size.lower()}-m"
    _shifts.add(_name, f"{_op}{_size} R1, 4(R3)", 50, registers={1: 0}, note="by 0")
    for _count in (1, 5, -5):
        _shifts.again(_name, registers={1: _count}, note=f"by {_count}")
SHIFTS = _shifts.group("Shifts of memory, and by the operand's length or more")

# ---------------------------------------------------------------------------------------
# bits: P1, P10, P18 and P23, and T7's CBITI.

_bits = Rows("bits")
_bits.add("set", "MOVD R2, R0", 4, title="MOVD R2, R0 (baseline)")
for _size, _bases in (("D", (1 << 31, 1, 0)), ("B", (1 << 7, 1, 0))):
    _top = 31 if _size == "D" else 7
    _name = f"ffs{_size.lower()}"
    _starts = (0, 1, 2, 4, 5, 8, 16, 24, 31) if _size == "D" else (0, 1, 4, 7)
    for _k, _base in enumerate(_bases):
        for _j, _start in enumerate(_starts):
            _note = f"bit {_top} set" if _k == 0 else "bit 0 set" if _k == 1 else "no bit set"
            if _k == _j == 0:
                _bits.add(_name, f"MOVD R2, R0\nFFS{_size} R1, R0", 90, baseline="set", registers={1: _base, 2: _start},
                          note=f"{_note}, from {_start}", title=f"FFS{_size} R1, R0, starting at R2")
            else:
                _bits.again(_name, registers={1: _base, 2: _start}, note=f"{_note}, from {_start}")
_bits.add("ffsd-m", "MOVD R2, R0\nFFSD 4(R3), R0", 60, baseline="set", registers={2: 0}, setup="MOVQD 2, 4(R3)")
for _op in ("TBIT", "SBIT", "CBIT", "IBIT", "SBITI", "CBITI"):
    _bits.add(f"{_op.lower()}b-m", f"{_op}B R1, 0(R3)", 40)
    _bits.add(f"{_op.lower()}d-r", f"{_op}D R1, R0", 20)
for _op in ("SBIT", "IBIT", "CBITI"):
    _bits.add(f"{_op.lower()}d-m", f"{_op}D R1, 0(R3)", 40, registers={1: 100}, note="bit 100")
for _op in ("EXT", "INS"):
    for _form, _ops in (("r", "R1, R2, R0, 8"), ("m", "R1, 0(R3), R0, 8" if _op == "EXT" else "R1, R2, 0(R3), 8")):
        _name = f"{_op.lower()}d-{_form}"
        for _j, _offset in enumerate((0, 1, 7, 8, 9, 15, 16, 24)):
            if _j == 0:
                _bits.add(_name, f"{_op}D {_ops}", 70, registers={1: 0}, note="offset 0")
            else:
                _bits.again(_name, registers={1: _offset}, note=f"offset {_offset}")
for _offset, _length in ((0, 1), (0, 8), (7, 8), (0, 16), (7, 16), (0, 32)):
    _bits.add(f"extsd-m-{_offset}-{_length}", f"EXTSD 0(R3), R0, {_offset}, {_length}", 70)
    _bits.add(f"inssd-m-{_offset}-{_length}", f"INSSD R2, 0(R3), {_offset}, {_length}", 90)
_bounds = "MOVD H'0A64, 0(R3)\nMOVD 10, 8(R3)\nMOVD 100, 4(R3)\nMOVD 50, 16(R3)"
_bits.add("checkd-rm", "CHECKD R0, 4(R3), R1", 45, setup=_bounds, registers={1: 50})
_bits.add("checkd-mm", "CHECKD R0, 4(R3), 16(R3)", 50, setup=_bounds)
_bits.add("checkb-rm", "CHECKB R0, 0(R3), R1", 40, setup=_bounds, registers={1: 50})
_bits.add("checkw-rm", "CHECKW R0, 0(R3), R1", 40, setup="MOVW 100, 0(R3)\nMOVW 10, 2(R3)", registers={1: 50})
for _size in SIZES:
    _bits.add(f"index{_size.lower()}-rr", f"INDEX{_size} R0, R1, R2", 100)
    _bits.add(f"index{_size.lower()}-mm", f"INDEX{_size} R0, 4(R3), 8(R3)", 110, setup="MOVQD 3, 4(R3)\nMOVQD 5, 8(R3)")
_bits.add("bicpsr", "BICPSRB 1", 30, title="BICPSRB 1 (baseline)")
for _op in ("ADDP", "SUBP"):
    for _size in ("B", "D"):
        for _form, _ops in (("mr", "4(R3), R0"), ("rm", "R5, 4(R3)")):
            _bits.add(f"{_op.lower()}{_size.lower()}-{_form}", f"BICPSRB 1\n{_op}{_size} {_ops}", 70, baseline="bicpsr",
                      setup="MOVQD 0, 4(R3)")
BITS = _bits.group("Bits and bit fields in memory, FFS from other bits, CHECK, INDEX and decimal")

# ---------------------------------------------------------------------------------------
# strings: P22 and T7's CMPST and SKPST. Both strings are zero bytes, so they match throughout. With
# U, the match character is 1, which never appears; with W it is 0, which always does.

_strings = Rows("strings")
_AREA = ".align 4\n{k}a: .blkb 72\n{k}b: .blkb 72\n{k}t: .blkb 256"


def _string(name: str, op: str, counts: tuple[int, ...], *, match: int = 0, offset: int = 0, table: bool = False) -> None:
    plus = f"+{offset}" if offset else ""
    address = f"ADDR {{k}}a{plus}, R1\nADDR {{k}}b{plus}, R2" + ("\nADDR {k}t, R3" if table else "")
    registers = {4: match}
    title = op + (", odd addresses" if offset else "")
    base = "base-table" if table else "base"
    if f"{_strings.prefix}-{base}" not in {c.name for c in _cases}:
        _strings.add(base, lines("MOVD R5, R0", address), 45, data=_AREA, title="The string registers set" + (", with a table" if table else "") + " (baseline)")
    full = case(f"{_strings.prefix}-{name}", lines("MOVD R5, R0", address, op), 45 + 45 * max(counts) // 2,
                baseline=f"{_strings.prefix}-{base}", title=title, data=_AREA)
    _strings.items.append(Sweep(full, 5, counts, registers, note="count R5"))


_COUNTS = (0, 1, 2, 4, 16, 64)
for _size, _counts in (("B", _COUNTS), ("W", (1, 4, 16, 32)), ("D", (1, 4, 16))):
    for _op in ("MOVS", "CMPS", "SKPS"):
        _string(f"{_op.lower()}{_size.lower()}", f"{_op}{_size}", _counts)
        _string(f"{_op.lower()}{_size.lower()}-u", f"{_op}{_size} U", _counts, match=1)
        _string(f"{_op.lower()}{_size.lower()}-w", f"{_op}{_size} W", _counts, match=0)
for _size, _counts in (("W", (1, 16, 32)), ("D", (1, 4, 16))):
    for _op in ("MOVS", "CMPS"):
        _string(f"{_op.lower()}{_size.lower()}-odd", f"{_op}{_size}", _counts, offset=1)
for _op in ("MOVST", "CMPST", "SKPST"):
    _string(_op.lower(), _op, _COUNTS, table=True)
    _string(f"{_op.lower()}-u", f"{_op} U", (1, 4, 16, 64), table=True, match=1)
STRINGS = _strings.group("Strings: until and while, words and double words, odd addresses, and translated")

# ---------------------------------------------------------------------------------------
# float: P24 and P25.

_float = Rows("float")
_one = dict(fpu=FPU_SINGLE, f_words=single(f1=1.5, f2=2.25), setup="MOVF F1, 4(R3)")
_float.add("femptys", "", 0, baseline=None, fpu=FPU_SINGLE, title="the loop alone, FPU loaded")
_float.add("set-m", "MOVF F2, 4(R3)", 45, baseline="femptys", title="MOVF F2, 4(R3) (baseline)", **_one)
_float.add("set-r", "MOVF F2, F0", 30, baseline="femptys", title="MOVF F2, F0 (baseline)", **_one)
for _op, _cycles in (("ADD", 70), ("SUB", 80), ("MUL", 60), ("DIV", 90)):
    _float.add(f"{_op.lower()}f-rr", f"MOVF F2, F0\n{_op}F F1, F0", 30 + _cycles, baseline="set-r", **_one)
    _float.add(f"{_op.lower()}f-rm", f"MOVF F2, 4(R3)\n{_op}F F1, 4(R3)", 60 + _cycles, baseline="set-m", **_one)
    _float.add(f"{_op.lower()}f-mr", f"MOVF F2, F0\n{_op}F 4(R3), F0", 40 + _cycles, baseline="set-r", **_one)
    _float.add(f"{_op.lower()}f-mm", f"MOVF F2, 8(R3)\n{_op}F 4(R3), 8(R3)", 70 + _cycles, baseline="set-m", **_one)
_float.add("addf-again", "ADDF F1, 4(R3)", 100, baseline="femptys", fpu=FPU_SINGLE, f_words=single(f1=0.0, f2=2.25),
           setup="MOVF F2, 4(R3)", title="ADDF F1, 4(R3), adding zero, with nothing between")
_float.add("mulf-again", "MULF F1, 4(R3)", 90, baseline="femptys", fpu=FPU_SINGLE, f_words=single(f1=1.0, f2=2.25),
           setup="MOVF F2, 4(R3)", title="MULF F1, 4(R3), by one, with nothing between")
for _op in ("NEGF", "ABSF", "MOVF", "MOVFL"):
    for _form, _ops in (("rr", "F1, F0"), ("mr", "4(R3), F0"), ("rm", "F1, 8(R3)"), ("mm", "4(R3), 8(R3)")):
        _float.add(f"{_op.lower()}-{_form}", f"{_op} {_ops}", 45, baseline="femptys", **_one)
for _op in ("ROUNDFD", "TRUNCFD", "FLOORFD", "ROUNDFB", "ROUNDFW"):
    for _form, _ops in (("rr", "F1, R0"), ("mr", "4(R3), R0"), ("rm", "F1, 8(R3)")):
        _float.add(f"{_op.lower()}-{_form}", f"{_op} {_ops}", 75, baseline="femptys", **_one)
_float.add("lfsr-r", "LFSR R5", 35, baseline="femptys", fpu=FPU_SINGLE)
_float.add("lfsr-m", "LFSR 4(R3)", 40, baseline="femptys", fpu=FPU_SINGLE, setup="MOVQD 0, 4(R3)")
_float.add("sfsr-r", "SFSR R0", 35, baseline="femptys", fpu=FPU_SINGLE)
_float.add("sfsr-m", "SFSR 4(R3)", 40, baseline="femptys", fpu=FPU_SINGLE)
for _size in SIZES:
    for _f in ("F", "L"):
        for _form, _ops in (("rr", "R1, F0"), ("mr", "4(R3), F0"), ("rm", "R1, 8(R3)")):
            _float.add(f"mov{_size.lower()}{_f.lower()}-{_form}", f"MOV{_size}{_f} {_ops}", 70, baseline="femptys",
                       fpu=FPU_SINGLE, setup="MOVD R1, 4(R3)")
_two = dict(fpu=FPU_LONG, f_words=long_(f2=2.25, f4=1.5), setup="MOVL F4, 8(R3)")
_float.add("femptyl", "", 0, baseline=None, fpu=FPU_LONG, title="the loop alone, FPU loaded (long)")
_float.add("setl-m", "MOVL F2, 16(R3)", 55, baseline="femptyl", title="MOVL F2, 16(R3) (baseline)", **_two)
for _op, _cycles in (("ADD", 70), ("SUB", 80), ("MUL", 70), ("DIV", 125)):
    _float.add(f"{_op.lower()}l-rm", f"MOVL F2, 16(R3)\n{_op}L F4, 16(R3)", 90 + _cycles, baseline="setl-m", **_two)
for _op in ("NEGL", "ABSL", "MOVL", "MOVLF"):
    for _form, _ops in (("rr", "F4, F0"), ("mr", "8(R3), F0"), ("rm", "F4, 16(R3)")):
        _float.add(f"{_op.lower()}-{_form}", f"{_op} {_ops}", 50, baseline="femptyl", **_two)
for _form, _ops in (("rr", "F4, R0"), ("mr", "8(R3), R0"), ("rm", "F4, 16(R3)")):
    _float.add(f"roundld-{_form}", f"ROUNDLD {_ops}", 75, baseline="femptyl", **_two)
FLOAT = _float.group("Floating point with operands in memory")

# ---------------------------------------------------------------------------------------
# divide: P11. A grid of chosen mantissas, then random ones (always the same: the seed is fixed).

_divide = Rows("divide")
_divide.add("set", "MOVF F2, F0", 30, baseline=None, fpu=FPU_SINGLE, f_words=single(f1=1.0, f2=1.0),
            title="MOVF F2, F0 (baseline)")
_divide.add("setl", "MOVL F2, F0", 35, baseline=None, fpu=FPU_LONG, f_words=long_(f2=1.0, f4=1.0),
            title="MOVL F2, F0 (baseline)")
_MANTISSAS = (0x000000, 0x000001, 0x200000, 0x400000, 0x555555, 0x600000, 0x7FFFFF)
_DIVF = "MOVF F2, F0\nDIVF F1, F0"
_first = True
_random = random.Random(32081)
_pairs = [(a, b, "grid") for a in _MANTISSAS for b in _MANTISSAS]
_pairs += [(_random.getrandbits(23), _random.getrandbits(23), "random") for _ in range(48)]
for _a, _b, _kind in _pairs:
    _operands = dict(f_words={1: 0x3F800000 | _b, 2: 0x3F800000 | _a}, note=f"{_kind}: mantissas {_a:06X} / {_b:06X}")
    if _first:
        _divide.add("divf", _DIVF, 120, baseline="set", fpu=FPU_SINGLE, title="DIVF F1, F0, with F2 the dividend", **_operands)
        _first = False
    else:
        _divide.again("divf", **_operands)
_first = True
for _ in range(32):
    _a, _b = _random.getrandbits(52), _random.getrandbits(52)
    _operands = dict(f_words={2: _a & 0xFFFFFFFF, 3: 0x3FF00000 | _a >> 32, 4: _b & 0xFFFFFFFF, 5: 0x3FF00000 | _b >> 32},
                     note=f"random: mantissas {_a:013X} / {_b:013X}")
    if _first:
        _divide.add("divl", "MOVL F2, F0\nDIVL F4, F0", 155, baseline="setl", fpu=FPU_LONG,
                    title="DIVL F4, F0, with F2 the dividend", **_operands)
        _first = False
    else:
        _divide.again("divl", **_operands)
DIVIDE = _divide.group("DIVF and DIVL: which operands take six clocks longer?")

# ---------------------------------------------------------------------------------------

CASES = {c.name: c for c in _cases}
GROUPS = (TRAPS, CALLS, SIMPLE, SYSTEM, MODES, LOOPS, FRAMES, MULTIPLY, SHIFTS, BITS, STRINGS, FLOAT, DIVIDE)
