"""PROBE6's catalogue: behaviour that the manuals leave open, collected while writing the
ns32000-guide site (QUESTIONS.md, items B1 to B12) and from the specification's open issues.

A test has an expectation only where a source gives the answer. The rest are observations, marked
`?`. Their notes say how to read the result. The groups run in order of risk: an undefined
operation could lock up the chip, so those come last, and the FPU's last of all.

Left out, because National says that they lock up the CPU and FPU (UI85 [pdf 3], items 2 and 3):
FLOOR, ROUND and TRUNC to a byte or word from an immediate, and CMPF or CMPL of a reserved operand.
"""
from __future__ import annotations

import struct

from ns32k_probe.model import Expect, Group, Test
from ns32k_probe.suite import ALL_FLAGS, BASICS, ISR, encode

M32 = 0xFFFFFFFF
BITS = {"B": 8, "W": 16, "D": 32}
I_FIELD = {"B": 0, "W": 1, "D": 3}
IMMEDIATE, RESERVED_MODE, SCALED_B = 0b10100, 0b10011, 0b11100
UPPER = 0xA5A5A5A5              # what a short result should leave alone in the rest of a register


def raw(value: int, size: int, comment: str = "") -> str:
    """An encoding that panasm rightly refuses to assemble, as a .byte line."""
    data = ", ".join(f"H'{b:02X}" for b in value.to_bytes(size, "little"))
    return f".byte {data}" + (f"    ; {comment}" if comment else "")


def format2(op: int, short: int, gen: int, i: int) -> int:
    return gen << 11 | short << 7 | op << 4 | 0b1100 | i


def format3(op: int, gen: int, i: int) -> int:
    return gen << 11 | op << 7 | 0b1111100 | i


def format4(op: int, src: int, dest: int, i: int) -> int:
    return src << 11 | dest << 6 | op << 2 | i


def three(first: int, op: int, a: int, b: int, i: int) -> int:
    """Formats 5 to 14, whose basic instruction is three bytes."""
    return a << 19 | b << 14 | op << 10 | i << 8 | first


def within(value: int, size: str, rest: int = UPPER) -> int:
    """`value` in the low byte, word or double word of a register that held `rest`."""
    mask = (1 << BITS[size]) - 1
    return rest & ~mask & M32 | value & mask


def words(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}I", *(v & M32 for v in values))


MARKERS = words(0x11111111, 0x22222222, 0x33333333, 0x44444444,
                0x55555555, 0x66666666, 0x77777777, 0x88888888)

# ---------------------------------------------------------------------------------------
# shifts: B12. Counts in range are controls; the ISR doesn't define the rest.

_PATTERN = {"B": 0x93, "W": 0x9321, "D": 0x93215678}


def _shifted(op: str, size: str, value: int, count: int) -> int:
    bits = BITS[size]
    mask = (1 << bits) - 1
    if op == "ROT":
        count %= bits
        return (value << count | value >> (bits - count)) & mask
    if op == "ASH" and value >> (bits - 1):
        value -= 1 << bits
    return (value << count if count >= 0 else value >> -count) & mask


def _shift_tests():
    for op in ("ASH", "LSH", "ROT"):
        for size, bits in BITS.items():
            counts = [1, -1, bits - 1, 1 - bits, bits, -bits, bits + 1, -bits - 1, 32, -32, 33, 64, -64, 127, -128]
            for count in dict.fromkeys(counts):
                value = _PATTERN[size]
                expect = None
                if abs(count) < bits:
                    expect = Expect(ISR, registers={0: within(_shifted(op, size, value, count), size)})
                yield Test(f"shift.{op.lower()}{size.lower()}.{count}", f"{op}{size} of H'{value:X} by {count}",
                           f"{op}{size} R1, R0", registers={0: within(value, size), 1: count & M32}, expect=expect)
        for size in BITS:
            value = _PATTERN[size] >> 1
            yield Test(f"shift.{op.lower()}{size.lower()}.positive", f"{op}{size} of H'{value:X} by {-BITS[size]}",
                       f"{op}{size} R1, R0", registers={0: within(value, size), 1: -BITS[size] & M32})


