"""Fitting the timing model."""
from dataclasses import replace

import pytest

from ns32k_probe.timing.events import Operand, Step
from ns32k_probe.timing.fit import FIXED, GROUPS, Fitter, Loop, _signature, hold_out
from ns32k_probe.timing.oracle import pass_clocks
from ns32k_probe.timing.timings import TIMINGS

REGISTERS = (Operand("register", "read", 4), Operand("register", "rmw", 4))


def loop(name: str, copies: int = 4, **facts) -> Loop:
    steps = [Step(name, 2 * n, 2, 4, operands=REGISTERS, facts=facts) for n in range(copies)]
    steps.append(Step("BR", 2 * copies, 2, implied=(1,), taken=True, next_address=0))
    return Loop(name, steps, pass_clocks(steps))


def test_every_timing_is_in_one_group():
    heads = [head for group in GROUPS for head in group]
    assert len(heads) == len(set(heads))
    assert set(heads) == {key.split(".")[0] for key in TIMINGS}
    assert FIXED <= set(TIMINGS)


def test_a_fit_recovers_a_disturbed_value():
    loops = [loop("MULi", n) for n in (2, 4, 8)]
    fitter = Fitter(loops, TIMINGS | {"MULi": TIMINGS["MULi"] + 3})
    fitter.fit_group(("MULi",))
    assert fitter.timings == TIMINGS
    assert fitter.errors().worst == 0


def test_a_perfect_fit_changes_nothing():
    fitter = Fitter([loop("MULi"), loop("MEIi")], TIMINGS)
    assert fitter.fit() == TIMINGS


def test_fixed_values_stay():
    fitter = Fitter([replace(loop("MULi"), measured=300.0)], TIMINGS)
    fitted = fitter.fit()
    assert all(fitted[key] == TIMINGS[key] for key in FIXED)


def test_loops_are_alike_if_only_their_place_differs():
    step = Step("MOVi", 0x1000, 3, 4, operands=(Operand("absolute", "read", 4, 0x2000), REGISTERS[1]))
    moved = replace(step, address=0x3000)
    odd = replace(step, operands=(replace(step.operands[0], address=0x2001), REGISTERS[1]))
    assert _signature([step]) == _signature([moved]) != _signature([odd])


def test_held_out_loops_needing_unseen_timings_are_left_out():
    loops = [loop("MULi", n) for n in range(2, 8)] + [loop("MEIi"), loop("INDEXi")]
    for seed in range(10):
        try:
            _, held, left_out = hold_out(loops, TIMINGS, seed)
        except ValueError:          # both of the held loops were left out
            continue
        assert held.count + left_out == len(loops) // 4


def test_nothing_to_summarise_is_an_error():
    with pytest.raises(ValueError, match="no loops"):
        Fitter([], TIMINGS).errors()
