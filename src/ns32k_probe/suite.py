"""The tests. Each group runs in order; the riskier groups come last.

Expectations say where they come from. A test without one records what happens: these are
the open questions (ns32k-research, docs/spec/open-issues.md).
"""
from __future__ import annotations

from functools import cache

from panasm.assembler import Assembler
from panasm.diagnostics import DiagnosticSink

from ns32k_probe.model import Expect, Group, Test

ISR = "ISR (1984)"
DATASHEET = "the CPU datasheets (32C032DS 61), unconfirmed on the NS32016"
UND_DATASHEET = "the datasheets' Trap (UND) entries (OI-4)"

ALL_FLAGS = {"C": 1, "L": 1, "F": 1, "Z": 1, "N": 1}


@cache
def encode(text: str, cpu: str = "32016+32381") -> str:
    """Assemble one instruction with panasm and return it as a .byte line. For forms the
    baseline 32016 set rejects on purpose, such as a long float in an odd register."""
    sink = DiagnosticSink(muted=True)
    result = Assembler(cpu, sink=sink).assemble_text(".org 0\n" + text + "\n")
    if result is None:
        raise ValueError(f"panasm could not encode {text!r}")
    return ".byte " + ", ".join(f"H'{b:02X}" for b in result.image) + f"    ; {text}"


def movd_absolute_r0(address: int) -> str:
    """MOVD @address, R0 with any 30-bit displacement, including the reserved first byte
    H'E0, which panasm refuses: 17 A8, then the displacement, most significant byte first."""
    disp = (0xC0000000 | (address & 0x3FFFFFFF)).to_bytes(4, "big")
    return ".byte H'17, H'A8, " + ", ".join(f"H'{b:02X}" for b in disp) + f"    ; MOVD @H'{address & 0xFFFFFFFF:X}, R0"


def branch_with_displacement(base: str) -> str:
    """A BR whose 4-byte displacement is `base` plus the distance to the label {t}b, written
    out byte by byte so that panasm accepts reserved and out-of-range values. The code around
    it sets R0 to 1 if the branch falls through and 2 if it reaches {t}b."""
    value = f"({base} + ({{t}}b - {{t}}a))"
    disp = ", ".join([
        f"H'C0 OR ({value} SHR 24 AND H'3F)",
        f"{value} SHR 16 AND H'FF",
        f"{value} SHR 8 AND H'FF",
        f"{value} AND H'FF",
    ])
    return (f"MOVQD 0, R0\n{{t}}a: .byte H'EA, {disp}\nMOVQD 1, R0\nBR {{t}}end\n"
            f"{{t}}b: MOVQD 2, R0\n{{t}}end:")


BASICS = Group("basics", "Basics: checks of the harness with known results", (
    Test("basics.movq", "MOVQD sets a register", "MOVQD 5, R0",
         expect=Expect(ISR, registers={0: 5})),
    Test("basics.add-carry", "ADDQD carries out of bit 31", "ADDQD 1, R0",
         registers={0: 0xFFFFFFFF},
         expect=Expect(ISR, registers={0: 0}, flags={"C": 1, "F": 0})),
    Test("basics.add-overflow", "ADDD overflows into the sign", "ADDD 1, R0",
         registers={0: 0x7FFFFFFF}, flags={"C": 1},
         expect=Expect(ISR, registers={0: 0x80000000}, flags={"C": 0, "F": 1})),
    Test("basics.cmp-isr", "CMPB as in the ISR's example: -1 against 127", "CMPB R0, R1",
         registers={0: 0xFF, 1: 0x7F}, flags={"Z": 1, "N": 1},
         expect=Expect(ISR + " 5-41", flags={"Z": 0, "N": 0, "L": 1})),
    Test("basics.cmp-equal", "CMPD of equal values", "CMPD R0, R1",
         registers={0: 0x12345678, 1: 0x12345678}, flags={"N": 1, "L": 1},
         expect=Expect(ISR, flags={"Z": 1, "N": 0, "L": 0})),
    Test("basics.sandbox", "Memory writes reach the sandbox",
         "MOVD H'12345678, sandbox\nMOVD sandbox, R1",
         expect=Expect(ISR, registers={1: 0x12345678}, sandbox={0: bytes.fromhex("78563412")})),
    Test("basics.meiw-isr", "MEIW R2, R0 as in the ISR's example 2", "MEIW R2, R0",
         registers={0: 0xBBBB1001, 1: 0xCCCCCCCC, 2: 0xAAAA0020},
         expect=Expect(ISR + " MEIi", registers={0: 0xBBBB0020, 1: 0xCCCC0002, 2: 0xAAAA0020})),
    Test("basics.deiw-even", "DEIW R2, R0: remainder to R0, quotient to R1", "DEIW R2, R0",
         registers={0: 0x11110021, 1: 0x22220005, 2: 0xAAAA0010},
         expect=Expect(ISR + " DEIi", registers={0: 0x11110001, 1: 0x22225002})),
))