SHIFTS = Group("shifts", "B12: shifts and rotations by the operand's length, or more", tuple(_shift_tests()))

# ---------------------------------------------------------------------------------------
# division: B2, B3 and B4.


def _division_tests():
    for size in BITS:
        top = (1 << BITS[size]) - 1
        for label, high in (("fits", 0x0F), ("equal", 0x10), ("above", 0x11), ("far", top)):
            low, divisor = 0x21, 0x10
            expect = None
            if label == "fits":
                quotient, remainder = divmod(high << BITS[size] | low, divisor)
                expect = Expect(ISR + " 5-55", registers={2: within(remainder, size), 3: within(quotient, size)})
            yield Test(f"dei{size.lower()}.{label}", f"DEI{size}: high half H'{high:X}, low half H'21, divisor H'10",
                       f"DEI{size} R1, R2", flags=ALL_FLAGS, expect=expect,
                       registers={1: divisor, 2: within(low, size), 3: within(high, size)},
                       notes="The quotient doesn't fit. R2 gets the remainder, and R3 the quotient." if expect is None
                       else "")
    for op in ("QUO", "REM", "DIV", "MOD"):
        for size in BITS:
            lowest = 1 << BITS[size] - 1
            yield Test(f"{op.lower()}{size.lower()}.lowest", f"{op}{size}: the most negative number by -1",
                       f"{op}{size} R1, R0", flags=ALL_FLAGS,
                       registers={0: within(lowest, size), 1: M32})
    for op in ("QUO", "REM", "DIV", "MOD"):
        yield Test(f"{op.lower()}d.zero", f"{op}D by zero, in a register", f"{op}D R1, R0", flags=ALL_FLAGS,
                   registers={0: 0x12345678, 1: 0},
                   expect=Expect(ISR + " 3-6", trap="DVZ", registers={0: 0x12345678, 1: 0}, flags=ALL_FLAGS))
        yield Test(f"{op.lower()}d.zero-memory", f"{op}D by zero, in memory", f"{op}D R1, sandbox", flags=ALL_FLAGS,
                   registers={1: 0}, sandbox=MARKERS,
                   expect=Expect(ISR + " 3-6", trap="DVZ", flags=ALL_FLAGS, sandbox={0: MARKERS}))
    yield Test("deid.zero", "DEID by zero, in registers", "DEID R1, R2", flags=ALL_FLAGS,
               registers={1: 0, 2: 5, 3: 7},
               expect=Expect(ISR + " 3-6", trap="DVZ", registers={1: 0, 2: 5, 3: 7}, flags=ALL_FLAGS))
    yield Test("deid.zero-memory", "DEID by zero, in memory", "DEID R1, sandbox", flags=ALL_FLAGS,
               registers={1: 0}, sandbox=MARKERS,
               expect=Expect(ISR + " 3-6", trap="DVZ", flags=ALL_FLAGS, sandbox={0: MARKERS}))


DIVISION = Group("division", "B2 to B4: quotients that don't fit, and division by zero", tuple(_division_tests()))

# ---------------------------------------------------------------------------------------
# extended: B5 and B6.


