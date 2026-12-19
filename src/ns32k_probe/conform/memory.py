"""Addressing modes, strings and blocks."""
from __future__ import annotations

from ns32k_probe.conform import reference as ref
from ns32k_probe.conform.integers import FLAG_SETS, flags_at, rng, within
from ns32k_probe.conform.machine import Machine, Operand, reg
from ns32k_probe.conform.model import FP0, SANDBOX, SB0, SP0, TRANSLATION, Case, Group, Test, translate

M32 = 0xFFFFFFFF


def double(value: int) -> bytes:
    return (value & M32).to_bytes(4, "little")


# ---------------------------------------------------------------------------------------
# Addressing modes. Each test uses one mode to read, to write, to change memory, and with ADDR.

def mode_test(title: str, places: list[tuple[dict, dict, int]], *texts: str, before: str = "", source: str = "") -> Test:
    """`texts` are operands that all name the same address in a case; `places` gives each case's registers, memory
    and the sandbox offset that they name. R4 to R7 are the instructions' own."""
    codes, cases = [], []
    for n, (registers, memory, offset) in enumerate(places):
        code = [before] if before else []
        m = Machine(Case(registers | {4: 0x13579BDF, 7: 0x2468ACE0}, flags_at(n), memory))
        for text in texts:
            o = Operand(text, address=SANDBOX + offset)
            for size, k in (("D", 5), ("W", 6), ("B", 6)):
                m.two("MOV", size, o, reg(k))
                code.append(f"MOV{size} {text}, R{k}")
            m.two("ADD", "W", reg(4), o)
            code.append(f"ADDW R4, {text}")
            m.two("XOR", "D", o, reg(7))
            code.append(f"XORD {text}, R7")
            m.two("MOV", "B", reg(7), o)
            code.append(f"MOVB R7, {text}")
            m.r[4] = SANDBOX + offset
            code.append(f"ADDR {text}, R4")
        codes.append("\n".join(code))
        cases.append(m.outcome())
    if len(set(codes)) != 1:
        raise ValueError(f"{title}: the cases need different code")
    return Test(title, codes[0], tuple(cases), source=source)


