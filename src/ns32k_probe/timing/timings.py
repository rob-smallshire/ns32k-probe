"""The model's internal clocks, fitted to the probes' measurements.

All are in CPU clocks, and come on top of the bus cycles that the model simulates. They were fitted
to all the rows of PROBES 2, 3, 4 and 7 together (`fit.py`). Only the totals are measured, so how a total is
split between two steps may not be what the chip does. A negative entry is a saving against a cost charged
elsewhere.
"""

TIMINGS = {
    # Every instruction. `decode` follows the basic instruction. ISR B-1 takes a read as one clock less
    # than its bus cycles, and a write likewise: those two were fixed, not fitted.
    "decode": 3, "read.overlap": 1, "write.tail": -1,

    # Operands. The ISR's order of index costs (B, W, D, Q: 0, 2, 3, 5) was fixed too. `index.address` is for
    # an operand that is only an address. `register_to_memory` is for instructions with no `.store` of their own.
    "address": 2, "displacement.4": 2, "immediate": 4, "immediate.4": 1, "index": 9, "index.1": 0, "index.2": 2,
    "index.4": 3, "index.8": 5, "index.address": -2, "pointer": 4, "pointer.displacement": 0,
    "register_to_memory": 2, "tos.read": 5, "tos.write": 4,

    # Simple integer instructions, and any others whose time doesn't depend on their data. The part after the
    # point says which operands are in memory: none (`.register`, or `.immediate` for a constant), the
    # destination (`.store`), both (`.memory`) or only the source (no suffix). Where one is missing, the chip
    # module's FALLBACKS say which stands in for it.
    "ABSi": 9, "ABSi.memory": 11, "ABSi.negative": 1, "ABSi.register": 11, "ADDQi.memory": 7, "ADDQi.register": 1,
    "ADDR": 3, "ADDR.memory": 7, "ADDR.register": 3, "ADDi": 4, "ADDi.memory": 1, "ADDi.register": 1,
    "ADDi.store": 2, "CMPQi": 1, "CMPQi.register": 1, "CMPi": 1, "CMPi.memory": -1, "CMPi.store": 6, "COMi": 6,
    "COMi.memory": 11, "COMi.register": 10, "CVTP": 13, "CVTP.memory": 15, "FLAG": 3, "MOVQi": 1,
    "MOVQi.memory": 3, "MOVSUi": 52, "MOVXiD": 8, "MOVXiD.memory": 7, "MOVXiD.register": 10, "MOVZiD": 5,
    "MOVZiD.memory": 7, "MOVZiD.register": 8, "MOVi": 2, "MOVi.immediate": 0, "MOVi.memory": 4,
    "MOVi.register": 1, "NEGi": 5, "NEGi.memory": 7, "NEGi.register": 8, "NOP": 0, "Scondi": 9,
    "Scondi.memory": 11, "Scondi.true": 1,

    # The processor registers, with what some of them add, and the PSR by the operand's length in bytes.
    "ADJSPi": 6, "ADJSPi.immediate": 3, "ADJSPi.register": 6, "BICPSRi.1": 0, "BICPSRi.2": 11,
    "BICPSRi.immediate": 23, "BICPSRi.register": 27, "LPRi": 34, "LPRi.INTBASE": 3, "LPRi.PSR": 5,
    "LPRi.UPSR": -17, "LPRi.register": 39, "SPRi": 23, "SPRi.INTBASE": 3, "SPRi.PSR": 3, "SPRi.UPSR": 1,
    "SPRi.memory": 24,

    # Traps, from the instruction to its handler. How the time is split between the trap and RETT isn't known.
    "BPT.trap": 57, "DEIi.trap": 66, "FLAG.trap": 61, "QUOi.trap": 74, "SVC.trap": 57, "UND.trap": 56,

    # Control flow.
    "ACBi.decode": 8, "ACBi.not_taken": 3, "ACBi.taken": 5, "BSR.before": 3, "CASEi.before": 8,
    "CASEi.register": 12, "CXP.before": 9, "CXPD.before": 7, "JSR.before": 9, "JUMP.before": 8, "RET.after": 2,
    "RET.before": 2, "RETT.before": 2, "RXP.before": -1, "branch.decode": 6, "branch.not_taken": 1,
    "branch.taken": 6, "module.access": 0,

    # Register lists. `.some`: added when the list is not empty.
    "ENTER.base": 12, "ENTER.some": 7, "EXIT.base": 13, "EXIT.some": 8, "RESTORE.base": 11, "RESTORE.some": 7,
    "SAVE.base": 13, "SAVE.some": 7, "registers.read": 6, "registers.write": 3,

    # Multiply and divide: 16 clocks a byte, plus these, except for INDEX. Divides are by the signs of the dividend
    # and divisor; DIV and MOD also by whether the division is exact. `long.after_short`: these, and shifts and
    # FFS, take longer after a shorter instruction, as if the last clocks of a long one hid part of the decoding.
    "DEIi": 43, "DEIi.memory": 30, "DEIi.register": 42, "DEIi.store": 37, "DIVi.++.exact": 67,
    "DIVi.++.inexact": 63, "DIVi.+-.exact": 68, "DIVi.+-.inexact": 70, "DIVi.-+.exact": 67, "DIVi.-+.inexact": 69,
    "DIVi.--.exact": 64, "DIVi.--.inexact": 60, "INDEXi": 89, "INDEXi.memory": 81, "MEIi": 29, "MEIi.memory": 15,
    "MEIi.register": 29, "MEIi.store": 22, "MODi.++.exact": 59, "MODi.++.inexact": 72, "MODi.+-.exact": 59,
    "MODi.+-.inexact": 73, "MODi.-+.exact": 58, "MODi.-+.inexact": 73, "MODi.--.exact": 56, "MODi.--.inexact": 70,
    "MULi": 19, "MULi.immediate": 16, "MULi.memory": 4, "MULi.register": 19, "QUOi.++": 59, "QUOi.+-": 59,
    "QUOi.-+": 58, "QUOi.--": 55, "REMi.++": 62, "REMi.+-": 62, "REMi.-+": 62, "REMi.--": 60, "divide.memory": -9,
    "long.after_short": 1, "long.memory_source": 1, "multiply.byte": 16,

    # Shifts, bits, bit fields, CHECK and decimal. The loops fit `bit.memory.set` equally well anywhere from -6 to 1. It is 1,
    # and `.invert` 3, so that testing, setting and inverting are as far apart as in a register.
    "CHECKi.high": 18, "CHECKi.inside": 12, "CHECKi.low": 11, "EXTSi.base": 32, "EXTSi.memory": 2,
    "EXTi.base": 21, "EXTi.memory": 4, "FFSi.bit": 3, "FFSi.found": 34, "FFSi.none": 27, "FFSi.start": 2,
    "INSSi.base": 46, "INSSi.memory": -5, "INSi.base": 32, "INSi.memory": 4, "bit.invert": 9, "bit.memory": 20,
    "bit.memory.invert": 3, "bit.memory.set": 1, "bit.memory.test": -2, "bit.set": 7, "bit.test": 4, "decimal": 26,
    "decimal.carry": 28, "decimal.memory": -13, "extract.bit": 1, "extract.some": 2, "field.memory": -2, "insert.bit": 2,
    "insert.some": 6, "shift.base": 11, "shift.bit": 1, "shift.memory": 1, "shift.right": 1, "shift.some": 5,

    # Blocks and strings: `.element` and `.next` (or `.middle` and `.element`) are within each element, besides its
    # bus cycles. `.stopped` replaces `.next` when a string ends early.
    "CMPMi.base": 26, "CMPMi.element": 1, "CMPMi.middle": 9, "CMPST.base": 60, "CMPST.element": 31,
    "CMPST.next": 9, "CMPSi.base": 58, "CMPSi.element": 33, "CMPSi.next": 3, "CMPSi.stopped": -15,
    "CMPSi.zero": 15, "MOVMi.base": 24, "MOVMi.element": 3, "MOVMi.middle": 0, "MOVST.base": 63,
    "MOVST.element": 15, "MOVST.next": 12, "MOVSi.base": 39, "MOVSi.element": 12, "MOVSi.next": 3,
    "MOVSi.options.base": 61, "MOVSi.options.element": 21, "MOVSi.options.next": 3, "MOVSi.zero": 12,
    "SKPST.base": 58, "SKPST.element": 27, "SKPST.next": 5, "SKPSi.base": 57, "SKPSi.element": 21,
    "SKPSi.next": 7, "SKPSi.stopped": -8, "SKPSi.zero": 14, "block.bytes": -3,

    # The NS32081. The CPU waits for it throughout. `slave` is the cost of moving an operand between the chips,
    # beyond its memory cycles; `.more` is for the second half of a long one.
    "ABSf": 28, "ADDf.add": 36, "ADDf.aligned": -3, "ADDf.base": 20, "ADDf.both": 46, "ADDf.cancel": 26,
    "ADDf.carry": -3, "ADDf.normalise": 42, "ADDf.reversed": -8, "ADDf.subtract": 44, "ADDf.zero": 11,
    "CMPf.base": 35, "CMPf.equal": 8, "CMPf.mantissa": 11, "CMPf.signs": -1, "CMPf.zero": -2, "DIVf.base": 79,
    "DIVf.below": 2, "DIVf.correct": 6, "DIVf.long": 29, "DIVf.zero": -47, "FLOORfi.adjust": 6,
    "FLOORfi.base": 59, "FLOORfi.negative": 12, "LFSR": 34, "MOVFL": 30, "MOVLF": 33, "MOVf": 26,
    "MOVif.base": 63, "MOVif.negative": 6, "MOVif.short": -2, "MOVif.store": 8, "MOVif.zero": -14,
    "MULf.base": 53, "MULf.long": 14, "MULf.zero": -4, "NEGf": 28, "ROUNDfi.base": 59, "ROUNDfi.up": 4,
    "SFSR": 33, "SFSR.store": 1, "SUBf.base": 20, "TRUNCfi.base": 59, "slave.load": 6, "slave.load.integer": -2,
    "slave.load.more": 6, "slave.store": 14, "slave.store.integer": -3, "slave.store.more": 7,
}

# Measured, and found to take the same time.
ALIKE = {**dict.fromkeys(("SUBi", "ADDCi", "SUBCi", "ANDi", "ORi", "XORi", "BICi"), "ADDi"),
         "NOTi": "NEGi", "BISPSRi": "BICPSRi", "MOVXBW": "MOVXiD", "MOVZBW": "MOVZiD"}