def _extended_tests():
    for size in BITS:
        for n in (2, 1, 3, 5, 7):
            other, source = n ^ 1, 0
            known = n % 2 == 0
            product = 0x23 * 0x19 << (BITS[size] - 8)       # so that both halves of the result are used
            multiplicand, multiplier = 0x23 << (BITS[size] - 8), 0x19
            expect = Expect(ISR + " 5-91", registers={n: within(product, size),
                                                      other: within(product >> BITS[size], size)}) if known else None
            if other == source:
                source = 4
            yield Test(f"mei{size.lower()}.r{n}", f"MEI{size} R{source}, R{n}", f"MEI{size} R{source}, R{n}",
                       registers={source: multiplier, n: within(multiplicand, size), other: UPPER},
                       expect=expect, issue=None if known else "OI-5",
                       notes=f"If the pair is R{n} and R{other}, R{n} gets the low half.")
            low, high, divisor = 0x21, 0x05, 0x10
            quotient, remainder = divmod(high << BITS[size] | low, divisor)
            expect = Expect(ISR + " 5-55", registers={n: within(remainder, size),
                                                      other: within(quotient, size)}) if known else None
            yield Test(f"dei{size.lower()}.r{n}", f"DEI{size} R{source}, R{n}", f"DEI{size} R{source}, R{n}",
                       registers={source: divisor, n: within(low, size), other: within(high, size)},
                       expect=expect, issue=None if known else "OI-5",
                       notes=f"If the pair is R{n} and R{other}, R{n} gets the remainder.")
    for op, first, second in (("MEID", 0x00010001, 0), ("DEID", 0x21, 5)):
        yield Test(f"{op.lower()}.tos", f"{op} R1, TOS: does SP move?",
                   f"MOVD {second}, TOS\nMOVD {first}, TOS\nSPRD SP, R2\n{op} R1, TOS\nSPRD SP, R3\n"
                   "MOVD 0(SP), R4\nMOVD 4(SP), R5\nLPRD SP, R2",
                   registers={1: 0x10000 if op == "MEID" else 0x10},
                   notes="R2 and R3 are SP before and after; R4 and R5 the double words then at SP.")


EXTENDED = Group("extended", "B5 and B6: MEIi and DEIi in odd registers, and on the stack", tuple(_extended_tests()))

# ---------------------------------------------------------------------------------------
# addresses: B1 and B8.

_kept = "The 32-bit sum is H'{:08X}; cut to 24 bits it would be H'{:08X}."


def _address_tests():
    for name, scale in (("B", 1), ("W", 2), ("D", 4), ("Q", 8)):
        for value in (0x00123456, 0x01234567, 0x12345678, 0xFFFFFFFD):
            total = value * (1 + scale) & M32
            yield Test(f"addr.{name.lower()}.{value:x}", f"ADDR 0(R0)[R0:{name}], R0, with R0 = H'{value:X}",
                       f"ADDR 0(R0)[R0:{name}], R0", registers={0: value}, notes=_kept.format(total, total & 0xFFFFFF))
    for value in (0x01234567, 0xFFFFFFFD):
        total = 3 * value & M32
        yield Test(f"addr.register-base.{value:x}", f"ADDR R0[R0:W], R0, with R0 = H'{value:X}", "ADDR R0[R0:W], R0",
                   registers={0: value}, notes=_kept.format(total, total & 0xFFFFFF))
    for title, code, start, total in (
            ("ADDR 4(R0), R1, with R0 = H'1FFFFFE", "ADDR 4(R0), R1", 0x1FFFFFE, 0x2000002),
            ("ADDR 4(R0), R1, with R0 = -2", "ADDR 4(R0), R1", 0xFFFFFFFE, 2),
            ("ADDR -8(R0), R1, with R0 = 4", "ADDR -8(R0), R1", 4, 0xFFFFFFFC),
            ("ADDR @-4, R1", "ADDR @-4, R1", 0, 0xFFFFFFFC)):
        yield Test(f"addr.sum.{total:x}.{start:x}", title, code, registers={0: start},
                   notes="In R1. " + _kept.format(total, total & 0xFFFFFF))
    yield Test("addr.cvtp", "CVTP R1, 0(R0), R2, with large numbers", "CVTP R1, 0(R0), R2",
               registers={0: 0x01234567, 1: 5}, notes="In R2. " + _kept.format(0x01234567 * 8 + 5, 0x234567 * 8 + 5))
    for i, size in ((0, "B"), (1, "W"), (2, "i = 10")):
        yield Test(f"addr.length.{i}", f"ADDR's operation code with length {size}: ADDR 0(R0), R1",
                   raw(format4(0b1001, 0b01000, 1, i), 2) + "\n.byte 4", registers={0: 0x12345678, 1: UPPER},
                   issue="OI-8", notes="GENIX has addrb and addrw; the ISR leaves these codes undefined. With i = 10 "
                   "the byte belongs to another format.") if i < 2 else None


