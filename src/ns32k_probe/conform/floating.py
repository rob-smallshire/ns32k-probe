"""Floating point, by the NS32081.

Left out, because they can lock up the CPU and FPU (UI85 [pdf 3]): CMPf of a reserved operand, and ROUND, TRUNC
and FLOOR to a byte or word from an immediate. Also left out: an underflow with IEN set and UEN clear, which gives
a wrong result in Rev. D (BUGS89 [pdf 68-70]).
"""
from __future__ import annotations

import struct
from fractions import Fraction

from ns32k_probe.conform import reference as ref
from ns32k_probe.conform import softfloat as sf
from ns32k_probe.conform.integers import SIZES, flags_at, rng, within
from ns32k_probe.conform.model import Case, Group, Test

M32 = 0xFFFFFFFF
FORMATS = ("F", "L")
NAMES = {"F": "single", "L": "double"}
MODES = ("to nearest", "towards zero", "up", "down")
ANY_STATUS = sf.IF | 7                      # what a conversion to an integer falsely reports


def number(value: float, f: str) -> int:
    return int.from_bytes(struct.pack("<f" if f == "F" else "<d", value), "little")


def data(bits: int, f: str) -> bytes:
    return bits.to_bytes(4 if f == "F" else 8, "little")


def in_registers(bits: int, f: str, n: int) -> dict[int, int]:
    return {n + k: word for k, word in enumerate(sf.words(bits, f))}


def sign_mask(f: str, n: int) -> dict[int, int]:
    return {n + (f == "L"): 0x80000000}


def specials(f: str) -> dict[str, int]:
    fraction, exponent = sf.FORMATS[f]
    top = (1 << exponent) - 1
    return {
        "largest": (top - 1) << fraction | (1 << fraction) - 1, "least": 1 << fraction,
        "denormal": 1, "big denormal": (1 << fraction) - 1, "infinity": top << fraction,
        "NaN": top << fraction | 1 << fraction - 1, "minus infinity": 1 << fraction + exponent | top << fraction,
    }


def randoms(f: str, r, spread: int) -> int:
    """A random number, its exponent within `spread` of 0."""
    fraction, exponent = sf.FORMATS[f]
    return (r.getrandbits(1) << fraction + exponent | sf.bias(f) + r.randint(-spread, spread) << fraction
            | r.getrandbits(fraction))


def operand_pairs(op: str, f: str, mode: int) -> list[tuple[int, int]]:
    """Source and destination."""
    r = rng(op, f, mode)
    fraction = sf.FORMATS[f][0]
    one = number(1, f)
    last = float(Fraction(1, 2 ** fraction))
    pairs = [(number(a, f), number(b, f)) for a, b in (
        (1.5, 2.25), (-1.5, 2.25), (3, 1), (3, -1), (10, 1), (-7, 22), (0.5, 0.5), (1, 1),
        # Halfway between two numbers, with an even and an odd last bit, and a little to each side.
        (last / 2, 1), (last / 2, 1 + last), (-last / 2, -1), (last / 2, -1), (last * 0.75, 1), (last / 4, 1))]
    pairs += [(one + 1, one - 1), (one - 1, one - 1), (one - 1, one + 3), (one + 1, one + 1)]
    for spread in (0, 1, 3, 3, 20, 60, 60, 60):
        pairs.append((randoms(f, r, min(spread, 60)), randoms(f, r, min(spread, 60))))
    if op in ("ADD", "SUB"):
        a = randoms(f, r, 3)
        pairs += [(a, a ^ 3 | 1 << sf.width(f) - 1), (a, a ^ 1)]     # most of the digits cancel
    if op == "MUL":
        pairs += [(0, randoms(f, r, 20)), (randoms(f, r, 20), 0)]
    if op == "DIV":
        pairs += [(randoms(f, r, 20), 0)]
    return [(s, d) for s, d in pairs if op != "DIV" or s]


def arithmetic_case(op: str, f: str, s: int, d: int, fsr: int, flags: str = "") -> Case:
    result = sf.arithmetic(op, s, d, f, fsr)
    given = in_registers(s, f, 0) | in_registers(d, f, 2)
    if result.trap:
        return Case(flags=flags, f=given, fsr=fsr, fsr_out=result.fsr, trap="FPU")
    # National doesn't say what sign a zero has.
    zero = result.bits & ~(1 << sf.width(f) - 1) == 0
    return Case(flags=flags, f=given, fsr=fsr, f_out=in_registers(result.bits, f, 2), fsr_out=result.fsr,
                any_f=sign_mask(f, 2) if zero else {})


