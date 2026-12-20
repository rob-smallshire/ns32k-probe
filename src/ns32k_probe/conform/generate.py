"""Turn CONFORM's tests into panasm source, and into a catalogue that says what each one does."""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from importlib import resources

from ns32k_probe.conform.model import (
    DEFAULT_F,
    DEFAULT_PSR_HIGH,
    DEFAULT_SANDBOX,
    FP0,
    KINDS,
    M32,
    MODULE,
    SANDBOX_SIZE,
    SB0,
    SP0,
    Case,
    Group,
    Test,
    Timed,
    check,
    flag_bits,
    flag_names,
    patched,
    sandbox,
    translate,
)
from ns32k_probe.model import DEFAULT_REGISTER, TRAPS

# The state's double words: see conform.s.
SP, FP, SB, MOD, PSR, FSR, F, TRAP, TRAP_PC, MEMORY = 8, 9, 10, 11, 12, 13, 14, 22, 23, 24
NO_TRAP = 255
NEEDS_FPU, TIMING, HEADING, END = 1, 2, 4, 255
TICKS_PER_SECOND = 100
CPU_HZ = 6_000_000

State = list[int | str]


@dataclass(frozen=True)
class Generated:
    source: str
    catalogue: str
    build_hash: int
    test_count: int
    case_count: int


def log_name(name: str) -> str:
    """Where the program `name` writes its log unless it is told otherwise: LOG1 for CONF1."""
    return "LOG" + name.removeprefix("CONF")


def harness_text(name: str) -> str:
    text = resources.files("ns32k_probe").joinpath("data", "conform.s").read_text()
    table = [translate(n) for n in range(256)]
    return text.replace("{{TRANSLATION}}", "\n".join(
        "        .byte   " + ", ".join(map(str, table[n:n + 16])) for n in range(0, 256, 16))).replace(
            "{{NAME}}", name).replace("{{LOG_NAME}}", log_name(name))


def _memory_words(memory: bytes) -> list[int]:
    return [int.from_bytes(memory[n:n + 4], "little") for n in range(0, SANDBOX_SIZE, 4)]


def default_state() -> State:
    return [*DEFAULT_REGISTER, SP0, FP0, SB0, MODULE, DEFAULT_PSR_HIGH << 8, 0, *DEFAULT_F, NO_TRAP, 0,
            *_memory_words(DEFAULT_SANDBOX)]


def states(test: Test, case: Case, label: str = "k") -> tuple[State, State, State]:
    """The state that a case starts from, the state it should leave, and the bits that are compared."""
    before = default_state()
    for n, value in case.r.items():
        before[n] = value & M32
    before[PSR] = DEFAULT_PSR_HIGH << 8 | flag_bits(case.flags)
    if not test.fpu and (case.f or case.f_out or case.fsr or case.fsr_out is not None):
        raise ValueError(f"{test.title}: uses the FPU without saying so")
    for n, value in case.f.items():
        before[F + n] = value
    before[FSR] = case.fsr
    memory = sandbox(case)
    before[MEMORY:] = _memory_words(memory)

    after = list(before)
    for n, value in case.r_out.items():
        after[n] = value.format(t=f"{label}_", k=label) if isinstance(value, str) else value & M32
    high = DEFAULT_PSR_HIGH if case.psr_high is None else case.psr_high
    after[PSR] = high << 8 | flag_bits(case.flags if case.flags_out is None else case.flags_out)
    for slot, start, change in ((SP, SP0, case.sp), (FP, FP0, case.fp)):
        if change is not None:
            after[slot] = start + change
    for slot, value in ((SB, case.sb), (MOD, case.mod), (FSR, case.fsr_out)):
        if value is not None:
            after[slot] = value
    for n, value in case.f_out.items():
        after[F + n] = value
    after[MEMORY:] = _memory_words(patched(memory, case.mem_out))
    if case.trap:
        after[TRAP] = TRAPS.index(case.trap)
        after[TRAP_PC] = (case.trap_at.format(t=f"{label}_") if isinstance(case.trap_at, str)
                          else f"{label}+{case.trap_at}")

    mask: State = [M32] * len(before)
    for n in case.any_r:
        mask[n] = 0
    mask[PSR] = M32 & ~flag_bits(case.any_flags)
    mask[FSR] = M32 & ~case.any_fsr
    for n, ignored in case.any_f.items():
        mask[F + n] = M32 & ~ignored
    for n, word in enumerate(range(0, SANDBOX_SIZE, 4)):
        kept = min(4, max(0, case.mem_length - word))
        mask[MEMORY + n] = (1 << 8 * kept) - 1
    return before, after, mask


