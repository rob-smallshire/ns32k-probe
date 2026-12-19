"""Integer instructions: moves, arithmetic, logic, shifts, comparisons, bits, fields and arrays."""
from __future__ import annotations

import random
from itertools import product

from ns32k_probe.conform import reference as ref
from ns32k_probe.conform.machine import ARITHMETIC, TOS, WRITE_ONLY, Machine, at, imm, reg
from ns32k_probe.model import DEFAULT_REGISTER
from ns32k_probe.conform.model import SANDBOX, SB0, Case, Group, Test

M32 = 0xFFFFFFFF
SIZES = ("B", "W", "D")
WORDS = {"B": "bytes", "W": "words", "D": "double words"}
#: Flags to start with. Going through them shows that an instruction leaves alone what it should.
FLAG_SETS = ("", "CLFZN", "C", "LZ", "F", "CN", "ZN", "CLF")


def within(value: int, size: str, n: int = 0) -> int:
    """`value` in the low part of register `n`, whose upper part keeps its standard contents."""
    rest = DEFAULT_REGISTER[n]
    return rest & ~ref.mask(size) & M32 | value & ref.mask(size)


def flags_at(n: int) -> str:
    return FLAG_SETS[n % len(FLAG_SETS)]


def edges(size: str) -> tuple[int, ...]:
    top = 1 << ref.BITS[size] - 1
    return 0, 1, ref.mask(size), top - 1, top


def rng(*key) -> random.Random:
    """Numbers that look random, and are the same in every build."""
    return random.Random(" ".join(map(str, key)))


def pairs(size: str, key: str, extra: int = 11) -> list[tuple[int, int]]:
    r = rng(key, size)
    return list(product(edges(size), repeat=2)) + [(r.getrandbits(ref.BITS[size]), r.getrandbits(ref.BITS[size]))
                                                   for _ in range(extra)]


def decimal_pairs(size: str) -> list[tuple[int, int]]:
    r, digits = rng("decimal", size), ref.BITS[size] // 4
    nines = int("9" * digits, 16)
    some = [0, 1, 9, 0x10, nines, nines - 1, int("5" * digits, 16)]
    return [p for p in product(some, repeat=2)] + [
        tuple(int(str(r.randrange(10 ** digits)), 16) for _ in range(2)) for _ in range(10)]


def operand_pairs(op: str, size: str) -> list[tuple[int, int]]:
    if op in ("ADDP", "SUBP"):
        return decimal_pairs(size)
    if op in WRITE_ONLY:
        r = rng(op, size)
        values = [*edges(size), edges(size)[4] + 1, 0x7E, *(r.getrandbits(ref.BITS[size]) for _ in range(9))]
        return [(v, r.getrandbits(ref.BITS[size])) for v in values]
    found = pairs(size, op)
    if op in ("QUO", "REM", "DIV", "MOD"):
        lowest = 1 << ref.BITS[size] - 1
        small = [(s & ref.mask(size), d & ref.mask(size)) for s in (3, -3, 7, 100) for d in (10, -10, 9, -9, 2, -100)]
        # Division by zero is tested with the traps, and the lowest number by -1 with the quirks.
        found = [(s, d) for s, d in found + small if s and (s, d) != (ref.mask(size), lowest)]
    return found


# ---------------------------------------------------------------------------------------
# Instructions with a source and a destination

def register_test(op: str, size: str) -> Test:
    cases = []
    with_carry = ARITHMETIC.get(op, (None, False))[1]
    for n, (s, d) in enumerate(operand_pairs(op, size)):
        for flags in (("", "C") if with_carry else (flags_at(n),)):
            m = Machine(Case({0: within(s, size), 1: within(d, size, 1)}, flags))
            m.two(op, size, reg(0), reg(1))
            cases.append(m.outcome())
    return Test(f"{op}{size} R0, R1", f"{op}{size} R0, R1", tuple(cases))


