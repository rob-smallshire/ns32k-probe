"""CONFORM: its tests' expectations, how they are packed, and the discs."""
import random
import re
import struct

import pytest

from ns32k_probe.conform import generate, reference, softfloat
from ns32k_probe.conform.machine import Machine, reg
from ns32k_probe.conform.measured import QUIRKS
from ns32k_probe.conform.model import SANDBOX, Case, Timed
from ns32k_probe.conform.model import Test as ConformTest
from ns32k_probe.conform.suite import PROGRAMS

TESTS = [(name, group, test) for name, _, groups in PROGRAMS for group in groups for test in group.tests]
CHECKED = [test for _, _, test in TESTS if isinstance(test, ConformTest)]


def decode_changes(data: list, count: int, old: list) -> list:
    """What conform.s's `change` does."""
    state = list(old)
    for _ in range(count):
        form, index = divmod(data.pop(0), 40)
        if form == 3:
            for n in range(data.pop(0)):
                state[index + n] = int.from_bytes(bytes(data[:4]), "little")
                del data[:4]
            continue
        size = {0: 1, 1: 2, 2: 4, 4: 1, 5: 2}[form]
        if form == 2 and isinstance(data[0], str):
            state[index] = data.pop(0)
            continue
        value = int.from_bytes(bytes(data[:size]), "little", signed=form < 2) & 0xFFFFFFFF
        del data[:size]
        if form >= 4:
            keep = 0xFFFFFFFF << 8 * size & 0xFFFFFFFF
            value |= state[index] & keep
        state[index] = value
    return state


def test_the_packed_cases_unpack_to_the_states():
    for test in CHECKED:
        for case in test.cases:
            data = []
            for line in generate.encode_case(test, case, "k1"):
                directive, _, operands = line.strip().partition(" ")
                data += [operands.strip()] if directive == ".double" else [int(x) for x in operands.split(",")]
            counts, data = data[:3], data[3:]
            before, after, mask = generate.states(test, case, "k1")
            got = decode_changes(data, counts[0], generate.default_state())
            assert got == before, test.title
            assert decode_changes(data, counts[1], got) == after, test.title
            assert decode_changes(data, counts[2], [0xFFFFFFFF] * 40) == mask, test.title
            assert not data


def test_titles_fit_on_a_line():
    assert all(len(test.title) <= 64 for _, _, test in TESTS)


def test_nothing_that_can_hang_the_chips():
    """UI85 [pdf 3] and BUGS89, and what PROBE6 found."""
    for test in CHECKED:
        lines = [line.split(":")[-1].strip() for line in test.code.splitlines()]
        for line in lines:
            op, _, operands = line.partition(" ")
            assert op not in ("RETI", "WAIT", "DIA"), test.title
            if op[:4] in ("MOVM", "CMPM"):
                length = int(operands.split(",")[-1])
                assert length * {"B": 1, "W": 2, "D": 4}[op[4]] <= 16 or "MOVMD of 6" in test.title, test.title
            if re.fullmatch(r"(ROUND|TRUNC|FLOOR)[FL][BW]", op):
                assert re.match(r"F\d|\S+\(", operands), f"{test.title}: an immediate"
            if re.match(r"(EXTS|FFS|EXT|INS)", op):
                assert "[" not in operands, f"{test.title}: a scaled index"
        if test.code.startswith(("CMPF", "CMPL")):
            form = test.code[3]
            for case in test.cases:
                words = {**dict(enumerate(generate.DEFAULT_F)), **case.f}
                numbers = [words[0], words[2]] if form == "F" else [words[0] | words[1] << 32, words[2] | words[3] << 32]
                numbers += [int.from_bytes(data, "little") for data in case.mem.values()]
                for bits in numbers:
                    softfloat.decode(bits, form)            # raises Reserved


def test_the_integer_reference_agrees_with_the_board():
    """PROBE6's shifts and divisions within the documented ranges."""
    checked = 0
    for group in QUIRKS[:2]:
        for test in group.tests:
            found = re.fullmatch(r"(ASH|LSH|ROT|QUO|DIV|REM|MOD)([BWD]) R1, R0", test.code)
            if test.kind != "M" or not found:
                continue
            for case in test.cases:
                if case.trap:
                    continue
                op, size = found.groups()
                machine = Machine(case)
                (machine.shift if op in ("ASH", "LSH", "ROT") else machine.two)(op, size, reg(1), reg(0))
                assert machine.outcome().r_out == case.r_out, (test.title, case.note)
                checked += 1
    assert checked >= 36


def _case_of(title: str):
    return [(test, case) for test in CHECKED if test.title.startswith(title) for case in test.cases]


def test_checki_expects_an_unsigned_subtraction():
    """The rule that PROBE8 confirmed: the numbers are subtracted in 32 bits, as if they were unsigned."""
    checked = 0
    for size, n_bytes in (("B", 1), ("W", 2), ("D", 4)):
        mask = (1 << 8 * n_bytes) - 1
        for _, case in _case_of(f"CHECK{size}: negative numbers") + _case_of(f"CHECK{size}: what is left"):
            lower = int.from_bytes(case.mem[0][n_bytes:2 * n_bytes], "little")
            assert case.r_out[0] == (case.r[1] & mask) - lower & 0xFFFFFFFF, case.note
            checked += 1
    assert checked == 57