def _signed(value: int) -> int:
    return value - (1 << 32) if value >> 31 else value


def _changes(old: State, new: State) -> list[tuple[int, int | str]]:
    return [(n, b) for n, (a, b) in enumerate(zip(old, new)) if a != b]


# How a change is written. The first byte is the state's index plus one of these.
BYTE, WORD, DOUBLE, RUN, LOW_BYTE, LOW_WORD = (40 * form for form in range(6))


def _short_form(old: int, new: int) -> tuple[int, int] | None:
    """The form and its number of bytes, if the change needs fewer than four."""
    small = _signed(new)
    if not (old ^ new) >> 8:
        return LOW_BYTE, 1
    if -0x80 <= small < 0x80:
        return BYTE, 1
    if not (old ^ new) >> 16:
        return LOW_WORD, 2
    return (WORD, 2) if -0x8000 <= small < 0x8000 else None


def encode_changes(old: State, new: State) -> tuple[int, list[str]]:
    """How many entries, and the panasm expressions: plain strings are bytes, and `=` starts a double word."""
    changes = _changes(old, new)
    out: list[str] = []
    entries = at = 0
    while at < len(changes):
        n, value = changes[at]
        entries += 1
        if isinstance(value, str):
            out += [str(n + DOUBLE), "=" + value]
            at += 1
            continue
        run = at
        while (run < len(changes) and changes[run][0] == n + run - at and not isinstance(changes[run][1], str)
               and not _short_form(old[changes[run][0]], changes[run][1])):
            run += 1
        if run - at > 1:
            out += [str(n + RUN), str(run - at)]
            for _, word in changes[at:run]:
                out += [str(b) for b in word.to_bytes(4, "little")]
            at = run
            continue
        form, size = _short_form(old[n], value) or (DOUBLE, 4)
        out += [str(n + form), *(str(b) for b in (value & (1 << 8 * size) - 1).to_bytes(size, "little"))]
        at += 1
    return entries, out


def encode_case(test: Test, case: Case, label: str) -> list[str]:
    before, after, mask = states(test, case, label)
    counts, body = [], []
    for old, new in ((default_state(), before), (before, after), ([M32] * len(mask), mask)):
        count, items = encode_changes(old, new)
        counts.append(str(count))
        body += items
    lines, row = [], []

    def finish():
        if row:
            lines.append("        .byte   " + ", ".join(row))
            row.clear()
    for item in counts + body:
        if item.startswith("="):
            finish()
            lines.append("        .double " + item[1:])
        else:
            row.append(item)
            if len(row) == 24:
                finish()
    finish()
    return lines


def _code_lines(text: str, label: str) -> list[str]:
    out = []
    for line in text.format(t=f"{label}_").splitlines():
        line = line.strip()
        if line:
            out.append(line if line.endswith(":") else "        " + line)
    return out


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _state_text(state: State, against: State) -> str:
    names = [*(f"R{n}" for n in range(8)), "SP", "FP", "SB", "MOD", "PSR", "FSR", *(f"F{n}" for n in range(8)),
             "trap", "PC", *(f"+{n}" for n in range(0, SANDBOX_SIZE, 4))]
    out = []
    for n, value in _changes(against, state):
        if n == PSR:
            out.append(f"PSR={value:04X}({flag_names(value) or '-'})")
        elif n == TRAP:
            out.append(f"trap={TRAPS[value] if value < len(TRAPS) else 'none'}")
        else:
            out.append(f"{names[n]}={value if isinstance(value, str) else f'{value:08X}'}")
    return " ".join(out) or "(nothing)"