def places(op: str, size: str, case_values, n: int) -> tuple[str, Case]:
    """The same operation with operands everywhere but registers: memory at even and odd addresses, an immediate
    and the stack."""
    s, d, immediate = case_values
    size_bytes = ref.BYTES[size]

    def data(value):
        return value.to_bytes(size_bytes, "little")
    memory = {4: data(d[0]), 13: data(s[1]), 25: data(d[2]), 33: data(s[3]), 38: data(d[3]), 56: data(s[4]),
              56 + size_bytes: data(d[5])}
    case = Case({0: within(s[0], size), 1: within(d[1], size, 1), 2: within(d[4], size, 2)}, flags_at(n), memory)
    steps = [(reg(0), at(4)), (at(13), reg(1)), (imm(immediate, size), at(25, "@")), (at(33, "FP"), at(38, "FP")),
             (TOS, reg(2)), (reg(0), TOS)]
    m = Machine(case)
    m.sp -= 8
    for src, dest in steps:
        m.two(op, size, src, dest)
    text = "ADJSPB 8\n" + "\n".join(f"{op}{size} {a.text}, {b.text}" for a, b in steps)
    return text, m.outcome()


def places_test(op: str, size: str) -> Test:
    r = rng("places", op, size)
    valid = operand_pairs(op, size)
    immediate = r.choice([s for s, _ in valid if s not in (0, 1)])
    texts, cases = set(), []
    for n in range(8):
        chosen = [r.choice(valid) for _ in range(6)]
        if op in ("QUO", "REM", "DIV", "MOD"):
            lowest = 1 << ref.BITS[size] - 1
            while immediate in (0, ref.mask(size)) or any(c[1] == lowest for c in chosen):
                immediate, chosen = r.choice(valid)[0], [r.choice(valid) for _ in range(6)]
        text, case = places(op, size, ([c[0] for c in chosen], [c[1] for c in chosen], immediate), n)
        texts.add(text)
        cases.append((text, case))
    # One kernel has one immediate, so keep the cases that share the last.
    last = cases[-1][0]
    return Test(f"{op}{size}: memory, immediate and stack operands", last, tuple(c for t, c in cases if t == last))


def two_operand(*ops: str) -> list[Test]:
    return [make(op, size) for op in ops for size in SIZES for make in (register_test, places_test)]


# ---------------------------------------------------------------------------------------
# Moves

def quick_moves():
    for size in SIZES:
        for first, title in ((-8, "-8 to -1"), (0, "0 to 7")):
            values = range(first, first + 8)
            case = Case(flags="CLFZN",
                        r_out={n: within(v, size, n) for n, v in enumerate(values)})
            yield Test(f"MOVQ{size} {title} to R0 to R7", "\n".join(f"MOVQ{size} {v}, R{n}" for n, v in enumerate(values)),
                       (case,))


def extended_moves():
    for op in ("MOVX", "MOVZ"):
        for a, b in (("B", "W"), ("B", "D"), ("W", "D")):
            cases = []
            for n, value in enumerate((0, 1, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x1234, 0xFEDC)):
                small = value & ref.mask(a)
                result = ref.signed(small, a) if op == "MOVX" else small
                case = Case({0: value | 0x5A5A0000}, flags_at(n),
                            {9: small.to_bytes(ref.BYTES[a], "little")})
                m = Machine(case)
                m.write(reg(1), result, b)
                m.write(reg(2), result, b)
                m.write(at(20), result, b)
                m.write(at(31), result, b)
                m.write(TOS, result, b)
                cases.append(m.outcome())
            name = f"{op}{a}{b}"
            yield Test(f"{name}: registers, memory and the stack",
                       f"{name} R0, R1\n{name} {at(9).text}, R2\n{name} R0, {at(20).text}\n"
                       f"{name} {at(9).text}, {at(31).text}\n{name} R0, TOS", tuple(cases))


# ---------------------------------------------------------------------------------------
# Arithmetic with its own shape

def quick_adds():
    for size in SIZES:
        for first, title in ((-8, "-8 to -1"), (0, "0 to 7")):
            cases = []
            starts = [edges(size)] + [[rng("addq", size, n).getrandbits(32)] * 5 for n in range(3)]
            for n in range(8):
                start = starts[n % 4][n % 5] if n < 4 else edges(size)[n - 4]
                m = Machine(Case({k: within(start + k, size, k) for k in range(8)}, flags_at(n)))
                for k, v in enumerate(range(first, first + 8)):
                    m.two("ADD", size, imm(v, size), reg(k))
                cases.append(m.outcome())
            yield Test(f"ADDQ{size} {title} to R0 to R7", "\n".join(
                f"ADDQ{size} {v}, R{k}" for k, v in enumerate(range(first, first + 8))), tuple(cases))