TRAPS = Group("traps", "Traps: the harness catches each kind", (
    Test("traps.svc-unknown", "SVC 100: Pandora passes it to the program's VDT", "SVC\n.byte 100",
         expect=Expect("the Pandora Definition, 2.3 (PANOSTRM)", trap="SVC"),
         notes="This goes through Pandora's software, not a CPU trap, so it shows whether "
               "the harness's dispatch table is installed."),
    Test("traps.bpt", "BPT traps BPT", "BPT", expect=Expect(ISR, trap="BPT")),
    Test("traps.flag-set", "FLAG with F set traps FLG", "FLAG", flags={"F": 1},
         expect=Expect(ISR, trap="FLG")),
    Test("traps.flag-clear", "FLAG with F clear does nothing", "FLAG\nMOVQD 1, R0",
         expect=Expect(ISR, registers={0: 1})),
    Test("traps.dvz", "DIVD by zero traps DVZ", "DIVD R1, R0", registers={0: 100, 1: 0},
         expect=Expect(ISR, trap="DVZ")),
    Test("traps.und-format10", "Format 10 (first byte H'7E) traps UND", ".byte H'7E, 0, 0",
         expect=Expect("the specification, 2.2: format 10 always traps UND", trap="UND")),
))

CONDITIONS = Group("conditions", "OI-1: condition codes 1110 and 1111", tuple(
    [
        Test("cond.buf", "BUF (cond 1111) does not branch",
             "MOVQD 0, R0\nBUF {t}skip\nMOVQD 1, R0\n{t}skip:",
             expect=Expect(DATASHEET, registers={0: 1}), issue="OI-1"),
        Test("cond.buf-flags", "BUF with every flag set does not branch",
             "MOVQD 0, R0\nBUF {t}skip\nMOVQD 1, R0\n{t}skip:", flags=ALL_FLAGS,
             expect=Expect(DATASHEET, registers={0: 1}), issue="OI-1"),
    ]
    + [
        Test(f"cond.{op.lower()}", f"{op} R0 sets R0's low {size} to {value}", f"{op} R0",
             registers={0: 0xAAAAAAAA}, flags=flags,
             expect=Expect(DATASHEET, registers={0: result}), issue="OI-1")
        for op, size, value, flags, result in (
            ("SUTB", "byte", 1, {}, 0xAAAAAA01),
            ("SUFB", "byte", 0, ALL_FLAGS, 0xAAAAAA00),
            ("SUTW", "word", 1, {}, 0xAAAA0001),
            ("SUFW", "word", 0, ALL_FLAGS, 0xAAAA0000),
            ("SUTD", "double word", 1, {}, 0x00000001),
            ("SUFD", "double word", 0, ALL_FLAGS, 0x00000000),
        )
    ]
))

EXTENDED = Group("extended", "OI-5: MEIi and DEIi with an odd register", (
    Test("ext.deiw-r2-r1", "DEIW R2, R1, as OI-5 asks", "DEIW R2, R1",
         registers={0: 0x22220005, 1: 0x11110021, 2: 0xAAAA0010, 3: 0x33330007}, issue="OI-5"),
    Test("ext.deiw-r4-r1", "DEIW R4, R1", "DEIW R4, R1",
         registers={0: 0x22220005, 1: 0x11110021, 2: 0x33330007, 4: 0xAAAA0010}, issue="OI-5"),
    Test("ext.meiw-r2-r1", "MEIW R2, R1", "MEIW R2, R1",
         registers={0: 0xCCCCCCCC, 1: 0x11111001, 2: 0xAAAA0020, 3: 0xDDDDDDDD}, issue="OI-5"),
    Test("ext.deid-r4-r1", "DEID R4, R1", "DEID R4, R1",
         registers={0: 0x00000003, 1: 0x00000021, 2: 0x00000005, 4: 0x00000010}, issue="OI-5"),
    Test("ext.meid-r4-r1", "MEID R4, R1", "MEID R4, R1",
         registers={0: 0x0000000F, 1: 0x00010001, 2: 0x000000F0, 4: 0x00010000}, issue="OI-5"),
))

