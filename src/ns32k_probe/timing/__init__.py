"""A timing model of the NS32016 and NS32081, and its comparison with the probes' measurements.

`events` defines what the model is told about each instruction; `chip` is the model itself.
Neither needs the rest of this package or anything outside the standard library, so an emulator
can use them. `interpreter` runs a probe's kernels to produce those events, and `oracle`
compares the model with the measurements and exports both.
"""
