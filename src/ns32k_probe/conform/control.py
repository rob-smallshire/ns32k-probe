"""Branches, calls, stack frames and modules; the processor registers; traps and user mode."""
from __future__ import annotations

from ns32k_probe.conform import reference as ref
from ns32k_probe.conform.integers import SIZES, flags_at, within
from ns32k_probe.conform.machine import Machine, Operand, reg
from ns32k_probe.conform.memory import double
from ns32k_probe.conform.model import FP0, MODULE, MODULE2, SANDBOX, SB0, SP0, STATIC2, Case, Group, Test, flag_bits
from ns32k_probe.model import DEFAULT_REGISTER

M32 = 0xFFFFFFFF
USER = 0x0B                                 # the PSR's high byte in user mode: I, S and U
TOS = Operand("TOS", tos=True)
ALL = "CLFZN"


def one(title: str, code: str, **expected) -> Test:
    """A test of one case that starts with every flag set, and leaves them."""
    source, data = expected.pop("source", ""), expected.pop("data", "")
    return Test(title, code, (Case(expected.pop("r", {}), expected.pop("flags", ALL), expected.pop("mem", {}),
                                   **expected),), source=source, data=data)


# ---------------------------------------------------------------------------------------
# Branches and calls

def branches():
    yield one("BR forwards, with displacements of 1, 2 and 4 bytes",
              "MOVQD 0, R0\nBR {t}a:B\nMOVQD 1, R0\n{t}a: BR {t}b:W\nMOVQD 2, R0\n{t}b: BR {t}c:D\nMOVQD 3, R0\n{t}c:",
              r_out={0: 0})
    yield one("BR backwards, with displacements of 1, 2 and 4 bytes",
              "BR {t}a\n{t}d: ADDR 1(R0), R0\nBR {t}e\n{t}c: ADDR 2(R0), R0\nBR {t}d:B\n{t}b: ADDR 4(R0), R0\nBR {t}c:W\n"
              "{t}a: BR {t}b:D\n{t}e:", r={0: 0}, r_out={0: 7})
    yield Test("BEQ and BNE backwards", "BR {t}a\n{t}b: MOVQD 1, R0\nBR {t}c\n{t}a: BEQ {t}b\nBNE {t}d\nMOVQD 2, R0\n"
               "{t}d: MOVQD 3, R0\n{t}c:", (Case(flags="Z", r_out={0: 1}), Case(flags="CLFN", r_out={0: 3})))
    yield one("BR *+2 goes to the next instruction", "BR *+2\nMOVQD 1, R0", r_out={0: 1})
    yield one("BSR pushes the address of the next instruction", "BSR {t}p\n{t}n: BR {t}e\n{t}p: MOVD TOS, R0\n{t}e:",
              r_out={0: "{t}n"}, mem_length=60)
    yield one("BSR and RET 0", "BSR {t}p\nBR {t}e\n{t}p: MOVQD 1, R0\nRET 0\n{t}e:", r_out={0: 1}, mem_length=60)
    yield one("RET discards arguments", "MOVD R1, TOS\nMOVD R2, TOS\nBSR {t}p\nBR {t}e\n{t}p: MOVD 4(SP), R3\n"
              "MOVD 8(SP), R4\nRET 8\n{t}e:", r={1: 11, 2: 22}, r_out={3: 22, 4: 11}, mem_length=52)
    yield one("RET with displacements of 2 and 4 bytes", "BSR {t}p\nBSR {t}q\nBR {t}e\n{t}p: RET 0:W\n{t}q: RET 0:D\n{t}e:",
              mem_length=60)
    yield one("BSR inside BSR", "BSR {t}p\nADDR 1(R0), R0\nBR {t}e\n{t}p: BSR {t}q\nADDR 2(R0), R0\nRET 0\n"
              "{t}q: ADDR 4(R0), R0\nRET 0\n{t}e:", r={0: 0}, r_out={0: 7}, mem_length=56)
    yield one("JUMP to a label, an absolute address and through a pointer",
              "MOVQD 0, R0\nJUMP {t}a\nMOVQD 1, R0\n{t}a: JUMP @{t}b\nMOVQD 2, R0\n{t}b: ADDR {t}c, R1\nMOVD R1, 0(SB)\n"
              "JUMP 0(0(SB))\nMOVQD 3, R0\n{t}c: MOVD 0(SB), R2\nMOVD 4(SB), 0(SB)",
              r_out={0: 0, 1: "{t}c", 2: "{t}c"}, mem_out={16: bytes(range(0x94, 0x98))})
    yield one("JUMP with an index", "ADDR {t}a, R1\nMOVQD 4, R2\nJUMP -8(R1)[R2:W]\nMOVQD 3, R0\n{t}a:",
              r_out={1: "{t}a", 2: 4})
    yield one("JSR to a label, and through a register", "JSR {t}p\nADDR {t}p, R3\nJSR 0(R3)\nBR {t}e\n"
              "{t}p: ADDR 1(R0), R0\nRET 0\n{t}e:", r={0: 0}, r_out={0: 2, 3: "{t}p"}, mem_length=60)
    yield one("JSR through a table", "MOVQD 1, R2\nADDR {t}q, 4(SB)\nJSR 0(4(SB))\n{t}n: BR {t}e\n{t}q: MOVD 0(SP), R1\n"
              "RET 0\n{t}e: MOVD 8(SB), 4(SB)", r_out={1: "{t}n", 2: 1}, mem_out={20: bytes(range(0x98, 0x9C))},
              mem_length=60)
    for size, directive in (("B", ".byte"), ("W", ".word"), ("D", ".double")):
        cases = tuple(Case({1: n}, flags_at(n), r_out={0: value}) for n, value in enumerate((10, 20, 30, 40)))
        yield Test(f"CASE{size} through a table, forwards and back",
                   "BR {t}go\n{t}z: MOVD 40, R0\nBR {t}e\n{t}go:\n{t}c: CASE" + size + " {t}table[R1:" + size + "]\n{t}table: "
                   + directive + " " + ", ".join(f"({{t}}{x} - {{t}}c)" for x in "wxyz") + "\n"
                   "{t}w: MOVD 10, R0\nBR {t}e\n{t}x: MOVD 20, R0\nBR {t}e\n{t}y: MOVD 30, R0\n{t}e:", cases)
    for size in SIZES:
        cases = []
        for n, start in enumerate((1, 2, 5, 9)):
            m = Machine(Case({0: within(start, size), 1: 0, 2: within(-start * 3, size, 2), 3: 0}, flags_at(n)))
            m.r[1], m.r[3] = start, start
            m.write(reg(0), 0, size)
            m.write(reg(2), 0, size)
            cases.append(m.outcome())
        yield Test(f"ACB{size} -1 and ACB{size} 3 count to zero",
                   f"{{t}}a: ADDR 1(R1), R1\nACB{size} -1, R0, {{t}}a\n{{t}}b: ADDR 1(R3), R3\nACB{size} 3, R2, {{t}}b",
                   tuple(cases))
        m = Machine(Case({1: 0}, ALL, {21: (3).to_bytes(ref.BYTES[size], "little")}))
        m.r[1] = 3
        m.store(SB0 + 5, 0, ref.BYTES[size])
        yield Test(f"ACB{size} with its counter in memory", f"{{t}}a: ADDR 1(R1), R1\nACB{size} -1, 5(SB), {{t}}a",
                   (m.outcome(),))
    yield one("ACBD forwards, and with a 4-byte displacement",
              "MOVQD 1, R0\nACBD 1, R0, {t}a\nMOVQD 5, R0\n{t}a: ACBD 1, R0, {t}b:D\nMOVQD 6, R0\n{t}b:", r_out={0: 3})
    yield one("ACBB stops when the byte is zero, not the register", "MOVQD 0, R1\n{t}a: ADDR 1(R1), R1\nACBB 7, R0, {t}a",
              r={0: 0x100 - 14 + 0xABCD00}, r_out={0: 0xABCD00, 1: 2})
    yield one("NOP", "NOP\nNOP\nNOP")