def _beyond_tests():
    for label, high in (("2p24", "H'1000000"), ("2p28", "H'10000000"), ("-2p28", "-H'10000000")):
        add = f"ADDR sandbox, R3\nADDD {high}, R3\n"
        note = "R0 = 11111111 and R1 = 22222222 if the address wraps at 24 bits."
        yield Test(f"beyond.register.{label}", f"0(R3) and 4(R3), with R3 = sandbox + {high}",
                   add + "MOVD 0(R3), R0\nMOVD 4(R3), R1", sandbox=MARKERS, issue="OI-2", notes=note)
        yield Test(f"beyond.displacement.{label}", f"A displacement of {high}, then {high} + 4",
                   f"ADDR sandbox, R3\nMOVD {high}:D(R3), R0\nMOVD {high} + 4:D(R3), R1".replace(
                       f"{high} + 4:D", f"({high} + 4):D"), sandbox=MARKERS, issue="OI-2", notes=note)
        yield Test(f"beyond.absolute.{label}", f"@(sandbox + {high})",
                   f"MOVD @(sandbox + {high}), R0\nMOVD @(sandbox + {high} + 4), R1", sandbox=MARKERS,
                   issue="OI-2", notes=note)
        yield Test(f"beyond.store.{label}", f"MOVD R1, 8(R3), with R3 = sandbox + {high}", add + "MOVD R1, 8(R3)",
                   registers={1: 0xCAFEF00D}, sandbox=MARKERS, issue="OI-2",
                   notes="The sandbox's third double word becomes CAFEF00D if the address wraps at 24 bits.")
    yield Test("beyond.index", "0(R3)[R4:Q], with R4 = 2^25", "ADDR sandbox, R3\nMOVD 0(R3)[R4:Q], R0",
               registers={4: 1 << 25}, sandbox=MARKERS, issue="OI-2", notes="R0 = 11111111 if it wraps.")


ADDRESSES = Group("addresses", "B1: does ADDR keep 32 bits?", tuple(t for t in _address_tests() if t))
BEYOND = Group("beyond", "B8: data at addresses above 24 bits", tuple(_beyond_tests()))

# ---------------------------------------------------------------------------------------
# edges: single results at the ends of their ranges, and statements in the guide that nobody had tried.