PSR = Group("psr", "OI-13: BICPSRD and BISPSRD", (
    Test("psr.bicpsrw", "BICPSRW 0 (defined) changes nothing", "BICPSRW 0\nMOVQD 1, R0",
         flags={"Z": 1, "C": 1}, expect=Expect(ISR, registers={0: 1}, flags={"Z": 1, "C": 1})),
    Test("psr.bicpsrd", "BICPSRD 0: 7F A1 00 00 00 00", ".byte H'7F, H'A1, 0, 0, 0, 0\nMOVQD 1, R0",
         flags={"Z": 1, "C": 1}, issue="OI-13"),
    Test("psr.bispsrd", "BISPSRD 0: 7F A3 00 00 00 00", ".byte H'7F, H'A3, 0, 0, 0, 0\nMOVQD 1, R0",
         issue="OI-13"),
))

FPU = Group("fpu", "OI-6: long floats in odd F registers (NS32081)", (
    Test("fpu.movf", "MOVF F0, F1: the FPU responds", "MOVF F0, F1", fpu=True,
         expect=Expect("the NS32081 datasheet", f_same={1: 0}),
         notes="Traps UND if the FPU is absent or not enabled in CFG."),
    Test("fpu.movl-even", "MOVL F0, F2 (defined)", "MOVL F0, F2", fpu=True,
         expect=Expect(ISR + " 2-11", f_same={2: 0, 3: 1})),
    Test("fpu.movl-odd-source", "MOVL F1, F2", encode("MOVL F1, F2"), fpu=True, issue="OI-6"),
    Test("fpu.movl-odd-dest", "MOVL F0, F3", encode("MOVL F0, F3"), fpu=True, issue="OI-6"),
))

DISPLACEMENT = Group("displacement", "OI-2: displacements beyond 24 bits", (
    Test("disp.abs-control", "MOVD @H'100, R0 (the value to compare with)", movd_absolute_r0(0x100),
         issue="OI-2"),
    Test("disp.abs-2p28", "MOVD @(2^28 + H'100), R0", movd_absolute_r0(0x10000100), issue="OI-2",
         notes="Same R0 as disp.abs-control if the address is truncated to 24 bits."),
    Test("disp.abs-e0", "MOVD @(-2^29 + H'100), R0: first byte H'E0", movd_absolute_r0(-0x20000000 + 0x100),
         issue="OI-2"),
    Test("disp.br-2p28", "BR with displacement 2^28 + d", branch_with_displacement("H'10000000"),
         issue="OI-2",
         notes="R0 = 2: the displacement was truncated to 24 bits and reached the label d bytes "
               "on. R0 = 1: the branch was not taken."),
    Test("disp.br-e0", "BR with displacement -2^29 + d: first byte H'E0",
         branch_with_displacement("-H'20000000"), issue="OI-2",
         notes="R0 = 2: truncated to 24 bits."),
))

UNDEFINED = Group("undefined", "OI-4: undefined first bytes", tuple(
    Test(f"und.{label}", f"First byte H'{byte:02X} ({fmt})", f".byte H'{byte:02X}, 0, 0",
         expect=Expect(UND_DATASHEET, trap="UND"), issue="OI-4")
    for label, byte, fmt in (
        ("format13", 0x9E, "format 13"),
        ("format16", 0x5E, "format 16"),
        ("format17", 0xDE, "format 17"),
        ("format18", 0x8E, "format 18, the GX320's"),
        ("format19-06", 0x06, "format 19"),
        ("format19-a6", 0xA6, "format 19"),
    )
))

GROUPS: tuple[Group, ...] = (BASICS, TRAPS, CONDITIONS, EXTENDED, PSR, FPU, DISPLACEMENT, UNDEFINED)