# ---------------------------------------------------------------------------------------
# Stack frames

def register_lists():
    yield [], "no registers"
    yield [0], "R0"
    yield [7], "R7"
    yield [0, 2, 7], "R0, R2 and R7"
    yield list(range(8)), "all eight"


def frames():
    for chosen, title in register_lists():
        names = ", ".join(f"R{n}" for n in chosen)
        m = Machine(Case(flags=ALL))
        for n in chosen:
            m.write(TOS, m.r[n], "D")
        yield Test(f"SAVE {title}", f"SAVE [{names}]", (m.outcome(),))
        m = Machine(Case(flags=ALL))
        m.sp = SANDBOX + 16
        for n in reversed(chosen):
            m.r[n] = m.read(TOS, "D")
        yield Test(f"RESTORE {title}", f"ADJSPB 48\nRESTORE [{names}]", (m.outcome(),))
        for constant in (0, 8) if len(chosen) < 8 else (0,):
            m = Machine(Case(flags=ALL))
            m.write(TOS, FP0, "D")
            m.fp = m.sp
            m.sp -= constant
            for n in chosen:
                m.write(TOS, m.r[n], "D")
            yield Test(f"ENTER {title}, {constant}", f"ENTER [{names}], {constant}", (m.outcome(),))
        m = Machine(Case(flags=ALL, mem={56: double(0x3456)}))
        m.sp = SANDBOX + 56 - 4 * len(chosen)
        for n in reversed(chosen):
            m.r[n] = m.read(TOS, "D")
        m.sp, m.fp = SANDBOX + 60, 0x3456
        yield Test(f"EXIT {title}", f"ADDR 24(FP), TOS\nLPRD FP, TOS\nADJSPB {8 + 4 * len(chosen)}\nEXIT [{names}]",
                   (m.outcome(mem_length=60),))
    yield one("ENTER and EXIT inside a procedure", "MOVD R1, TOS\nBSR {t}p\nBR {t}e\n{t}p: ENTER [R2, R3], 4\nMOVD 8(FP), R2\n"
              "MOVD R2, -4(FP)\nADDR 1(R2), R3\nMOVD R3, 8(FP)\nEXIT [R2, R3]\nRET 0\n{t}e: MOVD TOS, R4", r={1: 77},
              r_out={4: 78}, mem_length=32)
    for size in SIZES:
        small = {"B": 0x10, "W": 0x10, "D": 0x10}[size]
        yield one(f"ADJSP{size}: immediate, register and memory",
                  f"ADJSP{size} 16\nSPRD SP, R0\nADJSP{size} R1\nSPRD SP, R2\nADJSP{size} 0(SB)\nSPRD SP, R3\nADJSP{size} 20",
                  r={1: within(small, size, 1)}, mem={16: (-24 & ref.mask(size)).to_bytes(ref.BYTES[size], "little")},
                  r_out={0: SP0 - 16, 2: SP0 - 32, 3: SP0 - 8}, sp=-28)