def _edge_tests():
    for op in ("ABS", "NEG"):
        for size in BITS:
            lowest = 1 << BITS[size] - 1
            yield Test(f"edge.{op.lower()}{size.lower()}", f"{op}{size} of the most negative number", f"{op}{size} R1, R0",
                       registers={0: UPPER, 1: lowest},
                       expect=Expect(ISR, registers={0: within(lowest, size)}, flags={"F": 1}))
    yield Test("edge.addqd-0", "ADDQD 0, R0 clears C and F, and nothing else", "ADDQD 0, R0", registers={0: 1},
               flags=ALL_FLAGS, expect=Expect("the guide, BICPSRi", registers={0: 1},
                                              flags={"C": 0, "F": 0, "L": 1, "Z": 1, "N": 1}))
    for start, base, title in ((5, 0x1F, "1 bits only below the start"), (5, 0x21F, "bit 9 above the start"),
                               (5, 0x20, "the start bit itself"), (31, 1 << 31, "bit 31, from 31"),
                               (32, 1, "a start of 32"), (40, M32, "a start of 40")):
        expect = {0x21F: Expect(ISR, registers={0: within(9, "B")}, flags={"F": 0}),
                  0x20: Expect(ISR, registers={0: within(5, "B")}, flags={"F": 0}),
                  1 << 31: Expect(ISR, registers={0: within(31, "B")}, flags={"F": 0})}.get(base)
        yield Test(f"edge.ffsd.{start}.{base:x}", f"FFSD: {title}", "FFSD R1, R0", expect=expect,
                   registers={0: within(start, "B"), 1: base})
    for label, value in (("above", 101), ("below", 9)):
        yield Test(f"edge.checkd.{label}", f"CHECKD of {value} against 10 to 100: what is left in R0?",
                   "CHECKD R0, sandbox, R1", registers={0: UPPER, 1: value}, sandbox=words(100, 10),
                   expect=Expect(ISR, flags={"F": 1}))
    yield Test("edge.extd.33", "EXTD R1, R2, R0, 8, with offset 33", "EXTD R1, R2, R0, 8",
               registers={1: 33, 2: 0x93215678}, notes="33 taken modulo 32 would give H'3C.")
    yield Test("edge.extsd.long", "EXTSD R2, R0, 7, 32: a field that runs off the register", "EXTSD R2, R0, 7, 32",
               registers={2: 0x93215678})
    yield Test("edge.extsd.long-memory", "EXTSD sandbox, R0, 7, 32: a field in five bytes", "EXTSD sandbox, R0, 7, 32",
               sandbox=bytes(range(0x81, 0xA1)))
    yield Test("edge.inssd.long-memory", "INSSD R2, sandbox, 7, 32: a field in five bytes", "INSSD R2, sandbox, 7, 32",
               registers={2: M32})
    yield Test("edge.tbitd.33", "TBITD R1, R2, with offset 33 and bit 1 set", "TBITD R1, R2", registers={1: 33, 2: 2},
               notes="F = 1 if the offset is taken modulo 32.")
    yield Test("edge.movmd-6", "MOVMD of 6 double words: does it move 2?",
               "BR {t}go\n.align 4\n{t}s: .double 1, 2, 3, 4, 5, 6\n{t}go: MOVMD {t}s, sandbox, 6", sandbox=MARKERS,
               expect=Expect("PROBE3's timings: only the low four bits of the length count",
                             sandbox={0: words(1, 2) + MARKERS[8:]}))
    yield Test("edge.movsud", "MOVSUD sandbox, sandbox+8, with no MMU", "MOVSUD sandbox, sandbox+8", sandbox=MARKERS,
               notes="Sandbox+8 becomes 11111111 if it works as a plain move.")
    yield Test("edge.movusd", "MOVUSD sandbox, sandbox+8, with no MMU", "MOVUSD sandbox, sandbox+8", sandbox=MARKERS,
               notes="Sandbox+8 becomes 11111111 if it works as a plain move.")


EDGES = Group("edges", "Ends of ranges, and things the guide says that were untested", tuple(_edge_tests()))

# ---------------------------------------------------------------------------------------
# errata: OI-12. PROBE4 tried each of these faults of Rev. N once. Here each runs 2000 times.


def _errata_test(name: str, title: str, start: str, body: str, registers: dict) -> Test:
    return Test(f"errata.{name}", title,
                f"ADDR sandbox, R3\n{start}\nMOVD 2000, R7\nMOVQD 0, R6\n{{t}}l:\n{body}\n"
                "CMPD R0, R5\nBEQ {t}ok\nADDQD 1, R6\n{t}ok:\nACBD -1, R7, {t}l", registers=registers,
                expect=Expect(ISR, registers={6: 0}), issue="OI-12", notes="R6 counts the wrong results in 2000.")