def modes():
    yield mode_test("Register relative, with displacements of 1, 2 and 4 bytes",
                    [({3: SANDBOX + o}, {}, o + 4) for o in (8, 21, 30)], "4(R3)", "4:W(R3)", "4:D(R3)")
    yield mode_test("Register relative, with negative displacements",
                    [({3: SANDBOX + o + 64}, {}, o) for o in (8, 21, 30)], "-64(R3)", "-64:W(R3)", "-64:D(R3)")
    yield mode_test("Register relative, at the ends of a 1-byte displacement",
                    [({3: SANDBOX + 20 - 63, 2: SANDBOX + 20 + 64}, {}, 20)], "63(R3)", "-64(R2)")
    yield mode_test("Register relative, at the ends of a 2-byte displacement",
                    [({3: SANDBOX + 8192, 2: SANDBOX + 20 - 8171 & M32, 1: SANDBOX + 20 - 64, 0: SANDBOX + 20 + 65}, {}, 20)],
                    "-8172(R3)", "8171(R2)", "64(R1)", "-65(R0)")
    yield mode_test("Register relative, with large 4-byte displacements",
                    [({3: 0x700000, 2: SANDBOX + 20 - 0x7FFFFF & M32, 1: SANDBOX + 20 + 8193}, {}, 20)],
                    f"{SANDBOX + 20 - 0x700000}(R3)", "8388607(R2)", "-8193(R1)")
    for base, start in (("FP", FP0), ("SB", SB0)):
        yield mode_test(f"Relative to {base}, with each length of displacement", [({}, {}, 25)],
                        *(f"{SANDBOX + 25 - start}{a}({base})" for a in ("", ":W", ":D")))
    yield mode_test("Relative to SP, with each length of displacement", [({}, {}, 25)],
                    *(f"{SANDBOX + 25 - SP0}{a}(SP)" for a in ("", ":W", ":D")))
    for base, start, where in (("FP", FP0, 44), ("SB", SB0, 4), ("SP", SP0, 52)):
        yield mode_test(f"Memory relative, through {base}",
                        [({}, {where: double(SANDBOX + o)}, o + 4) for o in (12, 17, 26)],
                        f"4({SANDBOX + where - start}({base}))", f"4:W({SANDBOX + where - start}:W({base}))",
                        f"4:D({SANDBOX + where - start}:D({base}))")
    yield mode_test("Memory relative, with negative displacements",
                    [({}, {4: double(SANDBOX + 84)}, 20)], "-64(-12(SB))", f"-64({SANDBOX + 4 - FP0}(FP))")
    yield mode_test("Absolute, with 2 and 4 bytes", [({}, {}, 22)], f"@{SANDBOX + 22}", f"@{SANDBOX + 22}:D")
    yield mode_test("Program memory, with 4 bytes", [({}, {}, 23)], "(sandbox+23):D", "sandbox+23")
    yield mode_test("External, through the link table", [({}, {}, 8)], "EXT(0)", "EXT(0)+0:W", "EXT(0)+0:D")
    yield mode_test("External, with a displacement", [({}, {}, 44)], "EXT(3)+4", "EXT(0)+36")
    for size, scale in (("B", 1), ("W", 2), ("D", 4), ("Q", 8)):
        for title, texts, registers, memory in (
                ("a displacement from a register", ("0(R3)[R2:{s}]",), {3: 20}, {}),
                ("the address in a register", ("R3[R2:{s}]",), {3: 20}, {}),
                ("FP, SB and SP", ("-12(FP)[R2:{s}]", "4(SB)[R2:{s}]", "-44(SP)[R2:{s}]"), {}, {}),
                ("memory relative modes", ("4(28(FP))[R2:{s}]", "4(44(SB))[R2:{s}]", "4(-4(SP))[R2:{s}]"), {}, {60: 16}),
                ("absolute, external and PC", (f"@{SANDBOX + 20}[R2:{{s}}]", "EXT(0)+12[R2:{s}]", "sandbox+20[R2:{s}]"),
                 {}, {})):
            places = []
            for index in (0, 1, 3, -1, -2):
                places.append(({n: SANDBOX + v for n, v in registers.items()} | {2: index & M32},
                               {o: double(SANDBOX + v) for o, v in memory.items()}, 20 + scale * index))
            yield mode_test(f"Index by {size}: {title}", places, *(t.format(s=size) for t in texts))
    # An index uses all 32 bits of its register, and the sum wraps.
    yield mode_test("Index: the same register as base and index", [({3: (SANDBOX + 25) // 3}, {}, 25)], "0(R3)[R3:W]")


def immediates():
    yield Test("Immediate operands, most significant byte first",
               "MOVD H'12345678, R0\nMOVW H'9ABC, R1\nMOVB H'DE, R2\nMOVD -1, R3\nMOVXBD -2, R4\nMOVZBD -2, R5",
               (Case(r_out={0: 0x12345678, 1: 0xC0DE9ABC, 2: 0xC0DE22DE, 3: M32, 4: M32 - 1, 5: 0xFE}),))
    yield Test("Immediate operands as raw bytes",
               ".byte H'17, H'A0, H'12, H'34, H'56, H'78\n.byte H'55, H'A0, H'9A, H'BC\n.byte H'94, H'A0, H'DE",
               (Case(r_out={0: 0x12345678, 1: 0xC0DE9ABC, 2: 0xC0DE22DE}),))


def alignment():
    for size in ("W", "D"):
        code, m = [], Machine(Case(mem={n: bytes([n * 37 + 11 & 0xFF]) for n in range(24)}))
        n_bytes = ref.BYTES[size]
        for k in range(4):
            o, d = Operand("", address=SANDBOX + 4 * k + k), Operand("", address=SANDBOX + 28 + 8 * k + k)
            m.two("MOV", size, o, reg(k))
            m.two("MOV", size, reg(k), d)
            m.two("MOV", size, d, reg(k + 4))
            code += [f"MOV{size} {5 * k - 16}(SB), R{k}", f"MOV{size} R{k}, {9 * k - 4}(FP)",
                     f"MOV{size} {9 * k - 4}(FP), R{k + 4}"]
        yield Test(f"MOV{size} at each alignment of {n_bytes} bytes", "\n".join(code), (m.outcome(),))


def stack():
    cases = []
    for n in range(4):
        m = Machine(Case({k: rng("stack", n, k).getrandbits(32) for k in range(8)}, flags_at(n)))
        tos = Operand("TOS", tos=True)
        steps = [("MOV", "D", reg(0), tos), ("MOV", "W", reg(1), tos), ("MOV", "B", reg(2), tos), ("MOV", "B", tos, reg(3)),
                 ("ADD", "W", reg(4), tos), ("MOV", "W", tos, reg(5)), ("ADD", "D", reg(6), tos), ("MOV", "D", tos, reg(7)),
                 ("MOV", "D", reg(7), tos), ("MOV", "D", reg(5), tos), ("ADD", "D", tos, tos)]
        for op, size, a, b in steps:
            m.two(op, size, a, b)
        cases.append(m.outcome())
    yield Test("TOS: pushes, pops, and changes in place", "\n".join(
        f"{op}{size} {a.text}, {b.text}" for op, size, a, b in steps), tuple(cases))
    yield Test("ADDR TOS, R0 gives SP, and doesn't move it", "ADJSPB 8\nADDR TOS, R0\nADJSPB -8",
               (Case(r_out={0: SP0 - 8}),), source="access class addr: ISR 4")


# ---------------------------------------------------------------------------------------
# Strings

def string_case(op: str, size: str, options: str, r: dict[int, int], memory: dict[int, bytes], flags: str,
                translated: bool) -> Case:
    case = Case(r, flags, memory)
    m = Machine(case)
    ref.string(op, m.memory, m.r, size, m.flags, backward="B" in options, until="U" in options, while_="W" in options,
               translate=translate if translated else None, origin=SANDBOX)
    return m.outcome()


def string_tests():
    for op in ("MOVS", "CMPS", "SKPS"):
        for size in ("B", "W", "D", "T"):
            translated, element = size == "T", "B" if size == "T" else size
            n = ref.BYTES[element]
            for options in ("", "U", "W", "B", "B, U", "B, W"):
                r = rng(op, size, options)
                cases = []
                most = 20 // n
                for k, count in enumerate((0, 1, most, most, most, most - 1, most)):
                    match = r.getrandbits(ref.BITS[element])
                    # Few different elements, so that U and W find something, and not at once.
                    other = r.getrandbits(ref.BITS[element])
                    stop = [None, None, None, 2, most - 1, 1, 0][k]
                    common, special = (match, other) if "W" in options else (other, match)
                    elements = [special if place == stop else common for place in range(most)]
                    first = list(elements)
                    if translated:
                        inverse = {translate(b): b for b in range(256)}
                        first = [inverse[v] for v in elements]
                    second = list(elements)
                    if op == "CMPS" and k in (2, 5, 6):
                        place = r.randrange(most)
                        second[place] = r.getrandbits(ref.BITS[element])
                    if "B" in options:
                        first.reverse()
                        second.reverse()
                    backward = (most - 1) * n if "B" in options else 0
                    start1, start2 = 3, 35
                    memory = {start1: b"".join(v.to_bytes(n, "little") for v in first)}
                    if op == "CMPS":
                        memory[start2] = b"".join(v.to_bytes(n, "little") for v in second)
                    registers = {0: count, 1: SANDBOX + start1 + backward, 4: within(match, element, 4)}
                    if op != "SKPS":
                        registers[2] = SANDBOX + start2 + backward
                    if translated:
                        registers[3] = TRANSLATION
                    cases.append(string_case(op, element, options, registers, memory, FLAG_SETS[k % 8], translated))
                yield Test(f"{op}{size} {options}".rstrip() + {"MOVS": ": move", "CMPS": ": compare", "SKPS": ": skip"}[op]
                           + (", translating" if translated else ""), f"{op}{size} {options}".rstrip(), tuple(cases))
    cases = []
    for k, (a, b) in enumerate(((0x80, 0x7F), (0x7F, 0x80), (1, 2), (2, 1), (0xFF, 0), (0x55, 0x55))):
        cases.append(string_case("CMPS", "B", "", {0: 4, 1: SANDBOX + 2, 2: SANDBOX + 41},
                                 {2: bytes([9, 9, a, 1]), 41: bytes([9, 9, b, 1])}, FLAG_SETS[k], False))
    yield Test("CMPSB: the order of the first unequal pair", "CMPSB", tuple(cases))
    yield Test("MOVSB to the next address fills memory with one byte", "MOVSB",
               (string_case("MOVS", "B", "", {0: 20, 1: SANDBOX + 9, 2: SANDBOX + 10}, {}, "F", False),),
               source="the sequence of ISR table 3-4")
    yield Test("MOVSD B between blocks that overlap", "MOVSD B",
               (string_case("MOVS", "D", "B", {0: 5, 1: SANDBOX + 20, 2: SANDBOX + 28}, {}, "F", False),))
    yield Test("MOVSD U again, after it has stopped, does nothing", "MOVSD U\nMOVSD U",
               (string_case("MOVS", "D", "U", {0: 5, 1: SANDBOX + 4, 2: SANDBOX + 32, 4: 0x8F8E8D8C}, {}, "", False),))


def blocks():
    for size, counts in (("B", (1, 2, 7, 16)), ("W", (1, 3, 8)), ("D", (1, 3, 4))):
        n = ref.BYTES[size]
        m = Machine(Case(flags="CLFZN"))
        code = []
        for k, count in enumerate(counts):
            offset = 5 * k + 20
            m.memory[offset:offset + n * count] = m.memory[:n * count]
            code.append(f"MOVM{size} -16(SB), {offset - 32}(FP), {count}")
        yield Test(f"MOVM{size} of {', '.join(map(str, counts))}", "\n".join(code), (m.outcome(),))
        cases = []
        r = rng("CMPM", size)
        for k, place in enumerate((None, 0, counts[-1] - 1, 1, counts[-1] // 2)):
            first = [r.getrandbits(ref.BITS[size]) for _ in range(counts[-1])]
            second = list(first)
            if place is not None:
                second[place] = r.getrandbits(ref.BITS[size])
                second[-1] ^= 1
            m = Machine(Case(flags=FLAG_SETS[k], mem={1: b"".join(v.to_bytes(n, "little") for v in first),
                                                      33: b"".join(v.to_bytes(n, "little") for v in second)}))
            m.flags.update(Z=1, N=0, L=0)
            for a, b in zip(first, second):
                if a != b:
                    m.flags.update(ref.compare(a, b, size))
                    break
            cases.append(m.outcome())
        yield Test(f"CMPM{size} of {counts[-1]}", f"CMPM{size} -15(SB), 1(FP), {counts[-1]}", tuple(cases))


GROUPS = (
    Group("modes", "Addressing modes", tuple([*modes(), *immediates(), *alignment(), *stack()])),
    Group("strings", "Strings and blocks", tuple([*string_tests(), *blocks()])),
)