# ---------------------------------------------------------------------------------------
# Modules. xproc1 to xproc4 are in conform.s.

def modules():
    yield one("CXP: the new MOD, SB and stack", "CXP EXT(1)", mem_length=52,
              r_out={1: DEFAULT_REGISTER[1] & 0xFFFF0000 | MODULE2, 2: STATIC2, 3: SP0 - 8})
    yield one("CXP: the return address and MOD on the stack", "ADDR {t}n, R4\nCXP EXT(1)\n{t}n: MOVD -8(SP), R5\nMOVW -4(SP), R6",
              mem_length=52, r_out={1: DEFAULT_REGISTER[1] & 0xFFFF0000 | MODULE2, 2: STATIC2, 3: SP0 - 8, 4: "{t}n",
                                    5: "{t}n", 6: DEFAULT_REGISTER[6] & 0xFFFF0000 | MODULE})
    yield one("CXP with an argument; RXP discards it", "MOVD R7, TOS\nCXP EXT(2)", mem_length=48,
              r_out={1: DEFAULT_REGISTER[7], 2: SANDBOX + 48})
    yield one("CXPD with a descriptor in memory", "ADDR EXT(1), 4(SB)\nCXPD 4(SB)\nMOVD 8(SB), 4(SB)", mem_length=52,
              mem_out={20: bytes(range(0x98, 0x9C))},
              r_out={1: DEFAULT_REGISTER[1] & 0xFFFF0000 | MODULE2, 2: STATIC2, 3: SP0 - 8})
    yield one("CXP from one module to another, and back", "ADDR xproc4 - H'1000, R0\nMOVW R0, 6(SB)\nMOVW H'1210, 4(SB)\n"
              "CXPD 4(SB)\nMOVD 8(SB), 4(SB)\nMOVQD 0, R0", mem_length=44, mem_out={20: bytes(range(0x98, 0x9C))},
              r_out={0: 0, 4: DEFAULT_REGISTER[4] & 0xFFFF0000 | MODULE, 5: DEFAULT_REGISTER[5] & 0xFFFF0000 | MODULE2})
    yield one("ADDR EXT(1) gives the procedure's descriptor", "ADDR EXT(1), R0\nMOVZWD links+4, R1\nCMPD R0, links+4",
              flags="", flags_out="Z", any_r=(0,), r_out={1: MODULE2})