def _errata_tests():
    for where, offset in (("aligned", 0), ("odd", 1)):
        for scale, result in (("B", 1005), ("D", 1020)):
            yield _errata_test(f"index-{scale.lower()}.{where}", f"ADDR R2[R4:{scale}], R0, after ADDD R1, "
                               f"{offset}(R3): UI85 item 5", "", f"ADDD R1, {offset}(R3)\nADDR R2[R4:{scale}], R0",
                               {1: 3, 2: 1000, 4: 5, 5: result})
        move = f"SPRD SP, R2\nADDQD {-offset}, R2\nLPRD SP, R2"
        for op, value, count, result in (("ASHD", -16, -2, -4), ("LSHD", 0x80000000, -4, 0x08000000)):
            yield _errata_test(f"{op.lower()}.{where}", f"{op} R4, TOS, with SP {where}: UI85 item 6", move,
                               f"MOVD R1, TOS\n{op} R4, TOS\nMOVD TOS, R0",
                               {1: value & M32, 4: count & M32, 5: result & M32})


ERRATA = Group("errata", "OI-12: faults of the NS32016 Rev. N, 2000 times each", tuple(_errata_tests()))

# ---------------------------------------------------------------------------------------
# psr: B7.

PSR = Group("psr", "B7: BICPSRD and BISPSRD with an operand", (
    Test("psr.bispsrd-low", "BISPSRD H'41: sets C and Z?", raw(0xA37F, 2) + "\n.byte 0, 0, 0, H'41", issue="OI-13"),
    Test("psr.bicpsrd-low", "BICPSRD H'41: clears C and Z?", raw(0xA17F, 2) + "\n.byte 0, 0, 0, H'41",
         flags=ALL_FLAGS, issue="OI-13"),
    Test("psr.bispsrd-high", "BISPSRD H'FFFF0000", raw(0xA37F, 2) + "\n.byte H'FF, H'FF, 0, 0", issue="OI-13"),
    Test("psr.bicpsrd-high", "BICPSRD H'FFFF0000", raw(0xA17F, 2) + "\n.byte H'FF, H'FF, 0, 0", flags=ALL_FLAGS,
         issue="OI-13"),
    Test("psr.bispsrd-register", "BISPSRD R1, with R1 = H'41", raw(format3(0b0110, 1, 3), 2), registers={1: 0x41},
         issue="OI-13"),
))

# ---------------------------------------------------------------------------------------
# operands: B11 and OI-11. Where an immediate might follow, there are NOPs, which do no harm if the CPU
# executes them. R6 gets the first four bytes after the instruction, to show whether they were written.

_NOPS = "{t}i: .byte H'A2, H'A2, H'A2, H'A2, H'A2, H'A2, H'A2, H'A2\nMOVD {t}i, R6"
_written = "R6 = A2A2A2A2 if the bytes after the instruction were left alone."