def flag_by_flag(op: str, size: str) -> Test:
    """The flags after each of several additions, one by one."""
    values = edges(size) + (0x7E,)
    cases = []
    for n in range(6):
        m = Machine(Case({k: within(values[(n + k) % 6], size, k) for k in range(4)} | {7: within(values[n], size, 7)},
                         flags_at(n)))
        for k in range(4):
            m.two(op, size, reg(7), reg(k))
            m.write(reg(k + 4 if k < 3 else 7), m.psr(), "B")
        cases.append(m.outcome())
    code = "\n".join(f"{op}{size} R7, R{k}\nSPRB UPSR, R{k + 4 if k < 3 else 7}" for k in range(4))
    return Test(f"{op}{size}: the flags after each of four in a row", code, tuple(cases))


def extended_multiply():
    for size in SIZES:
        bits, n_bytes = ref.BITS[size], ref.BYTES[size]
        cases, memory_cases = [], []
        for n, (s, d) in enumerate(pairs(size, "MEI", 9)):
            product_ = s * d
            cases.append(Case({0: within(s, size), 2: within(d, size, 2)}, flags_at(n), r_out={
                2: within(product_, size, 2), 3: within(product_ >> bits, size, 3)}))
            if n % 4 == 0:
                memory_cases.append(Case({0: within(s, size)}, flags_at(n), {20: d.to_bytes(n_bytes, "little")},
                                         mem_out={20: product_.to_bytes(2 * n_bytes, "little")}))
        yield Test(f"MEI{size} R0, R2: a product of twice the length", f"MEI{size} R0, R2", tuple(cases))
        yield Test(f"MEI{size} R0, 4(SB)", f"MEI{size} R0, 4(SB)", tuple(memory_cases))


def extended_divide():
    for size in SIZES:
        bits, n_bytes = ref.BITS[size], ref.BYTES[size]
        r = rng("DEI", size)
        cases, memory_cases = [], []
        chosen = [(1, 0), (1, ref.mask(size)), (ref.mask(size), 0), (ref.mask(size), ref.mask(size)),
                  (ref.mask(size), (ref.mask(size) - 1) << bits | ref.mask(size)), (10, 99),
                  (1 << bits - 1, (1 << 2 * bits - 1) - 1), (3, 2 << bits), (3, (2 << bits) + ref.mask(size))]
        for _ in range(16):
            divisor = r.getrandbits(r.randint(2, bits)) or 5
            chosen.append((divisor, r.randrange(divisor) << bits | r.getrandbits(bits)))
        for n, (divisor, dividend) in enumerate(chosen):
            quotient, remainder = divmod(dividend, divisor)
            if quotient > ref.mask(size):
                raise ValueError("a quotient that doesn't fit belongs with the quirks")
            cases.append(Case(
                {0: within(divisor, size), 2: within(dividend, size, 2), 3: within(dividend >> bits, size, 3)}, flags_at(n),
                r_out={2: within(remainder, size, 2), 3: within(quotient, size, 3)}))
            if n % 3 == 0:
                memory_cases.append(Case(
                    {0: within(divisor, size)}, flags_at(n), {20: dividend.to_bytes(2 * n_bytes, "little")},
                    mem_out={20: (quotient << bits | remainder).to_bytes(2 * n_bytes, "little")}))
        yield Test(f"DEI{size} R0, R2: quotient in R3, remainder in R2", f"DEI{size} R0, R2", tuple(cases))
        yield Test(f"DEI{size} R0, 4(SB)", f"DEI{size} R0, 4(SB)", tuple(memory_cases))


def long_arithmetic():
    """Carries from one instruction to the next."""
    r = rng("long")
    for op, title in (("ADD", "ADDD and ADDCD: 64-bit addition"), ("SUB", "SUBD and SUBCD: 64-bit subtraction")):
        cases = []
        for a, b in [(M32, 1), ((1 << 64) - 1, 1), (1, 0), (1 << 63, 1 << 63), (1 << 32, M32)] + [
                (r.getrandbits(64), r.getrandbits(64)) for _ in range(8)]:
            m = Machine(Case({0: a & M32, 1: a >> 32, 2: b & M32, 3: b >> 32}))
            m.two(op, "D", reg(0), reg(2))
            m.two(op + "C", "D", reg(1), reg(3))
            cases.append(m.outcome())
        yield Test(title, f"{op}D R0, R2\n{op}CD R1, R3", tuple(cases))
    cases = []
    for _ in range(6):
        values = [int(str(r.randrange(10 ** 8)), 16) for _ in range(4)]
        m = Machine(Case(dict(enumerate(values)), "CLFZN"))
        m.flags["C"] = 0
        m.two("ADDP", "D", reg(0), reg(2))
        m.two("ADDP", "D", reg(1), reg(3))
        cases.append(m.outcome())
    yield Test("ADDPD twice: 16-digit decimal addition", "BICPSRB 1\nADDPD R0, R2\nADDPD R1, R3", tuple(cases))