def generate(groups: tuple[Group, ...], name: str = "CONFORM") -> Generated:
    table, code, data, catalogue = [], [], [], []
    number = case_count = 0
    for g, group in enumerate(groups):
        data += [f"gt{g}:   .byte   {_quoted(group.title)}"]
        table += [f"        .word   {HEADING}", f"        .byte   0, {len(group.title)}", "        .word   0, 0",
                  f"        .double 0, gt{g}, 0"]
        catalogue += ["", f"== {group.name}: {group.title}"]
        for test in group.tests:
            number += 1
            label = f"k{number}"
            data.append(f"t{number}:   .byte   {_quoted(test.title)}")
            data.append(f"c{number}:")
            catalogue += ["", f"{number:4} {test.kind} {test.title}" + (f"  [{test.source}]" if test.source else "")]
            if isinstance(test, Timed):
                what, count = TIMING | (NEEDS_FPU if test.fpu else 0), 1
                ticks = round(test.loops * test.clocks / CPU_HZ * TICKS_PER_SECOND)
                allowed = max(2, round(ticks * 0.03))
                values = [test.loops, ticks, allowed, *test.registers]
                data.append("        .double " + ", ".join(str(_signed(v)) for v in values))
                loop = label
                if test.setup:
                    loop = f"{label}_loop"
                    code += [f"{label}:", *_code_lines(test.setup, label), f"        BR      {loop}"]
                    catalogue += ["       First:", *(f"         {line}" for line in test.setup.splitlines()), "       Then:"]
                code += [f"        .align  4, {test.align}", f"{loop}:"]
                code += _code_lines(test.body, label) * test.unroll
                code += [f"        ACBD    -1, R7, {loop}", *_code_lines(test.teardown, label), "        RET     0",
                         *_code_lines(test.data, label)]
                catalogue += [f"       {line}" for line in test.body.splitlines()]
                if "handler:" in test.data:
                    handler = test.data.split("handler:")[1].split("\n.align")[0].strip().replace("\n", "; ")
                    catalogue.append(f"       with this handler: {handler}")
                catalogue.append(f"       {test.unroll} times, in a loop of {test.clocks:g} clocks, {test.loops} times: "
                                 f"{ticks} hundredths of a second, give or take {allowed}")
            else:
                check(test)
                what, count = NEEDS_FPU if test.fpu else 0, len(test.cases)
                code += ["", f"; {number}: {test.title}", f"{label}:", *_code_lines(test.code, label),
                         "        BR      capture", *_code_lines(test.data, label)]
                catalogue += [f"       {line}" for line in test.code.splitlines() if line.strip()]
                for n, case in enumerate(test.cases, 1):
                    data += encode_case(test, case, label)
                    before, after, mask = states(test, case, label)
                    ignored = _changes([M32] * len(mask), mask)
                    catalogue.append(f"       case {n}: {_state_text(before, default_state())} -> "
                                     f"{_state_text(after, before)}" + (" (partly compared)" if ignored else "")
                                     + (f"  ; {case.note}" if case.note else ""))
            case_count += count
            table += [f"        .word   {what}", f"        .byte   '{test.kind}', {len(test.title)}",
                      f"        .word   {count}, 0", f"        .double {label}, t{number}, c{number}"]
    table.append(f"        .word   {END}")

    body = ["", "        .align  4", "tests:", *table, *code, "", *data, ""]
    text = harness_text(name)
    build_hash = zlib.crc32("\n".join([text, *body]).encode("utf-8"))
    head = [f"; {name}: generated by ns32k-probe from its tests. Do not edit.", "",
            '        .include "pandora.inc"', "", f"BUILD_HASH:     .equ    H'{build_hash:X}", ""]
    intro = [f"{name}, build {build_hash:08X}: {number} tests, {case_count} cases", "",
             "Each test is a piece of code and the cases that it runs with. A case gives what differs from the standard",
             "starting state, then what the code should change. Nothing else may change.", ""]
    intro += [f"  {letter}  {name}" for letter, name in KINDS.items()]
    intro += ["", "Standard starting state:", "  " + _state_text(default_state(), [None] * 40).replace(" +0=", "\n  +0=")]
    return Generated("\n".join(head) + text + "\n".join(body), "\n".join(intro + catalogue) + "\n", build_hash,
                     number, case_count)