def _operand_tests():
    for size, i in I_FIELD.items():
        yield Test(f"operand.mov{size.lower()}-immediate", f"MOV{size} R0, <immediate>",
                   raw(format4(0b0101, 0, IMMEDIATE, i), 2) + "\n" + _NOPS, registers={0: 0x12345678}, issue="OI-11",
                   notes=_written)
    yield Test("operand.addd-immediate", "ADDD R0, <immediate>", raw(format4(0, 0, IMMEDIATE, 3), 2) + "\n" + _NOPS,
               registers={0: 1}, issue="OI-11", notes=_written)
    yield Test("operand.movqd-immediate", "MOVQD 3, <immediate>", raw(format2(0b101, 3, IMMEDIATE, 3), 2) + "\n" + _NOPS,
               issue="OI-11", notes=_written)
    yield Test("operand.addr-immediate", "ADDR <immediate>, R1",
               "ADDR {t}i, R2\n" + raw(format4(0b1001, IMMEDIATE, 1, 3), 2) + "\n" + _NOPS, issue="OI-11",
               notes="R2 is the address of the byte after the instruction.")
    yield Test("operand.addr-register", "ADDR R2, R1", "ADDR R2, R1", registers={2: 0x12345678}, issue="OI-11",
               notes="Is a register's address its contents?")
    yield Test("operand.mode-10011", "MOVD <mode 10011>, R1", raw(format4(0b0101, RESERVED_MODE, 1, 3), 2)
               + "\n.byte 0, 0\n" + _NOPS, issue="OI-11")
    yield Test("operand.index-immediate", "MOVD <immediate>[R4:B], R1",
               raw(format4(0b0101, SCALED_B, 1, 3), 2) + f"\n.byte {IMMEDIATE << 3 | 4}\n" + _NOPS,
               registers={4: 0}, issue="OI-11", notes="R1 = A2A2A2A2 if the address is that of the immediate.")
    yield Test("operand.index-index", "MOVD 0(R3)[R5:B][R4:B], R1",
               "ADDR sandbox, R3\n" + raw(format4(0b0101, SCALED_B, 1, 3), 2)
               + f"\n.byte {SCALED_B << 3 | 4}, {0b01011 << 3 | 5}, 0\n" + _NOPS,
               registers={4: 4, 5: 8}, sandbox=MARKERS, issue="OI-11",
               notes="R1 = 44444444 if both indexes were added, 33333333 for R5 alone, 22222222 for R4 alone.")
    yield Test("operand.movsb-10", "MOVSB with the U/W field 10", raw(0x04000E, 3),
               registers={0: 0, 1: 0, 2: 0, 4: 0}, issue="OI-11", notes="R0 = 0, so it should move nothing.")
    yield Test("operand.jump-register", "JUMP R3 goes to the address in R3",
               "ADDR {t}x, R3\nMOVQD 0, R0\nJUMP R3\nMOVQD 1, R0\n{t}x:", issue="OI-11",
               notes="R0 = 0 if it jumped, and 1 if it fell through.")
    yield Test("operand.jsr-register", "JSR R3 goes to the address in R3",
               "ADDR {t}x, R3\nSPRD SP, R4\nMOVQD 0, R0\nJSR R3\nMOVQD 1, R0\n{t}x: SPRD SP, R5\nMOVD 0(SP), R6\n"
               "LPRD SP, R4", issue="OI-11", notes="R0 = 0 if it jumped. R4 and R5 are SP before and after.")
    for register in (1, 2, 3, 4, 5, 6, 7, 11, 12):
        name = {11: "USP on an NS32532", 12: "CFG on an NS32532"}.get(register, "reserved")
        yield Test(f"operand.spr-{register}", f"SPRD of processor register {register:04b} ({name})",
                   raw(format2(0b010, register, 0, 3), 2), registers={0: UPPER}, issue="OI-11",
                   notes="The guide suggests this test of CFG to tell the NS32532 apart." if register == 12 else "")


OPERANDS = Group("operands", "B11: operands and registers that make no sense", tuple(_operand_tests()))

# ---------------------------------------------------------------------------------------
# fodd: B9. F0 to F7 hold eight words, all different, and any two of them make a normal double.

_F_WORDS = (0x3FF11111, 0x40022222, 0x40133333, 0x40244444, 0x40355555, 0x40466666, 0x40577777, 0x40688888)
_LOAD_F = "ADDR sandbox, R3\n" + "\n".join(f"MOVF {4 * n}(R3), F{n}" for n in range(8)) + "\n"


def _odd_tests():
    controls = {"MOVL F0, F2": {2: 0, 3: 1}}
    for text in ("MOVL F0, F2", "MOVL F1, F2", "MOVL F3, F4", "MOVL F7, F0", "MOVL F0, F3", "MOVL F0, F5",
                 "MOVL F0, F7", "MOVL F1, F5", "ADDL F0, F2", "ADDL F1, F2", "ADDL F0, F3", "MOVL F1, 16(R3)",
                 "MOVL F3, 16(R3)", "MOVL 8(R3), F1", "MOVL 8(R3), F3", "TRUNCLD F1, R0", "MOVLF F1, F0",
                 "MOVFL F0, F3"):
        same = controls.get(text)
        expect = Expect(ISR + " 2-11", f_same=same) if same else None
        yield Test("fodd." + text.lower().replace(", ", "-").replace(" ", "."), text, _LOAD_F + encode(text), fpu=True,
                   sandbox=words(*_F_WORDS), expect=expect, issue=None if same else "OI-6",
                   notes="F0 to F7 start as " + " ".join(f"{w:08X}" for w in _F_WORDS) + ".")