# ---------------------------------------------------------------------------------------
# Comparisons and conditions

def comparisons():
    for size in SIZES:
        cases = []
        for n, (a, b) in enumerate(pairs(size, "CMP")):
            m = Machine(Case({0: within(a, size), 1: within(b, size, 1)}, flags_at(n)))
            m.compare(size, reg(0), reg(1))
            cases.append(m.outcome())
        yield Test(f"CMP{size} R0, R1", f"CMP{size} R0, R1", tuple(cases))
    for size in SIZES:
        n_bytes = ref.BYTES[size]
        immediate = {"B": 0x80, "W": 0x8001, "D": 0x80000001}[size]
        steps = [(reg(0), at(4)), (at(13), reg(1)), (imm(immediate, size), at(25, "@")), (reg(1), imm(immediate, size)),
                 (at(33, "FP"), at(38, "FP")), (TOS, TOS)]
        r, cases = rng("cmp places", size), []
        pool = [*edges(size), immediate, immediate - 1]
        for n in range(10):
            memory = {o: r.choice(pool).to_bytes(n_bytes, "little") for o in (4, 13, 25, 33, 38, 56, 56 + n_bytes)}
            m = Machine(Case({0: within(r.choice(pool), size), 1: within(r.choice(pool), size, 1)}, flags_at(n), memory))
            m.sp -= 8
            for k, (a, b) in enumerate(steps):
                m.compare(size, a, b)
                m.write(reg(k + 2), m.psr(), "B")
            cases.append(m.outcome())
        yield Test(f"CMP{size}: memory, immediate and stack operands", "ADJSPB 8\n" + "\n".join(
            f"CMP{size} {a.text}, {b.text}\nSPRB UPSR, R{k + 2}" for k, (a, b) in enumerate(steps)), tuple(cases))
    for size in SIZES:
        for first, title in ((-8, "-8 to -1"), (0, "0 to 7")):
            cases = []
            starts = (0, -1, -8, -5, 3, 7, 1 << ref.BITS[size] - 1, 100)
            for n, start in enumerate(starts):
                m = Machine(Case({k: within(start, size, k) for k in range(8)}, flags_at(n)))
                for k, v in enumerate(range(first, first + 8)):
                    m.compare(size, imm(v, size), reg(k))
                    m.write(reg(k), m.psr(), "B")
                cases.append(m.outcome())
            yield Test(f"CMPQ{size} {title} with R0 to R7", "\n".join(
                f"CMPQ{size} {v}, R{k}\nSPRB UPSR, R{k}" for k, v in enumerate(range(first, first + 8))), tuple(cases))


def all_flags():
    for bits in range(32):
        yield "".join(name for k, name in enumerate("CLFZN") if bits >> k & 1)


def conditions():
    for name, holds in ref.CONDITIONS.items():
        sets, branches = [], []
        for flags in all_flags():
            true = int(bool(holds({f: f in flags for f in "CLFZN"})))
            sets.append(Case(flags=flags,
                             r_out={0: within(true, "B"), 1: within(true, "W", 1), 2: true}))
            branches.append(Case({0: 5}, flags, r_out={} if true else {0: 1}))
        yield Test(f"S{name}B, S{name}W and S{name}D with every set of flags",
                   f"S{name}B R0\nS{name}W R1\nS{name}D R2", tuple(sets))
        yield Test(f"B{name} with every set of flags", f"B{name} {{t}}x\nMOVQD 1, R0\n{{t}}x:", tuple(branches))
    cases = []
    for flags in ("Z", "", "CLFZN", "LN"):
        z = int("Z" in flags)
        m = Machine(Case(flags=flags))
        m.store(SB0, z, 1)
        m.store(SB0 + 5, z, 2)
        m.store(SB0 + 9, z, 4)
        m.write(TOS, z, "W")
        cases.append(m.outcome())
    yield Test("Scond to memory and the stack", "SEQB 0(SB)\nSEQW 5(SB)\nSEQD 9(SB)\nSEQW TOS", tuple(cases))