def arithmetic():
    for op in ("ADD", "SUB", "MUL", "DIV"):
        for f in FORMATS:
            for mode, title in enumerate(MODES):
                cases = [arithmetic_case(op, f, s, d, mode << 7, flags_at(n))
                         for n, (s, d) in enumerate(operand_pairs(op, f, mode))]
                yield Test(f"{op}{f} F0, F2, rounding {title}", f"{op}{f} F0, F2", tuple(cases), fpu=True)


def exceptions():
    for f in FORMATS:
        s = specials(f)
        big, least, two, half, three, one = (s["largest"], s["least"], number(2, f), number(0.5, f), number(3, f),
                                              number(1, f))
        minus = 1 << sf.width(f) - 1
        for op, pairs in (("ADD", [(big, big), (big | minus, big | minus)]), ("SUB", [(big | minus, big)]),
                          ("MUL", [(big, two), (big | minus, big)]), ("DIV", [(half, big), (least, two)])):
            yield Test(f"{op}{f}: overflow traps, and leaves the operand", f"{op}{f} F0, F2", tuple(
                arithmetic_case(op, f, a, b, fsr) for a, b in pairs for fsr in (0, sf.ZERO << 7, sf.UEN)), fpu=True)
        for op, pairs in (("SUB", [(least, least + 1), (least + 5, least)]), ("MUL", [(half, least), (least, least)]),
                          ("DIV", [(big, least), (two, least)])):
            yield Test(f"{op}{f}: underflow gives 0, or traps if UEN is set", f"{op}{f} F0, F2", tuple(
                arithmetic_case(op, f, a, b, fsr) for a, b in pairs for fsr in (0, sf.UEN, sf.UEN | sf.IEN)), fpu=True)
        for op in ("ADD", "SUB", "MUL", "DIV"):
            a, b = (three, one) if op == "DIV" else (one + 1, one + 1 if op == "MUL" else three + 1 << 0)
            if op in ("ADD", "SUB"):
                a, b = number(2.0 ** -60, f), one
            yield Test(f"{op}{f}: an inexact result traps if IEN is set", f"{op}{f} F0, F2", tuple(
                arithmetic_case(op, f, x, y, fsr) for x, y in ((a, b), (one, two))
                for fsr in (sf.IEN, sf.IEN | sf.ZERO << 7, 0)), fpu=True)
            reserved = [s[name] for name in ("denormal", "big denormal", "infinity", "NaN", "minus infinity")]
            yield Test(f"{op}{f}: reserved operands trap", f"{op}{f} F0, F2", tuple(
                arithmetic_case(op, f, x, y, 0) for r in reserved for x, y in ((r, one), (one, r))), fpu=True)
        yield Test(f"DIV{f} by zero", f"DIV{f} F0, F2", tuple(
            arithmetic_case("DIV", f, x, y, 0) for x in (0, minus) for y in (one, three | minus, 0)), fpu=True)
        third = sf.arithmetic("DIV", three, one, f)
        yield Test(f"FSR: IF stays set, and TT is cleared by the next ({f})", f"DIV{f} F0, F2\nSFSR R0\nMOV{f} F0, F4",
                   (Case(f=in_registers(three, f, 0) | in_registers(one, f, 2), r_out={0: third.fsr},
                         f_out=in_registers(third.bits, f, 2) | in_registers(three, f, 4), fsr_out=sf.IF),), fpu=True)