ODD = Group("fodd", "B9: double precision in odd F registers (NS32081)", tuple(_odd_tests()))

# ---------------------------------------------------------------------------------------
# undefined: B10 and OI-4. The operands are registers, and R0 = 0, to do the least harm.

UND_SOURCE = "the datasheets' Trap (UND) entries (OI-4)"


def _und(name: str, title: str, code: str, trap: str = "UND", fpu: bool = False) -> Test:
    return Test(f"und.{name}", title, code, registers={0: 0}, fpu=fpu, issue="OI-4",
                expect=Expect(UND_SOURCE, trap=trap))


def _undefined_tests():
    for op in (0b1000, *range(1, 16, 2)):
        yield _und(f"3.{op:04b}", f"Format 3, op {op:04b}", raw(format3(op, 0, 3), 2))
    for op in range(0b0100, 0b10000):
        yield _und(f"5.{op:04b}", f"Format 5, op {op:04b}", raw(three(0x0E, op, 0, 0, 3), 3))
    for op in (0b0100, 0b1010):
        yield _und(f"6.{op:04b}", f"Format 6, op {op:04b}", raw(three(0x4E, op, 0, 0, 3), 3))
    yield _und("7.1010", "Format 7, op 1010", raw(three(0xCE, 0b1010, 0, 0, 3), 3))
    for op in (0, 1, 2, 3, 0b0100, 0b1001, 0b1111):
        name = {0: " (RDVAL)", 1: " (WRVAL)", 2: " (LMR)", 3: " (SMR)", 9: " (CINV on an NS32532)"}.get(op, "")
        yield _und(f"14.{op:04b}", f"Format 14, op {op:04b}{name}, with no MMU", raw(three(0x1E, op, 0, 0, 3), 3))
    for first in (0x16, 0xB6):
        yield _und(f"15.{first:02x}", f"Format 15, first byte H'{first:02X}, with no custom slave", raw(first, 3))
    for first in (0x26, 0x46, 0x66, 0x86, 0xC6, 0xE6):
        yield _und(f"19.{first:02x}", f"Format 19, first byte H'{first:02X}", raw(first, 3))
    for name, first, op in (("6", 0x4E, 0b0001), ("7", 0xCE, 0b1000)):
        yield Test(f"und.{name}.length", f"Format {name}, op {op:04b}, with the undefined length 10",
                   raw(three(first, op, 1, 0, 2), 3), registers={0: 0x12345678, 1: 1}, issue="OI-4")


UNDEFINED = Group("undefined", "B10: undefined operations in valid formats", tuple(_undefined_tests()))

UNDEFINED_FPU = Group("undef-fpu", "B10: undefined operations for the FPU", tuple(
    [_und(f"12.{op:04b}", f"Format 12, op {op:04b}", raw(three(0xFE, op, 0, 2, 1), 3), fpu=True)
     for op in (0, 2, 3, 4, 5)]
    + [_und(f"11.{op:04b}", f"Format 11, op {op:04b}", raw(three(0xBE, op, 0, 2, 1), 3), trap, fpu=True)
       for op, trap in ((0b0110, "UND"), (0b0111, "UND"), (0b1010, "UND"), (0b1011, "UND"), (0b1110, "UND"),
                        (0b1111, "UND"), (0b0011, "FPU"), (0b1001, "FPU"))]
))

GROUPS: tuple[Group, ...] = (
    BASICS, SHIFTS, DIVISION, EXTENDED, ADDRESSES, EDGES, ERRATA, PSR, BEYOND, ODD, OPERANDS, UNDEFINED, UNDEFINED_FPU)