# ---------------------------------------------------------------------------------------
# Shifts

def shifts():
    for op in ("ASH", "LSH", "ROT"):
        for size in SIZES:
            bits = ref.BITS[size]
            cases = []
            values = [1, 1 << bits - 1, ref.mask(size) // 3 * 2, rng(op, size).getrandbits(bits) | 1]
            for n, count in enumerate(dict.fromkeys([0, 1, 2, 4, bits // 2, bits - 1, -1, -3, -bits // 2, 1 - bits])):
                for k, value in enumerate(values):
                    m = Machine(Case({0: within(count, "B"), 1: within(value, size, 1)}, flags_at(n + k)))
                    m.shift(op, size, reg(0), reg(1))
                    cases.append(m.outcome())
            yield Test(f"{op}{size} R0, R1 by counts within the length", f"{op}{size} R0, R1", tuple(cases))
    for op in ("ASH", "LSH", "ROT"):
        for size in SIZES:
            n_bytes, r, cases = ref.BYTES[size], rng("shift places", op, size), []
            limit = ref.BITS[size] - 1
            # Not a shift to TOS: that is one of Rev. N's faults, and has a test of its own.
            steps = [(reg(0), at(4)), (at(12), reg(1)), (imm(3, "B"), at(25, "@")), (imm(-5, "B"), reg(2)),
                     (at(33, "FP"), at(38, "FP")), (TOS, reg(3))]
            for n in range(8):
                def value():
                    return r.getrandbits(ref.BITS[size])

                def count():
                    return r.randint(-limit, limit) & 0xFF
                memory = {4: value().to_bytes(n_bytes, "little"), 12: bytes([count()]),
                          25: value().to_bytes(n_bytes, "little"), 33: bytes([count()]),
                          38: value().to_bytes(n_bytes, "little"), 56: bytes([count()])}
                m = Machine(Case({0: within(count(), "B"), 1: within(value(), size, 1), 2: within(value(), size, 2),
                                  3: within(value(), size, 3)}, flags_at(n), memory))
                m.sp -= 8
                for count_operand, dest in steps:
                    m.shift(op, size, count_operand, dest)
                cases.append(m.outcome())
            yield Test(f"{op}{size}: memory and immediate operands, counts from TOS", "ADJSPB 8\n" + "\n".join(
                f"{op}{size} {a.text}, {b.text}" for a, b in steps), tuple(cases))


# ---------------------------------------------------------------------------------------
# Single bits. The base of a memory operand is FP, in the middle of the sandbox.

BIT_OPERATIONS = {"TBIT": lambda v, b: v, "SBIT": lambda v, b: v | b, "CBIT": lambda v, b: v & ~b,
                  "IBIT": lambda v, b: v ^ b, "SBITI": lambda v, b: v | b, "CBITI": lambda v, b: v & ~b}


def bits():
    for op, change in BIT_OPERATIONS.items():
        for size in SIZES:
            r = rng(op, size)
            base = r.getrandbits(32)
            cases = []
            for n, offset in enumerate((0, 1, 7, 8, 15, 16, 23, 30, 31)):
                for value in (base, ~base & M32):
                    old = value >> offset & 1
                    m = Machine(Case({0: within(offset, size), 1: value}, flags_at(n)))
                    m.r[1] = change(value, 1 << offset)
                    m.flags["F"] = old
                    cases.append(m.outcome())
            # ISR 4: the bit offset has the operation's length; a register holds bits 0 to 31.
            yield Test(f"{op}{size} R0, R1: each flag and bit", f"{op}{size} R0, R1", tuple(cases))
            cases = []
            offsets = [0, 7, 8, 63, 100, 127, -1, -8, -9, -128]
            if size != "B":
                offsets += [200, 255, -200, -256]
            for n, offset in enumerate(offsets):
                m = Machine(Case({0: within(offset, size)}, flags_at(n),
                                 {32 + (offset >> 3): bytes([r.getrandbits(8)])}))
                address = SANDBOX + 32 + (offset >> 3)
                old = m.load(address, 1)
                m.store(address, change(old, 1 << (offset & 7)), 1)
                m.flags["F"] = old >> (offset & 7) & 1
                cases.append(m.outcome())
            yield Test(f"{op}{size} R0, 0(FP): offsets before and after the base", f"{op}{size} R0, 0(FP)", tuple(cases))
    cases = []
    for byte in (0x5A, 0xA5):
        m = Machine(Case(mem={32: bytes([byte, byte])}))
        for k in range(8):
            m.write(reg(k), byte >> k & 1, "B")
        m.flags["F"] = byte >> 7 & 1
        cases.append(m.outcome())
    yield Test("TBITB with immediate offsets 0 to 7", "\n".join(f"TBITB {k}, 0(FP)\nSFSB R{k}" for k in range(8)),
               tuple(cases))


def find_first():
    for size in SIZES:
        n_bits, cases = ref.BITS[size], []
        r = rng("FFS", size)
        for n, (base, start) in enumerate(
                [(0, 0), (ref.mask(size), 0), (1, 0), (1 << n_bits - 1, 0), (1 << n_bits - 1, n_bits - 1),
                 (0x21, 1), (0x21, 5), (0x21, 6), (ref.mask(size), n_bits - 1)]
                + [(r.getrandbits(n_bits) & r.getrandbits(n_bits), r.randrange(n_bits)) for _ in range(12)]):
            found, f = ref.ffs(base, start, size)
            m = Machine(Case({0: within(start, "B"), 1: within(base, size, 1)}, flags_at(n)))
            m.write(reg(0), found, "B")
            m.flags["F"] = f
            cases.append(m.outcome())
        yield Test(f"FFS{size} R1, R0", f"FFS{size} R1, R0", tuple(cases))
        memory_cases = []
        for case in cases[::4]:
            start, base = case.r[0] & 0xFF, case.r[1] & ref.mask(size)
            found, f = ref.ffs(base, start, size)
            m = Machine(Case(flags=case.flags, mem={21: base.to_bytes(ref.BYTES[size], "little"), 40: bytes([start])}))
            m.store(SANDBOX + 40, found, 1)
            m.flags["F"] = f
            memory_cases.append(m.outcome())
        yield Test(f"FFS{size} 5(SB), 8(FP)", f"FFS{size} 5(SB), 8(FP)", tuple(memory_cases))


# ---------------------------------------------------------------------------------------
# Bit fields

def fields():
    for size in SIZES:
        r = rng("EXT", size)
        for length in (1, 5, 8, 13, 20, 32):
            cases = []
            for n in range(6):
                offset = r.randint(0, 32 - length)
                value = r.getrandbits(32)
                m = Machine(Case({1: offset, 2: value}, flags_at(n)))
                m.write(reg(0), ref.extract(value, offset, length, size), size)
                cases.append(m.outcome())
            yield Test(f"EXT{size} R1, R2, R0, {length}", f"EXT{size} R1, R2, R0, {length}", tuple(cases))
        for length in (3, 11, 25):
            cases = []
            for n, offset in enumerate((0, 7, 13, 50, 101, -1, -30, -128)):
                memory = bytes(r.getrandbits(8) for _ in range(64))
                m = Machine(Case({1: offset & M32}, flags_at(n), {0: memory}))
                field = ref.extract(int.from_bytes(memory, "little"), 256 + offset, length, size)
                m.write(reg(0), field, size)
                cases.append(m.outcome())
            yield Test(f"EXT{size} R1, 0(FP), R0, {length}", f"EXT{size} R1, 0(FP), R0, {length}", tuple(cases))
    for size in SIZES:
        r = rng("INS", size)
        for length in (1, 5, 8, 13, 20, 32):
            cases = []
            for n in range(6):
                offset = r.randint(0, 32 - length)
                value, source = r.getrandbits(32), r.getrandbits(32)
                m = Machine(Case({1: offset, 2: value, 0: source}, flags_at(n)))
                m.r[2] = ref.insert(value, offset, length, source, size)
                cases.append(m.outcome())
            yield Test(f"INS{size} R1, R0, R2, {length}", f"INS{size} R1, R0, R2, {length}", tuple(cases))
        for length in (3, 11, 25):
            cases = []
            for n, offset in enumerate((0, 7, 13, 50, 101, -1, -30, -128)):
                source = r.getrandbits(32)
                m = Machine(Case({1: offset & M32, 0: source}, flags_at(n)))
                whole = ref.insert(int.from_bytes(m.memory, "little"), 256 + offset, length, source, size)
                m.memory = bytearray(whole.to_bytes(64, "little"))
                cases.append(m.outcome())
            yield Test(f"INS{size} R1, R0, 0(FP), {length}", f"INS{size} R1, R0, 0(FP), {length}", tuple(cases))


def short_fields():
    forms = ((0, 1), (7, 1), (3, 5), (0, 8), (4, 12), (7, 18), (5, 20), (0, 25), (7, 25), (0, 32))
    for size in SIZES:
        r = rng("EXTS", size)
        for part in (forms[:5], forms[5:]):
            cases = []
            for n in range(5):
                value = r.getrandbits(32)
                memory = r.getrandbits(40)
                m = Machine(Case({7: value}, flags_at(n), {19: memory.to_bytes(5, "little")}))
                code = []
                for k, (offset, length) in enumerate(part):
                    code.append(f"EXTS{size} 3(SB), R{k}, {offset}, {length}")
                    m.write(reg(k), ref.extract(memory, offset, length, size), size)
                offset, length = part[3]
                code.append(f"EXTS{size} R7, R6, {min(offset, 32 - length)}, {length}")
                m.write(reg(6), ref.extract(value, min(offset, 32 - length), length, size), size)
                cases.append(m.outcome())
            names = ", ".join(f"{o}:{n}" for o, n in part)
            yield Test(f"EXTS{size} of the fields {names}", "\n".join(code), tuple(cases))
    for size in SIZES:
        r = rng("INSS", size)
        for part in (forms[:5], forms[5:]):
            cases = []
            for n in range(5):
                m = Machine(Case({k: r.getrandbits(32) for k in range(8)}, flags_at(n)))
                code = []
                for k, (offset, length) in enumerate(part):
                    place = 3 + 9 * k
                    code.append(f"INSS{size} R{k}, {place - 16}(SB), {offset}, {length}")
                    old = m.load(SANDBOX + place, 5)
                    m.store(SANDBOX + place, ref.insert(old, offset, length, m.r[k], size), 5)
                offset, length = part[2]
                offset = min(offset, 32 - length)
                code.append(f"INSS{size} R0, R7, {offset}, {length}")
                m.r[7] = ref.insert(m.r[7], offset, length, m.r[0], size)
                cases.append(m.outcome())
            names = ", ".join(f"{o}:{n}" for o, n in part)
            yield Test(f"INSS{size} to the fields {names}", "\n".join(code), tuple(cases))
    cases = []
    for n, offset in enumerate((0, 5, 100, -1, 0x1234, -0x1234)):
        cases.append(Case({1: offset & M32, 3: 0x2000}, flags_at(n), r_out={
            0: 8 * 0x2000 + offset, 2: 8 * (SB0 + 4) + offset, 4: 8 * (0x2000 + 100) + offset}))
    yield Test("CVTP: a bit's address", "CVTP R1, R3, R0\nCVTP R1, 4(SB), R2\nCVTP R1, 100(R3), R4", tuple(cases))


# ---------------------------------------------------------------------------------------
# Arrays

def arrays():
    for size in SIZES:
        n_bytes, cases = ref.BYTES[size], []
        low_end = -(1 << ref.BITS[size] - 1)
        for n, (upper, lower, value) in enumerate(
                ((10, 1, 1), (10, 1, 10), (10, 1, 5), (10, 1, 11), (10, 1, 0), (10, 1, -1), (-1, -10, -10), (-1, -10, -1),
                 (-1, -10, 0), (-1, -10, -11), (5, 5, 5), (100, -100, 27), (-low_end - 1, 0, -low_end - 1),
                 (0, low_end, low_end))):
            if size != "D" and lower < 0 <= value <= upper:
                continue                    # the chip doesn't do what the manual says: see measured.checks
            inside = lower <= value <= upper
            memory = b"".join((v & ref.mask(size)).to_bytes(n_bytes, "little") for v in (upper, lower))
            m = Machine(Case({1: within(value, size, 1)}, flags_at(n), {20: memory}))
            m.flags["F"] = int(not inside)
            if inside:
                m.r[0] = value - lower & M32
            cases.append(m.outcome() if inside else m.outcome(any_r=(0,)))
        yield Test(f"CHECK{size} R0, 4(SB), R1", f"CHECK{size} R0, 4(SB), R1", tuple(cases))
    for size in SIZES:
        cases, r = [], rng("INDEX", size)
        for n in range(12):
            accum = r.getrandbits(r.choice((4, 10, 32)))
            length = [0, 1, 16, ref.mask(size)][n] if n < 4 else r.getrandbits(ref.BITS[size])
            index = [0, 1, 3, ref.mask(size)][n] if n < 4 else r.getrandbits(ref.BITS[size])
            m = Machine(Case({0: accum, 1: within(length, size, 1), 2: within(index, size, 2), 3: 3}, flags_at(n),
                             {20: length.to_bytes(ref.BYTES[size], "little"), 41: index.to_bytes(ref.BYTES[size], "little")}))
            m.r[0] = accum * (length + 1) + index & M32
            m.r[3] = 3 * (length + 1) + index & M32
            cases.append(m.outcome())
        yield Test(f"INDEX{size}: registers and memory", f"INDEX{size} R0, R1, R2\nINDEX{size} R3, 4(SB), 9(FP)",
                   tuple(cases))


# ---------------------------------------------------------------------------------------
# Sequences: what one instruction leaves, the next one uses

def sequences():
    for seed in range(24):
        r = rng("sequence", seed)
        code, steps = [], []
        divisors = ("QUO", "REM", "DIV", "MOD")
        for _ in range(16):
            size = r.choice(SIZES)
            op = r.choice(["MOV", "ADD", "ADDC", "SUB", "SUBC", "NEG", "ABS", "MUL", "AND", "OR", "XOR", "BIC", "COM",
                           "NOT", "CMP", "ASH", "LSH", "ROT", "SPR", "QUO", "MOD"])
            operands = [reg(r.randrange(8)), at(r.randrange(0, 56)), at(r.randrange(16, 60), "FP")]
            dest = r.choice(operands[:2])
            if op in ("ASH", "LSH", "ROT"):
                limit = ref.BITS[size] - 1
                steps.append((op, size, imm(r.randint(-limit, limit), "B"), dest))
            elif op in divisors:
                steps.append((op, size, imm(r.randint(2, 100), size), dest))
            else:
                src = r.choice(operands + [imm(r.getrandbits(ref.BITS[size]), size)])
                steps.append((op, size, src, dest))
        for op, size, src, dest in steps:
            code.append(f"SPRB UPSR, {dest.text}" if op == "SPR" else f"{op}{size} {src.text}, {dest.text}")
        cases = []
        for n in range(4):
            m = Machine(Case({k: r.getrandbits(32) for k in range(8)}, flags_at(n)))
            for op, size, src, dest in steps:
                if op == "SPR":
                    m.write(dest, m.psr(), "B")
                elif op == "CMP":
                    m.compare(size, src, dest)
                elif op in ("ASH", "LSH", "ROT"):
                    m.shift(op, size, src, dest)
                else:
                    m.two(op, size, src, dest)
            cases.append(m.outcome())
        yield Test(f"A sequence of 16 instructions, number {seed + 1}", "\n".join(code), tuple(cases))


GROUPS = (
    Group("moves", "Moving data", tuple([*two_operand("MOV"), *quick_moves(), *extended_moves()])),
    Group("add", "Addition and subtraction", tuple(
        [*two_operand("ADD", "ADDC", "SUB", "SUBC", "NEG", "ABS"), *quick_adds(),
         *(flag_by_flag(op, size) for op in ("ADD", "SUB", "ADDC", "SUBC") for size in SIZES), *long_arithmetic()])),
    Group("multiply", "Multiplication and division", tuple(
        [*two_operand("MUL", "QUO", "REM", "DIV", "MOD"), *extended_multiply(), *extended_divide()])),
    Group("decimal", "Packed decimal", tuple(two_operand("ADDP", "SUBP"))),
    Group("logic", "Logic", tuple(two_operand("AND", "OR", "XOR", "BIC", "COM", "NOT"))),
    Group("shift", "Shifts", tuple(shifts())),
    Group("compare", "Comparison", tuple(comparisons())),
    Group("conditions", "Conditions", tuple(conditions())),
    Group("bits", "Single bits", tuple([*bits(), *find_first()])),
    Group("fields", "Bit fields", tuple([*fields(), *short_fields()])),
    Group("arrays", "Arrays", tuple(arrays())),
)
SEQUENCES = Group("sequences", "Sequences of instructions", tuple(sequences()))