def moves():
    for f in FORMATS:
        n_bytes = 4 if f == "F" else 8
        values = [number(v, f) for v in (0.0, -0.0, 1.0, -2.5)] + [randoms(f, rng("mov", f, k), 60) for k in range(4)]
        # ISR 3-12: MOVf doesn't examine its operand.
        everything = values + list(specials(f).values())
        yield Test(f"MOV{f}: registers, memory and the stack",
                   f"MOV{f} F0, F2\nMOV{f} F2, 5(SB)\nMOV{f} 5(SB), F4\nMOV{f} F4, TOS\nMOV{f} TOS, F6\nMOV{f} 5(SB), 0(FP)",
                   tuple(Case(flags=flags_at(n), f=in_registers(v, f, 0), f_out={
                       k: w for m in (2, 4, 6) for k, w in in_registers(v, f, m).items()},
                       mem_out={21: data(v, f), 32: data(v, f), 64 - n_bytes: data(v, f)})
                       for n, v in enumerate(everything)), fpu=True)
        for op in ("NEG", "ABS"):
            cases = []
            for n, v in enumerate(values):
                result = sf.sign_operation(op, v, f)
                cases.append(Case(flags=flags_at(n), f=in_registers(v, f, 0), mem={20: data(v, f)},
                                  f_out=in_registers(result.bits, f, 2) | in_registers(result.bits, f, 4),
                                  mem_out={33: data(result.bits, f)},
                                  any_f=sign_mask(f, 2) | sign_mask(f, 4) if not v << 1 & (1 << sf.width(f)) - 1 else {}))
            cases = [c for c in cases if not c.any_f or op == "ABS"]
            cases = [Case(**{**c.__dict__, "any_f": {}}) for c in cases]
            yield Test(f"{op}{f}: registers and memory", f"{op}{f} F0, F2\n{op}{f} 4(SB), F4\n{op}{f} F0, 1(FP)",
                       tuple(cases), fpu=True)
            yield Test(f"{op}{f}: reserved operands trap", f"{op}{f} F0, F2", tuple(
                Case(f=in_registers(v, f, 0), fsr_out=sf.TT_INVALID, trap="FPU")
                for v in specials(f).values() if v not in (specials(f)["largest"], specials(f)["least"])), fpu=True)


def conversions():
    for mode, title in enumerate(MODES):
        cases = []
        values = [number(v, "L") for v in (1.0, -1.5, 0.1, -0.1, 1 + 2.0 ** -24, 1 + 3 * 2.0 ** -24, 3.0e30, -1 / 3)]
        values += [randoms("L", rng("movlf", mode, k), 60) for k in range(8)]
        for n, v in enumerate(values):
            result = sf.convert(v, "L", "F", mode << 7)
            cases.append(Case(flags=flags_at(n), f=in_registers(v, "L", 0), fsr=mode << 7, f_out={3: result.bits},
                              fsr_out=result.fsr))
        yield Test(f"MOVLF F0, F3, rounding {title}", "MOVLF F0, F3", tuple(cases), fpu=True)
    s = specials("L")
    limits = []
    for v, fsr in ((number(2.0 ** 128, "L"), 0), (number(-2.0 ** 200, "L"), 0), (s["largest"], 0),
                   (number(2.0 ** -140, "L"), 0), (number(2.0 ** -140, "L"), sf.UEN), (number(0.1, "L"), sf.IEN),
                   ):                       # for reserved operands, see measured.conversions
        result = sf.convert(v, "L", "F", fsr)
        limits.append(Case(f=in_registers(v, "L", 0), fsr=fsr, f_out={} if result.trap else {3: result.bits},
                           fsr_out=result.fsr, trap="FPU" if result.trap else None))
    yield Test("MOVLF: overflow, underflow and inexact", "MOVLF F0, F3", tuple(limits), fpu=True)
    cases = []
    single = specials("F")
    for n, v in enumerate([number(v, "F") for v in (0.0, 1.0, -1.5, 0.1)] + [single["largest"], single["least"]]
                          + [randoms("F", rng("movfl", k), 100) for k in range(8)]):
        result = sf.convert(v, "F", "L")
        cases.append(Case(flags=flags_at(n), f={1: v}, mem={17: data(v, "F")},
                          f_out=in_registers(result.bits, "L", 2), mem_out={40: data(result.bits, "L")}))
    yield Test("MOVFL: register and memory", "MOVFL F1, F2\nMOVFL 1(SB), 8(FP)", tuple(cases), fpu=True)
    yield Test("MOVFL: reserved operands trap", "MOVFL F1, F2", tuple(
        Case(f={1: single[name]}, fsr_out=sf.TT_INVALID, trap="FPU") for name in ("denormal", "infinity", "NaN")), fpu=True)
    for size in SIZES:
        top = 1 << ref.BITS[size] - 1
        values = [0, 1, -1, 5, top - 1, -top, 1 - top]
        if size == "D":
            values += [0x1000001, 0x1000003, -0x1000001, 0x7FFFFFBF, 0x7FFFFFC0]
        for f in FORMATS:
            for mode, title in enumerate(MODES if (size, f) == ("D", "F") else MODES[:1]):
                cases = []
                for n, v in enumerate(values + [ref.signed(rng("movif", size, k).getrandbits(ref.BITS[size]), size)
                                                for k in range(5)]):
                    result = sf.from_integer(v, f, mode << 7)
                    cases.append(Case({0: within(v, size)}, flags_at(n), {19: (v & ref.mask(size)).to_bytes(
                        ref.BYTES[size], "little")}, fsr=mode << 7, fsr_out=result.fsr,
                        f_out=in_registers(result.bits, f, 2) | in_registers(result.bits, f, 4)))
                rounding = f", rounding {title}" if (size, f) == ("D", "F") else ""
                yield Test(f"MOV{size}{f} from a register and from memory{rounding}",
                           f"MOV{size}{f} R0, F2\nMOV{size}{f} 3(SB), F4", tuple(cases), fpu=True)


