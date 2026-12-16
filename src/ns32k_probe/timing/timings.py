"""The model's internal clocks, fitted to the probes' measurements.

All are in CPU clocks, and come on top of the bus cycles that the model simulates. They were fitted
to all the rows of PROBE2 to PROBE4 together, starting from the ISR's Appendix B, by changing one or
two values at a time. Only the totals are measured, so how a total is split between two steps may
not be what the chip does. A negative entry is a saving against a cost charged elsewhere.
"""

TIMINGS = {
    # Every instruction. `decode` follows the basic instruction. ISR B-1 takes a read as one clock
    # less than its bus cycles, and a write likewise: those two were fixed, not fitted.
    "decode": 3, "read.overlap": 1, "write.tail": -1,

    # Operands. The ISR's order of index costs (B, W, D, Q: 0, 2, 3, 5) was fixed too.
    "address": 3, "displacement.4": 3, "immediate": 5, "immediate.4": -1, "index": 9, "index.1": 0,
    "index.2": 2, "index.4": 3, "index.8": 5, "long.memory_source": 1, "pointer": 3,
    "pointer.displacement": 2, "register_to_memory": 2, "tos.read": 4, "tos.write": 2,

    # Simple integer instructions. `.register`: the source is a register or an immediate.
    # `.memory`: the destination is in memory.
    "ADDR": 0, "ADDi": 3, "ADDi.memory": 0, "ADDi.register": 0, "ANDi": 3, "BICPSRi": 22, "CMPi": 1,
    "MOVQi": 0, "MOVXiD": 8, "MOVZiD": 4, "MOVi": 1, "MOVi.memory": 3, "MOVi.register": -1, "NOP": 0,

    # Control flow.
    "ACBi.decode": 7, "ACBi.not_taken": 5, "ACBi.taken": 7, "BSR.before": 2, "CASEi.before": 8,
    "CXP.before": 9, "JSR.before": 7, "JUMP.before": 7, "RET.after": 2, "RET.before": 1, "RXP.before": 2,
    "branch.decode": 4, "branch.not_taken": 3, "branch.taken": 7, "module.access": 1,

    # Register lists. `.some`: added when the list is not empty.
    "ENTER.base": 19, "ENTER.some": 10, "EXIT.base": 1, "EXIT.some": 5, "RESTORE.base": 1,
    "RESTORE.some": -1, "SAVE.base": 23, "SAVE.some": 15, "registers.read": 9, "registers.write": 1,

    # Multiply and divide: 16 clocks a byte, plus these. Divides are by the signs of the dividend and
    # divisor; DIV and MOD also by whether the division is exact.
    "DEIi": 46, "DIVi.++.exact": 70, "DIVi.++.inexact": 65, "DIVi.+-.exact": 71, "DIVi.+-.inexact": 73,
    "DIVi.-+.exact": 70, "DIVi.-+.inexact": 71, "DIVi.--.exact": 67, "DIVi.--.inexact": 63, "INDEXi": 27,
    "MEIi": 31, "MODi.++.exact": 61, "MODi.++.inexact": 74, "MODi.+-.exact": 62, "MODi.+-.inexact": 76,
    "MODi.-+.exact": 61, "MODi.-+.inexact": 76, "MODi.--.exact": 59, "MODi.--.inexact": 73, "MULi": 22,
    "MULi.memory": 4, "QUOi.++": 61, "QUOi.+-": 62, "QUOi.-+": 61, "QUOi.--": 58, "REMi.++": 64,
    "REMi.+-": 64, "REMi.-+": 64, "REMi.--": 62, "multiply.byte": 16,

    # Shifts, bits, bit fields, CHECK and decimal.
    "CHECKi.high": 17, "CHECKi.inside": 12, "CHECKi.low": 11, "EXTSi.base": 32, "EXTi.base": 21,
    "FFSi.bit": 3, "FFSi.found": 36, "FFSi.none": 29, "INSSi.base": 46, "INSi.base": 32, "bit.invert": 9,
    "bit.memory": 17, "bit.memory.set": 3, "bit.memory.test": 0, "bit.set": 7, "bit.test": 4, "decimal": 26,
    "decimal.carry": 28, "extract.bit": 1, "extract.some": 2, "field.memory": 1, "insert.bit": 2,
    "insert.some": 6, "shift.base": 14, "shift.bit": 1, "shift.some": 5,

    # Blocks and strings: `.element` and `.next` (or `.middle` and `.element`) are within each element,
    # besides its bus cycles. `.stopped` replaces `.next` when a string ends early.
    "CMPMi.base": 24, "CMPMi.element": 3, "CMPMi.middle": 7, "CMPSi.base": 62, "CMPSi.element": 31,
    "CMPSi.next": 5, "CMPSi.stopped": -12, "CMPSi.zero": 19, "MOVMi.base": 22, "MOVMi.element": 3,
    "MOVMi.middle": 0, "MOVST.base": 69, "MOVST.element": 16, "MOVST.next": 10, "MOVSi.base": 43,
    "MOVSi.element": 10, "MOVSi.next": 5, "MOVSi.options.base": 68, "MOVSi.options.element": 13,
    "MOVSi.options.next": 11, "MOVSi.zero": 16, "SKPSi.base": 58, "SKPSi.element": 23, "SKPSi.next": 5,
    "SKPSi.stopped": -9, "SKPSi.zero": 16, "block.bytes": -4,

    # The NS32081. The CPU waits for it throughout. `slave` is the cost of moving an operand between
    # the chips, beyond its memory cycles; `.more` is for the second half of a long one.
    "ABSf": 28, "ADDf.add": 36, "ADDf.aligned": -3, "ADDf.base": 20, "ADDf.both": 46, "ADDf.cancel": 26,
    "ADDf.carry": -3, "ADDf.normalise": 42, "ADDf.reversed": -8, "ADDf.subtract": 44, "ADDf.zero": 11,
    "CMPf.base": 35, "CMPf.equal": 8, "CMPf.mantissa": 11, "CMPf.signs": -1, "CMPf.zero": -2,
    "DIVf.base": 79, "DIVf.below": 2, "DIVf.long": 35, "DIVf.zero": -47, "FLOORfi.adjust": 6,
    "FLOORfi.base": 59, "FLOORfi.negative": 12, "LFSR": 34, "MOVFL": 30, "MOVLF": 33, "MOVf": 26,
    "MOVif.base": 63, "MOVif.negative": 6, "MOVif.short": -2, "MOVif.zero": -14, "MULf.base": 53,
    "MULf.long": 14, "MULf.zero": -4, "NEGf": 28, "ROUNDfi.base": 59, "SFSR": 33, "SUBf.base": 20,
    "TRUNCfi.base": 59, "slave.load": 6, "slave.load.integer": -2, "slave.load.more": 7, "slave.store": 13,
    "slave.store.more": 6,
}

# Not measured; the ISR gives them the same times as ADD (ISR B-5 [pdf 310]).
ASSUMED = {"SUBi": "ADDi", "ORi": "ADDi", "XORi": "ADDi", "BICi": "ADDi", "ADDCi": "ADDi", "SUBCi": "ADDi"}