def test_deii_expects_what_the_divider_leaves():
    """The rule that PROBE8 confirmed: one subtraction whose quotient bit is lost, then n steps with n + 1 bits."""
    checked = 0
    for size, n in (("B", 8), ("W", 16), ("D", 32)):
        mask = (1 << n) - 1
        for _, case in _case_of(f"DEI{size}: quotients far too long"):
            divisor, low, remainder = (case.r[register] & mask for register in (1, 2, 3))
            remainder -= divisor if remainder >= divisor else 0
            quotient = 0
            for bit in reversed(range(n)):
                remainder = (remainder << 1 | low >> bit & 1) & (2 << n) - 1
                quotient <<= 1
                if remainder >= divisor:
                    remainder, quotient = remainder - divisor, quotient | 1
            got = [case.r_out.get(register, case.r[register]) & mask for register in (2, 3)]
            assert got == [remainder & mask, quotient], case.note
            checked += 1
    assert checked == 42


def test_the_float_reference_agrees_with_ieee_754():
    """Python's own doubles round to nearest, and a double holds any product or quotient of singles well enough."""
    r = random.Random(1)
    operations = {"ADD": lambda d, s: d + s, "SUB": lambda d, s: d - s, "MUL": lambda d, s: d * s, "DIV": lambda d, s: d / s}
    for _ in range(3000):
        s, d = (r.choice((-1, 1)) * (1 + r.random()) * 2.0 ** r.randint(-30, 30) for _ in range(2))
        for op, function in operations.items():
            for f, code in (("F", "<f"), ("L", "<d")):
                s_bits, d_bits = (int.from_bytes(struct.pack(code, v), "little") for v in (s, d))
                s_value, d_value = (struct.unpack(code, struct.pack(code, v))[0] for v in (s, d))
                expected = int.from_bytes(struct.pack(code, function(d_value, s_value)), "little")
                got = softfloat.arithmetic(op, s_bits, d_bits, f)
                assert got.bits == expected
                assert got.fsr in (0, 0x46)


@pytest.mark.parametrize("value, mode, expected", [
    (0.5, softfloat.NEAREST, 0), (1.5, softfloat.NEAREST, 2), (-0.5, softfloat.NEAREST, 0), (-1.5, softfloat.ZERO, -1),
    (-1.5, softfloat.DOWN, -2), (-1.5, softfloat.UP, -1), (1.1, softfloat.UP, 2)])
def test_rounding(value, mode, expected):
    from fractions import Fraction
    assert softfloat.to_integer(Fraction(value), mode) == expected


def test_strings_stop_where_table_3_4_says():
    """CMPSB U: R4 ends it before that pair is compared, and R0 and the pointers stay on it."""
    memory = bytearray(b"abcd" + b"abcd" + bytes(56))
    r = [4, SANDBOX, SANDBOX + 4, 0, ord("c"), 0, 0, 0]
    flags = dict.fromkeys("CLFZN", 0)
    reference.string("CMPS", memory, r, "B", flags, backward=False, until=True, while_=False, translate=None,
                     origin=SANDBOX)
    assert r[:3] == [2, SANDBOX + 2, SANDBOX + 6] and flags["F"] == 1 and flags["Z"] == 1


def test_timed_loops_take_about_a_second():
    for _, _, test in TESTS:
        if isinstance(test, Timed):
            assert 0.5 < test.loops * test.clocks / generate.CPU_HZ < 1.2


def test_the_discs(tmp_path):
    from oaknut.adfs import ADFS
    from oaknut.dfs import DFS
    from ns32k_probe.build import build_conform
    built, disc_filepath, zip_filepath = build_conform(tmp_path)
    assert [program.name for program in built] == ["CONF1", "CONF2", "CONF3", "CONF4", "CONF5"]
    for program in built:
        assert program.size < 120_000, "leave room on the disc for a log"
        with DFS.from_file(program.ssd_filepath) as dfs:
            image = (dfs.root / "$" / program.name).read_bytes()
            assert (dfs.root / "$" / "!BOOT").read_bytes() == f"*{program.name}\r".encode()
        with ADFS.from_file(disc_filepath) as adfs:
            assert (adfs.root / program.name).read_bytes() == image == program.binary_filepath.read_bytes()
    with ADFS.from_file(disc_filepath) as adfs:
        assert (adfs.root / "CONFALL").read_bytes().count(b"\r") == 5
    import zipfile
    assert {"CONF1", "CONF5", "CONFALL"} <= set(zipfile.ZipFile(zip_filepath).namelist())


def test_cases_start_from_flags_that_would_show_a_change():
    """An instruction that should leave the flags alone is tried with them set, and with them clear."""
    moves = next(group for group in PROGRAMS[0][2] if group.name == "moves")
    starts = {case.flags for case in moves.tests[0].cases if isinstance(case, Case)}
    assert {"", "CLFZN"} <= starts