def to_integers():
    for op in ("ROUND", "TRUNC", "FLOOR"):
        for f in FORMATS:
            for size in SIZES:
                top = 1 << ref.BITS[size] - 1
                values = [0.0, 1.0, -1.0, 0.5, 1.5, 2.5, -0.5, -1.5, -2.5, 0.25, -0.25, 0.75, -0.75, 100.0, 99.4, -99.6]
                values += [top / 2 + 0.5, -top + 0.0] + ([top - 1.0, 0.5 - top] if f == "L" or size != "D" else [])
                cases = []
                for n, v in enumerate(number(v, f) for v in values):
                    # It rounds in its own way, whatever the FSR says.
                    fsr = (n & 3) << 7
                    if op == "TRUNC" and fsr == 0 and v == number(-0.75, f):
                        continue            # the chip doesn't report it as inexact: see measured.conversions
                    result = sf.integer(op, v, f, size, fsr)
                    cases.append(Case(flags=flags_at(n), f=in_registers(v, f, 0), mem={20: data(v, f)}, fsr=fsr,
                                      r_out={0: within(result.bits, size, 0), 1: within(result.bits, size, 1)},
                                      mem_out={41: result.bits.to_bytes(ref.BYTES[size], "little")}, fsr_out=result.fsr,
                                      any_fsr=0 if result.fsr & sf.IF else ANY_STATUS))
                yield Test(f"{op}{f}{size}: registers and memory", f"{op}{f}{size} 4(SB), R1\n{op}{f}{size} F0, 9(FP)\n"
                           f"{op}{f}{size} F0, R0", tuple(cases), fpu=True, source="Rev. D may falsely report an "
                           "inexact result, so the status isn't compared when the result is exact")
            cases = []
            for v in (2.0 ** 31, -2.0 ** 31 - 2.0 ** 10, 1e20, -1e30):
                cases.append(Case(f=in_registers(number(v, f), f, 0), fsr_out=sf.TT_OVERFLOW, trap="FPU"))
            for name in ("infinity", "NaN", "denormal"):
                cases.append(Case(f=in_registers(specials(f)[name], f, 0), fsr_out=sf.TT_INVALID, trap="FPU"))
            cases.append(Case(f=in_registers(number(2.5, f), f, 0), fsr=sf.IEN, fsr_out=sf.IEN | sf.IF | 6, trap="FPU"))
            yield Test(f"{op}{f}D: too large, reserved, and inexact with IEN", f"{op}{f}D F0, R0", tuple(cases), fpu=True)
            small = []
            for size, v in (("B", 128.0), ("B", -129.0), ("W", 32768.0), ("W", -40000.0)):
                small.append((size, Case(f=in_registers(number(v, f), f, 0), fsr_out=sf.TT_OVERFLOW, trap="FPU")))
            for size in ("B", "W"):
                yield Test(f"{op}{f}{size}: too large a number traps", f"{op}{f}{size} F0, R0",
                           tuple(c for s, c in small if s == size), fpu=True)


def comparisons():
    for f in FORMATS:
        r, s = rng("cmpf", f), specials(f)
        minus = 1 << sf.width(f) - 1
        values = [0, minus, number(1, f), number(1, f) + 1, number(-1, f), s["largest"], s["least"], s["largest"] | minus]
        pairs = [(a, b) for a in values for b in values if r.random() < 0.6 or a == b]
        pairs += [(randoms(f, r, 60), randoms(f, r, 60)) for _ in range(6)]
        cases = []
        for n, (a, b) in enumerate(pairs):
            flags = flags_at(n)
            outcome = sf.compare(a, b, f)
            kept = {name: int(name in flags) for name in "CF"} | outcome
            cases.append(Case(flags=flags, f=in_registers(a, f, 0) | in_registers(b, f, 2),
                              flags_out="".join(name for name in "CLFZN" if kept.get(name))))
        yield Test(f"CMP{f} F0, F2", f"CMP{f} F0, F2", tuple(cases), fpu=True)
        cases = [Case(flags=c.flags, mem={17: data(a, f), 33: data(b, f)}, flags_out=c.flags_out)
                 for c, (a, b) in list(zip(cases, pairs))[::4]]
        yield Test(f"CMP{f} 1(SB), 1(FP)", f"CMP{f} 1(SB), 1(FP)", tuple(cases), fpu=True)