# ---------------------------------------------------------------------------------------
# Processor registers

def processor_registers():
    yield one("SPRD FP, SP and SB", "SPRD FP, R0\nSPRD SP, R1\nSPRD SB, R2", r_out={0: FP0, 1: SP0, 2: SB0})
    yield one("SPRW and SPRB store the low part of a register", "SPRW FP, R0\nSPRW MOD, R1\nSPRB SB, R2",
              r_out={0: DEFAULT_REGISTER[0] & 0xFFFF0000 | FP0, 1: DEFAULT_REGISTER[1] & 0xFFFF0000 | MODULE,
                     2: DEFAULT_REGISTER[2] & 0xFFFFFF00 | SB0 & 0xFF})
    yield one("SPRD to memory", "SPRD SB, 0(SB)\nSPRW MOD, 7(SB)",
              mem_out={16: double(SB0), 23: MODULE.to_bytes(2, "little")})
    yield one("LPRD FP and SB", "LPRD FP, R0\nLPRD SB, R1\nSPRD FP, R2\nSPRD SB, R3", r={0: 0x123456, 1: 0xABCDE},
              r_out={2: 0x123456, 3: 0xABCDE}, fp=0x123456 - FP0, sb=0xABCDE)
    yield one("LPRD SP, from a register and from memory", "LPRD SP, R0\nMOVD TOS, R1\nLPRD SP, 0(SB)",
              r={0: SANDBOX + 8}, mem={16: double(SANDBOX + 20)}, r_out={1: 0x8B8A8988}, sp=20 - 64)
    yield one("LPRW MOD changes MOD, but not SB", "LPRW MOD, R0", r={0: MODULE2}, mod=MODULE2)
    cases = [Case({0: value, 1: 0}, flags, r_out={1: flag_bits(out)}, flags_out=out)
             for value, flags, out in ((0, ALL, ""), (0xE5, "", ALL), (0x41, "LN", "CZ"), (0xA4, "", "LFN"))]
    yield Test("LPRB UPSR and SPRB UPSR", "LPRB UPSR, R0\nSPRB UPSR, R1", tuple(cases))
    cases = [Case({0: 0xFFFF0000, 1: 0x0A00 | flag_bits(flags) ^ 0xE5}, flags,
                  r_out={0: 0xFFFF0A00 | flag_bits(flags)}, flags_out="".join(f for f in ALL if f not in flags))
             for flags in ("", ALL, "CF", "LZN")]
    yield Test("SPRW PSR, then LPRW PSR", "SPRW PSR, R0\nLPRW PSR, R1", tuple(cases))
    masks = (0, 0x01, 0x04, 0x20, 0x40, 0x80, 0xE5, 0xA1)
    for op in ("BICPSR", "BISPSR"):
        for size in ("B", "W"):
            cases = []
            for n, value in enumerate(masks):
                for flags in ("", ALL, flags_at(n)):
                    old = flag_bits(flags)
                    new = old & ~value if op == "BICPSR" else old | value
                    cases.append(Case({0: within(value, "B") if size == "B" else value}, flags, flags_out="".join(
                        f for f in ALL if new & flag_bits(f))))
            yield Test(f"{op}{size} R0", f"{op}{size} R0", tuple(cases))
    yield one("BICPSRW clears I, and BISPSRW sets it", "BICPSRW H'800\nSPRW PSR, R0\nBISPSRW H'800\nSPRW PSR, R1",
              r={0: 0, 1: 0}, r_out={0: 0x2E5, 1: 0xAE5})
    yield one("BICPSRW H'200 selects the other stack pointer",
              "BICPSRW H'200\nSPRD SP, R0\nSPRW PSR, R1\nBISPSRW H'200\nSPRD SP, R2\nCMPD R0, R2\nSNEB R3",
              r={1: 0}, flags="", r_out={1: 0x800, 2: SP0, 3: DEFAULT_REGISTER[3] & 0xFFFFFF00 | 1}, any_r=(0,), any_flags="LN")
    yield one("INTBASE can be read, and loaded with what it holds", "SPRD INTBASE, R0\nLPRD INTBASE, R0\nSPRD INTBASE, R1\n"
              "CMPD R0, R1", flags="LN", flags_out="Z", any_r=(0, 1))