def operands():
    for f in FORMATS:
        n_bytes = 4 if f == "F" else 8
        for op in ("ADD", "SUB", "MUL", "DIV"):
            cases = []
            for k in range(6):
                r = rng("places", op, f, k)
                a, b, c, d, e, g = (randoms(f, r, 9) for _ in range(6))
                fsr = 0

                def result(x, y):
                    nonlocal fsr
                    done = sf.arithmetic(op, x, y, f, fsr)
                    fsr = done.fsr
                    return done.bits
                first = result(a, b)                # memory to a register
                second = result(c, d)               # a register to memory
                third = result(number(2.5, f), e)   # an immediate
                fourth = result(g, first)           # from the stack
                cases.append(Case(
                    flags=flags_at(k), f=in_registers(b, f, 0) | in_registers(c, f, 2) | in_registers(e, f, 4),
                    mem={3: data(a, f), 24: data(d, f), 64 - n_bytes: data(g, f)},
                    f_out=in_registers(fourth, f, 0) | in_registers(third, f, 4), mem_out={24: data(second, f)},
                    fsr_out=fsr))
            yield Test(f"{op}{f}: memory, immediate and stack operands",
                       f"{op}{f} -13(SB), F0\n{op}{f} F2, -8(FP)\n{op}{f} 2.5, F4\nADJSPB {n_bytes}\n{op}{f} TOS, F0",
                       tuple(cases), fpu=True)
    yield Test("F registers: singles in the odd and even ones", "\n".join(f"MOVF F{n}, F{n ^ 1}\nADDF F{n}, F{n ^ 1}"
                                                                        for n in (0, 2, 4, 6)),
               (Case(f={n: number(n + 1, "F") for n in range(8)},
                     f_out={n + 1: number(2 * (n + 1), "F") for n in (0, 2, 4, 6)}),), fpu=True)


def status():
    values = (0, 0x1FF, 0x155, 0xFE00, 0xAA28, 0x0180)
    yield Test("LFSR and SFSR: registers", "LFSR R0\nSFSR R1", tuple(
        Case({0: v}, flags_at(n), r_out={1: v}, fsr_out=v) for n, v in enumerate(values)), fpu=True,
        source="bits 9 to 15 are for software: ISR 2-13")
    yield Test("LFSR and SFSR: memory", "LFSR 3(SB)\nSFSR 5(FP)", tuple(
        Case(mem={19: v.to_bytes(4, "little")}, fsr_out=v, mem_out={37: v.to_bytes(4, "little")}) for v in values), fpu=True)


def sequences():
    """A sum of products and a division, each rounded."""
    for f in FORMATS:
        for mode, title in enumerate(MODES):
            cases = []
            for k in range(4):
                r = rng("polynomial", f, mode, k)
                x, *terms = (randoms(f, r, 2) for _ in range(5))
                fsr, total = mode << 7, terms[0]
                for term in terms[1:]:
                    for op, operand in (("MUL", x), ("ADD", term)):
                        done = sf.arithmetic(op, operand, total, f, fsr)
                        fsr, total = done.fsr, done.bits
                done = sf.arithmetic("DIV", x, total, f, fsr)
                n_bytes = 4 if f == "F" else 8
                cases.append(Case(f=in_registers(x, f, 0) | in_registers(terms[0], f, 2), fsr=mode << 7, fsr_out=done.fsr,
                                  mem={16: b"".join(data(t, f) for t in terms[1:])}, f_out=in_registers(done.bits, f, 2)))
            code = "".join(f"MUL{f} F0, F2\nADD{f} {k * n_bytes}(SB), F2\n" for k in range(3)) + f"DIV{f} F0, F2"
            yield Test(f"A polynomial, then a division ({NAMES[f]}), rounding {title}", code, tuple(cases), fpu=True)


GROUPS = (
    Group("fpu-moves", "Floating-point moves and status", tuple([*moves(), *status()])),
    Group("fpu-arithmetic", "Floating-point arithmetic", tuple([*arithmetic(), *operands(), *sequences()])),
    Group("fpu-exceptions", "Floating-point exceptions", tuple(exceptions())),
    Group("fpu-conversions", "Floating-point conversions", tuple([*conversions(), *to_integers()])),
    Group("fpu-compare", "Floating-point comparison", tuple(comparisons())),
)