# ---------------------------------------------------------------------------------------
# Traps

def traps():
    for size in SIZES:
        for op in ("QUO", "REM", "DIV", "MOD", "DEI"):
            yield one(f"{op}{size} by zero traps DVZ, and changes nothing", f"{op}{size} R0, R2", trap="DVZ",
                      r={0: within(0, size)})
    yield one("BPT", "NOP\n{t}x: BPT", trap="BPT", trap_at="{t}x")
    yield Test("FLAG traps FLG if F is set", "FLAG\nMOVQD 1, R0", (
        Case(flags="F", trap="FLG"), Case(flags=ALL, trap="FLG"), Case(flags="CLZN", r_out={0: 1}), Case(r_out={0: 1})))
    yield one("A trap after a pop puts SP back", "MOVD R0, TOS\n{t}x: QUOD TOS, R1", r={0: 0}, trap="DVZ", trap_at="{t}x",
              sp=-4, mem_out={60: bytes(4)}, source="ISR 6-14")
    yield one("Trace: one instruction, then TRC", "BISPSRB 2\nMOVQD 1, R0\n{t}x: MOVQD 2, R1", flags_out=ALL + "T",
              r_out={0: 1}, trap="TRC", trap_at="{t}x", any_flags="P")
    yield one("Trace: a branch that is taken", "BISPSRB 2\nBR {t}x\nMOVQD 1, R0\n{t}x: MOVQD 2, R1", flags_out=ALL + "T",
              trap="TRC", trap_at="{t}x", any_flags="P")
    yield one("Trace: LPRB UPSR can set T too", "LPRB UPSR, 2\nADDD R0, R1\n{t}x: MOVQD 2, R1", r={0: 1, 1: M32},
              r_out={1: 0}, flags_out="CT", trap="TRC", trap_at="{t}x", any_flags="P")
    # What user mode forbids (ISR 2-26). Not those for the MMU, as without one they may trap UND first, and not
    # RETI, which might tell an interrupt controller something.
    for text in ("SETCFG [F]", "RETT 0", "LPRW PSR, R0", "LPRD INTBASE, R0", "SPRW PSR, R0", "SPRD INTBASE, R0",
                 "BICPSRW 0", "BISPSRW 0", "MOVSUB 0(SB), 4(SB)", "MOVUSD 0(SB), 4(SB)"):
        if text.startswith("MOVSUB"):       # ISR 5-107 says that it traps, but it does not
            yield Test("User mode: MOVSUB 0(SB), 4(SB) is a move, not a trap", "BISPSRW H'100\n" + text + "\n{t}x: BPT", (
                Case({0: 0}, ALL, mem_out={20: b"\x90"}, trap="BPT", trap_at="{t}x", psr_high=USER),), kind="B",
                source="measured: CONFORM, 2026-12-19")
            continue
        yield one(f"User mode: {text} traps ILL", "BISPSRW H'100\nBR {t}x\n.align 2\n{t}x: " + text, r={0: 0}, trap="ILL", trap_at="{t}x",
                  psr_high=USER)
    for size, n in (("B", 1), ("W", 2), ("D", 4)):
        yield one(f"MOVSU{size} and MOVUS{size} in supervisor mode with no MMU are moves",
                  f"MOVSU{size} 0(SB), 12(SB)\nMOVUS{size} 5(SB), 17(SB)",
                  mem_out={28: bytes(range(0x90, 0x90 + n)), 33: bytes(range(0x95, 0x95 + n))})
    yield one("User mode: what is allowed", "BISPSRW H'100\nBICPSRB H'E5\nBISPSRB H'41\nSPRB UPSR, R0\nLPRB UPSR, H'A4\n"
              "SPRD SP, R1\nSPRW MOD, R2\nADDD R3, R4\nLPRB UPSR, H'24\n{t}x: BPT", r={0: 0, 2: 0, 3: 3, 4: 4},
              r_out={0: 0x41, 1: SP0, 2: MODULE, 4: 7}, flags_out="LF", trap="BPT", trap_at="{t}x", psr_high=USER)
    for target, name in ((0xAA4, "RETT restores the PSR, and the stack that it selects"),):
        yield one(name, "ADJSPB 16\nBICPSRW H'200\nMOVW H'" + f"{target:X}" + ", TOS\nSPRW MOD, TOS\nADDR {t}x, TOS\n"
                  "LPRB UPSR, 0\nBR {t}r\n.align 2\n{t}r: RETT 0\nMOVQD 1, R0\n{t}x:", flags_out="LFN", sp=-16)
    yield one("RETT 16 discards from the stack that it returns to", "ADJSPB 24\nBICPSRW H'200\nMOVW H'A41, TOS\n"
              "SPRW MOD, TOS\nADDR {t}x, TOS\nBR {t}r\n.align 2\n{t}r: RETT 16\nMOVQD 1, R0\n{t}x:", flags_out="CZ", sp=-8)
    yield one("RETT to another module loads its SB", "BICPSRW H'200\nMOVW H'A00, TOS\nMOVW H'1210, TOS\nADDR {t}x, TOS\n"
              "BR {t}r\n.align 2\n{t}r: RETT 0\nMOVQD 1, R0\n{t}x:", flags_out="", mod=MODULE2, sb=STATIC2)
    yield one("RETT to user mode", "BICPSRW H'200\nMOVW H'B04, TOS\nSPRW MOD, TOS\nADDR {t}x, TOS\nBR {t}r\n.align 2\n"
              "{t}r: RETT 0\n{t}x: BPT", flags_out="L", trap="BPT", trap_at="{t}x", psr_high=USER)
    yield one("RETT with T set in the saved PSR traces the next instruction",
              "BICPSRW H'200\nMOVW H'A02, TOS\nSPRW MOD, TOS\nADDR {t}y, TOS\nBR {t}r\n.align 2\n{t}r: RETT 0\n"
              "{t}y: MOVQD 1, R0\n{t}x: MOVQD 2, R1", r_out={0: 1}, flags_out="T", trap="TRC", trap_at="{t}x", any_flags="P")


GROUPS = (
    Group("branches", "Branches and calls", tuple(branches())),
    Group("frames", "Stack frames", tuple(frames())),
    Group("modules", "Modules", tuple(modules())),
    Group("registers", "Processor registers", tuple(processor_registers())),
    Group("traps", "Traps and user mode", tuple(traps())),
)
