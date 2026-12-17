; timing.s: the fixed part of the timing probes (PROBE2, PROBE3, PROBE4), which time
; instructions, and run checks: code run once, whose results are recorded.
; The generator copies it into each probe's source, replacing {{PROGRAM}}, {{RESULTS}}, {{RUN}}
; and {{MAGIC}} with the probe's program name, results file, progress file and magic. The
; generated source defines ROW_COUNT, SUITE_HASH, CPU_HZ, rows, ktable, kdispatch's cases,
; suite_title, suite_title_end, results and results_end.
;
; Timing uses the BBC's centisecond clock, read with OS_WORD 1. To measure a kernel, the
; program waits for the clock to tick, runs the kernel with interrupts disabled, then counts
; how many clock reads it takes for the clock to tick again ("spins"). A calibration counts
; the reads in 16 ticks (P16). The kernel's time, in units of a sixteenth of a read, is then
;
;     M = ticks * P16 - 16 * spins
;
; plus a constant, which cancels when two measurements are subtracted. The host turns M into
; seconds as M * 0.01 / P16.
;
; Layouts shared with the host (ns32k_probe/probe2/):
;
;   row (80 bytes, in the program)        record (32 bytes, in {{RESULTS}})
;     0  kind: 0 measure, 1 bisect,         0  status: 0 not run, 2 done, 3 trapped, 4 hung
;        2 heading, 3 check                 1  trap (vector number)
;     1  bisect: the register varied        2  mark printed on screen
;        (0-6 R0-R6, 8-15 F0-F7 words)      4  measure: ticks; bisect: M at lo
;     2  case number (word)                 8  measure: spins; bisect: M at hi
;     4  loop count L (U bodies a loop)    12  measure: M
;     8  R0-R6; heading: text, length      16  bisect: threshold used (M units)
;    36  bisect: rows a and b (words)      20  bisect: lo
;    40  F0-F7 (32-bit words)              24  bisect: hi
;    72  FPU: 0 none, 1 single, 2 long     28  bisect: measurements made
;    73  U, the bodies a loop
;
;   A check's record holds, from offset 4: the FSR, R0, R1, F0, F1 and the PSR it left. After
;   a trap, only the FSR (read after the trap) is meaningful.
;
;   results header (256 bytes): as PROBE's to byte 100, with '{{MAGIC}}'; then
;     100 P16 at the start of the latest run   104 P16 at its end   108 CPU_HZ assumed
;     112 P256, the reads in 256 ticks, at the start of the latest run   116 P256 at its end
;     (the report prefers P256 to P16: it is 16 times as fine)

        .org    H'1000
        .entry  start

start:  BR      main

        .align  4
moddesc:
        .double 0, 0, 0, 0
vdt:    .word   moddesc, h_nvi          ;  0 NVI
        .word   moddesc, h_nmi          ;  1 NMI
        .word   moddesc, h_abt          ;  2 ABT
        .word   moddesc, h_fpu          ;  3 FPU (slave)
        .word   moddesc, h_ill          ;  4 ILL
        .word   moddesc, h_svc          ;  5 SVC
        .word   moddesc, h_dvz          ;  6 DVZ
        .word   moddesc, h_flg          ;  7 FLG
        .word   moddesc, h_bpt          ;  8 BPT
        .word   moddesc, h_trc          ;  9 TRC
        .word   moddesc, h_und          ; 10 UND

h_nvi:
h_nmi:  RETT    0

h_abt:  MOVB    2, trapped
        BR      trap_common
h_fpu:  MOVB    3, trapped
        BR      trap_common
h_ill:  MOVB    4, trapped
        BR      trap_common
h_svc:  MOVB    5, trapped
        BR      trap_common
h_dvz:  MOVB    6, trapped
        BR      trap_common
h_flg:  MOVB    7, trapped
        BR      trap_common
h_bpt:  MOVB    8, trapped
        BR      trap_common
h_trc:  MOVB    9, trapped
        BR      trap_common
h_und:  MOVB    10, trapped

; A trap in a kernel ends the measurement: carry on at kernel_done.
trap_common:
        ADDR    kernel_done, 0(SP)
        RETT    0

; For kernels: a subroutine and an external procedure that return at once, and a module
; whose link table gives external addressing buf1 (entry 0) and buf1+1 (entry 1), and CXP
; t_rxp (entry 2). A kernel selects the module with LPRW MOD; the harness restores MOD, SB
; and FP afterwards. MOD is 16 bits, so these stay near the start of the program.

t_ret:  RET     0
t_rxp:  RXP     0

        .align  4
xmod:   .double buf1, xlink, 0, 0       ; static base, link table, program base
xlink:  .double buf1, buf1+1
        .word   xmod, t_rxp             ; module, then offset from the program base

; ---------------------------------------------------------------------------------------

main:   MOVD    R0, entry_area
        MOVD    R1, entry_area+4
        MOVD    R2, entry_area+8
        MOVD    R3, entry_area+12
        MOVD    R4, entry_area+16
        MOVD    R5, entry_area+20
        MOVD    R6, entry_area+24
        MOVD    R7, entry_area+28
        SPRD    SP, entry_area+32
        SPRD    FP, entry_area+36
        SPRD    SB, entry_area+40
        SPRW    MOD, entry_area+44
        SPRB    UPSR, entry_area+46

        SVC
        .byte   OS_SVR
        SPRW    PSR, entry_area+48
        SPRD    INTBASE, entry_area+52

        ADDR    vdt, R1
        SVC
        .byte   OS_SETVDT

        SVC
        .byte   OS_NEWL
        ADDR    suite_title, R1
        MOVD    suite_title_end - suite_title, R2
        SVC
        .byte   OS_STRING
        SVC
        .byte   OS_INLINE, m_build_e - m_build
m_build: .byte  ' (build '
m_build_e:
        MOVD    SUITE_HASH, R2
        BSR     print_hex
        SVC
        .byte   OS_INLINE, m_rows_e - m_rows
m_rows: .byte   ')', 13, 10
m_rows_e:

        BSR     try_resume
        CMPQB   0, resumed
        BNE     m_counted
        MOVD    14, R0
        ADDR    entry_area, R1
        ADDR    results+24, R2
        MOVSD
m_counted:
        ADDQD   1, results+16

        SVC
        .byte   OS_VERSION
        MOVD    R1, results+80
        SVC
        .byte   OS_CONFIG
        MOVD    R1, results+84
        MOVD    H'83, R1
        SVC
        .byte   OS_BYTE
        MOVD    R2, results+88
        MOVD    H'84, R1
        SVC
        .byte   OS_BYTE
        MOVD    R2, results+92
        MOVQD   0, R1
        MOVQD   1, R2
        SVC
        .byte   OS_BYTE
        MOVD    R2, results+96
        MOVD    CPU_HZ, results+108

        SVC
        .byte   OS_INLINE, m_cal_e - m_cal
m_cal:  .byte   'Calibrating the clock: '
m_cal_e:
        BSR     calibrate
        MOVD    p16, results+100
        BSR     calibrate_fine
        MOVD    p256, results+112
        MOVD    p16, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_cal2_e - m_cal2
m_cal2: .byte   ' reads in 16 ticks', 13, 10
m_cal2_e:

        BSR     run_rows

        BSR     calibrate
        MOVD    p16, results+104
        BSR     calibrate_fine
        MOVD    p256, results+116
        MOVQD   1, results+20
        MOVQD   -1, progress
        BSR     save_progress
        BSR     save_results
        SVC
        .byte   OS_INLINE, m_done_e - m_done
m_done: .byte   13, 10, 13, 10, 'Finished. The results are in the file {{RESULTS}}.', 13, 10
m_done_e:
        MOVD    H'F00044, R1
        SVC
        .byte   OS_SETVDT
        SVC
        .byte   OS_EXIT

; ---------------------------------------------------------------------------------------
; run_rows: every row in turn. A row already done in an earlier run shows its mark again.

run_rows:
        MOVQD   0, row_index
rr_loop:
        MOVD    row_index, R0
        CMPD    ROW_COUNT, R0
        BLS     rr_end
        MULD    80, R0
        ADDR    rows[R0:B], R0
        MOVD    R0, cur_row
        MOVD    row_index, R1
        ASHD    5, R1
        ADDR    results+256[R1:B], R1
        MOVD    R1, cur_rec

        CMPB    2, 0(R0)
        BEQ     rr_heading
        CMPQB   0, 0(R1)
        BEQ     rr_run
        MOVZBD  2(R1), R1               ; done before: show its mark
        SVC
        .byte   OS_WRCH
        BR      rr_next
rr_run:
        MOVD    row_index, progress
        BSR     save_progress
        MOVD    cur_row, R0
        CMPQB   0, 0(R0)
        BEQ     rr_measure
        CMPB    3, 0(R0)
        BEQ     rr_check
        BSR     do_bisect
        BSR     unprogress
        BR      rr_mark
rr_measure:
        BSR     do_measure
        BR      rr_mark
rr_check:
        BSR     do_check
rr_mark:
        MOVD    cur_rec, R1
        MOVZBD  2(R1), R1
        SVC
        .byte   OS_WRCH
rr_next:
        ADDQD   1, row_index
        BR      rr_loop

rr_heading:                             ; show the position, save, then print the next heading
        BSR     show_position
        BSR     save_results
        MOVD    cur_row, R0
        MOVD    8(R0), R1
        MOVD    12(R0), R2
        SVC
        .byte   OS_NEWL
        SVC
        .byte   OS_STRING
        MOVD    ' ', R1
        SVC
        .byte   OS_WRCH
        MOVD    cur_rec, R1
        MOVB    2, 0(R1)
        BR      rr_next
rr_end: BSR     show_position
        RET     0

; show_position: " (N of ROW_COUNT)", N being the rows finished, at the end of a group's line.
; Nothing before the first group.

show_position:
        CMPQD   0, row_index
        BEQ     sp_out
        SVC
        .byte   OS_INLINE, m_pos_e - m_pos
m_pos:  .byte   ' ('
m_pos_e:
        MOVD    row_index, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_pos2_e - m_pos2
m_pos2: .byte   ' of '
m_pos2_e:
        MOVD    ROW_COUNT, R2
        BSR     print_dec
        MOVB    ')', R1
        SVC
        .byte   OS_WRCH
sp_out: RET     0

; unprogress: rub out the b_steps ':' that a search printed, so that its mark takes their place.

unprogress:
        MOVD    b_steps, R3
        CMPQD   0, R3
        BEQ     up_out
up_loop:
        MOVD    8, R1                   ; backspace, space, backspace
        SVC
        .byte   OS_WRCH
        MOVD    ' ', R1
        SVC
        .byte   OS_WRCH
        MOVD    8, R1
        SVC
        .byte   OS_WRCH
        ACBD    -1, R3, up_loop
up_out: RET     0

; do_measure: one measurement of cur_row's kernel with its own register values.

do_measure:
        MOVQB   -1, over_reg            ; no override
        BSR     measure
        MOVD    cur_rec, R1
        CMPQB   0, trapped+1            ; trapped+1 is set by measure when it trapped
        BNE     dm_trap
        MOVB    2, 0(R1)
        MOVB    '.', 2(R1)
        MOVD    m_ticks, 4(R1)
        MOVD    m_spins, 8(R1)
        MOVD    m_value, 12(R1)
        RET     0
dm_trap:
        MOVB    3, 0(R1)
        MOVB    trapped, 1(R1)
        MOVB    'T', 2(R1)
        RET     0

; do_check: run cur_row's check once, and record what it left (see the layout above).

do_check:
        ADDR    chk_fsr, R1
        MOVQD   0, R0
        MOVQD   6, R2
dc_clr: MOVQD   0, 0(R1)
        ADDQD   4, R1
        ACBD    -1, R2, dc_clr
        MOVQB   -1, over_reg
        BSR     measure
        MOVD    cur_rec, R1
        CMPQB   0, trapped+1
        BEQ     dc_done
        MOVB    3, 0(R1)
        MOVB    trapped, 1(R1)
        MOVB    'T', 2(R1)
        MOVD    cur_row, R0
        CMPQB   0, 72(R0)
        BEQ     dc_store
        SFSR    chk_fsr                 ; the FSR after the trap
        BR      dc_store
dc_done:
        MOVB    2, 0(R1)
        MOVB    '.', 2(R1)
dc_store:
        MOVD    chk_fsr, 4(R1)
        MOVD    chk_r0, 8(R1)
        MOVD    chk_r1, 12(R1)
        MOVD    chk_f0, 16(R1)
        MOVD    chk_f1, 20(R1)
        MOVZWD  chk_psr, 24(R1)
        MOVD    cur_row, R0
        CMPQB   0, 72(R0)
        BEQ     dc_out
        LFSR    0                       ; leave no trap enabled
dc_out: RET     0

; do_bisect: rows a and b are earlier measurements of the same kernel, differing only in the
; register this row names. If their times differ by more than half a cycle per execution,
; find the two adjacent values between them where the time changes.

do_bisect:
        MOVQD   0, b_steps
        MOVD    cur_row, R0
        MOVD    cur_rec, R5
        MOVZWD  36(R0), R1              ; row a
        MOVZWD  38(R0), R2              ; row b
        MOVD    R1, R3
        ASHD    5, R3
        ADDR    results+256[R3:B], R3   ; record a
        MOVD    R2, R4
        ASHD    5, R4
        ADDR    results+256[R4:B], R4   ; record b
        CMPB    2, 0(R3)
        BNE     db_skip
        CMPB    2, 0(R4)
        BNE     db_skip
        MOVD    12(R3), b_mlo
        MOVD    12(R4), b_mhi
        MULD    80, R1
        ADDR    rows[R1:B], R1
        MOVD    R1, b_rowa
        MULD    80, R2
        ADDR    rows[R2:B], R2
        MOVZBD  1(R0), R6
        MOVB    R6, over_reg
        BSR     row_value               ; R1 = the value in row a (R1 = row, R6 = register)
        MOVD    R1, b_lo
        MOVD    R2, R1
        BSR     row_value
        MOVD    R1, b_hi

        MOVD    4(R0), R1               ; threshold: half a cycle per execution, in M units
        MOVZBD  73(R0), R2
        MULD    R2, R1                  ; executions = U L
        MULD    p16, R1
        QUOD    CPU_HZ / 50, R1          ; = executions * P16 * 50 / CPU_HZ
        MOVD    R1, b_thr
        MOVD    R1, 16(R5)

        MOVD    b_mhi, R0
        SUBD    b_mlo, R0
        ABSD    R0, R0
        CMPD    b_thr, R0
        BHI     db_flat                 ; the same time at both ends

db_loop:
        MOVD    b_hi, R0
        SUBD    b_lo, R0
        CMPQD   1, R0
        BHS     db_found                ; adjacent: done
        LSHD    -1, R0
        ADDD    b_lo, R0
        MOVD    R0, over_val
        MOVD    b_rowa, cur_row
        BSR     measure
        MOVD    cur_rec, R5
        ADDQD   1, b_steps
        MOVB    ':', R1                 ; one ':' a measurement, so the screen keeps moving
        SVC
        .byte   OS_WRCH
        CMPQB   0, trapped+1
        BNE     db_trap
        MOVD    m_value, R1
        MOVD    R1, R2
        SUBD    b_mlo, R1
        ABSD    R1, R1
        CMPD    b_thr, R1
        BHI     db_low                  ; like lo
        MOVD    over_val, b_hi          ; like hi, or a third level: search below it
        MOVD    R2, b_mhi
        BR      db_loop
db_low: MOVD    over_val, b_lo
        BR      db_loop

db_found:
        MOVB    'b', R1
        BR      db_store
db_flat:
        MOVB    '-', R1
db_store:
        MOVD    cur_rec, R5
        MOVB    2, 0(R5)
        MOVB    R1, 2(R5)
        MOVD    b_mlo, 4(R5)
        MOVD    b_mhi, 8(R5)
        MOVD    b_lo, 20(R5)
        MOVD    b_hi, 24(R5)
        MOVD    b_steps, 28(R5)
        RET     0
db_skip:
        MOVB    2, 0(R5)
        MOVB    '~', 2(R5)
        RET     0
db_trap:
        MOVB    3, 0(R5)
        MOVB    trapped, 1(R5)
        MOVB    'T', 2(R5)
        MOVD    over_val, 20(R5)
        MOVD    b_steps, 28(R5)
        RET     0

; row_value: R1 = the value of register R6 (0-6 R0-R6, 8-15 F0-F7) in the row at R1.

row_value:
        CMPQD   7, R6
        BLO     rv_f
        MOVD    8(R1)[R6:D], R1
        RET     0
rv_f:   MOVD    8(R1)[R6:D], R1         ; F words start at 40 = 8 + 4 * 8
        RET     0

; ---------------------------------------------------------------------------------------
; measure: time cur_row's kernel, with register over_reg (if not -1) set to over_val.
; Sets m_ticks, m_spins and m_value, and trapped+1 if the kernel trapped.

measure:
        MOVD    cur_row, R0             ; the registers, with any override
        ADDR    8(R0), R1
        ADDR    wregs, R2
        MOVD    7, R0
        MOVSD
        MOVD    cur_row, R0
        ADDR    40(R0), R1
        ADDR    wfregs, R2
        MOVD    8, R0
        MOVSD
        MOVZBD  over_reg, R0
        CMPB    -1, over_reg
        BEQ     ms_go
        MOVD    over_val, wregs[R0:D]   ; wfregs follows wregs at +32: F words are 8-15
ms_go:
        MOVQB   0, trapped
        MOVQB   0, trapped+1
        MOVD    cur_row, R0
        MOVD    4(R0), cur_l

        BSR     sync

        MOVD    cur_row, R0
        CMPQB   0, 72(R0)
        BEQ     ms_regs
        LFSR    0
        CMPB    2, 72(R0)
        BEQ     ms_long
        MOVF    wfregs, F0
        MOVF    wfregs+4, F1
        MOVF    wfregs+8, F2
        MOVF    wfregs+12, F3
        MOVF    wfregs+16, F4
        MOVF    wfregs+20, F5
        MOVF    wfregs+24, F6
        MOVF    wfregs+28, F7
        BR      ms_regs
ms_long:
        MOVL    wfregs, F0
        MOVL    wfregs+8, F2
        MOVL    wfregs+16, F4
        MOVL    wfregs+24, F6
ms_regs:
        MOVZWD  2(R0), R7
        SPRD    SP, saved_sp
        SPRD    SB, saved_sb            ; kernels may change SB, FP and MOD too
        SPRD    FP, saved_fp
        SPRW    MOD, saved_mod
        MOVD    wregs, R0
        MOVD    wregs+4, R1
        MOVD    wregs+8, R2
        MOVD    wregs+12, R3
        MOVD    wregs+16, R4
        MOVD    wregs+20, R5
        MOVD    wregs+24, R6
        BICPSRW H'800                   ; no interrupts while the kernel runs
kdispatch:
        CASE{{OFFSET}}   ktable[R7:{{OFFSET}}]

kernel_done:
        BISPSRW H'800
        LPRD    SP, saved_sp
        LPRD    SB, saved_sb
        LPRD    FP, saved_fp
        LPRW    MOD, saved_mod
        CMPQB   0, trapped
        BEQ     ms_spin
        MOVQB   1, trapped+1
        RET     0
ms_spin:
        BSR     read_clock              ; the value when the kernel ended
        MOVD    R0, prev
        MOVQD   1, m_spins
ms_wait:
        BSR     read_clock
        CMPD    R0, prev
        BNE     ms_tick
        ADDQD   1, m_spins
        BR      ms_wait
ms_tick:
        SUBD    t0, R0
        MOVD    R0, m_ticks
        MULD    p16, R0
        MOVD    m_spins, R1
        ASHD    4, R1
        SUBD    R1, R0
        MOVD    R0, m_value
        RET     0

; sync: wait for the clock to tick; t0 is the new value.

sync:   BSR     read_clock
        MOVD    R0, prev
sy_l:   BSR     read_clock
        CMPD    R0, prev
        BEQ     sy_l
        MOVD    R0, t0
        RET     0

; calibrate: p16 = the number of clock reads in 16 ticks.

calibrate:
        BSR     sync
        MOVQD   0, p16
cl_l:   BSR     read_clock
        ADDQD   1, p16
        SUBD    t0, R0
        CMPD    16, R0
        BHI     cl_l
        RET     0

; calibrate_fine: p256 = the number of clock reads in 256 ticks, for the report.

calibrate_fine:
        BSR     sync
        MOVQD   0, p256
cf_l:   BSR     read_clock
        ADDQD   1, p256
        SUBD    t0, R0
        CMPD    256, R0
        BHI     cf_l
        RET     0

; read_clock: R0 = the low 32 bits of the BBC's centisecond clock (OS_WORD 1).

read_clock:
        MOVQD   1, R1
        ADDR    clkbuf, R2
        SVC
        .byte   OS_WORD
        MOVD    clkbuf, R0
        RET     0

; ---------------------------------------------------------------------------------------
; Files.

save_results:
        MOVQD   0, R1
        ADDR    rname, R2
        MOVD    rname_e - rname, R3
        ADDR    results, R4
        MOVD    R4, R5
        MOVD    R4, R6
        ADDR    results_end, R7
        SVC
        .byte   OS_FILE
        BFS     file_error
        RET     0

save_progress:
        MOVQD   0, R1
        ADDR    pname, R2
        MOVD    pname_e - pname, R3
        ADDR    progress, R4
        MOVD    R4, R5
        MOVD    R4, R6
        ADDR    progress+4, R7
        SVC
        .byte   OS_FILE
        BFS     file_error
        RET     0

file_error:
        SVC
        .byte   OS_INLINE, m_ferr_e - m_ferr
m_ferr: .byte   13, 10, 'Could not save: '
m_ferr_e:
        ADDR    errbuf, R1
        MOVD    80, R2
        SVC
        .byte   OS_ERROR
        ADDR    errbuf, R1
        SVC
        .byte   OS_STRING
        SVC
        .byte   OS_NEWL
        RET     0

; try_resume: as PROBE's. A row named in {{RUN}} with no result is marked hung.

try_resume:
        MOVQB   0, resumed
        MOVQD   5, R1
        ADDR    rname, R2
        MOVD    rname_e - rname, R3
        SVC
        .byte   OS_FILE
        BFS     tr_out
        CMPQD   1, R1
        BNE     tr_out
        CMPD    results_end - results, R6
        BNE     tr_foreign
        MOVD    -1, R1
        ADDR    rname, R2
        MOVD    rname_e - rname, R3
        ADDR    results, R4
        MOVQD   0, R5
        SVC
        .byte   OS_FILE
        BFS     tr_foreign
        CMPD    '{{MAGIC}}', results
        BNE     tr_foreign
        CMPD    SUITE_HASH, results+12
        BNE     tr_foreign
        MOVQB   1, resumed
        SVC
        .byte   OS_INLINE, m_res_e - m_res
m_res:  .byte   'Continuing the run saved in {{RESULTS}}', 13, 10
m_res_e:
        MOVQD   5, R1
        ADDR    pname, R2
        MOVD    pname_e - pname, R3
        SVC
        .byte   OS_FILE
        BFS     tr_out
        CMPQD   1, R1
        BNE     tr_out
        CMPQD   4, R6
        BNE     tr_out
        MOVD    -1, R1
        ADDR    pname, R2
        MOVD    pname_e - pname, R3
        ADDR    progress, R4
        MOVQD   0, R5
        SVC
        .byte   OS_FILE
        BFS     tr_out
        MOVD    progress, R0
        CMPD    ROW_COUNT, R0
        BLS     tr_out
        MOVD    R0, R1
        ASHD    5, R1
        ADDR    results+256[R1:B], R2
        CMPQB   0, 0(R2)
        BNE     tr_out
        MOVB    4, 0(R2)
        MOVB    'H', 2(R2)
        SVC
        .byte   OS_INLINE, m_hung_e - m_hung
m_hung: .byte   'Row '
m_hung_e:
        MOVD    R0, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_hung2_e - m_hung2
m_hung2: .byte  ' did not finish, and is recorded as hung (H).', 13, 10
m_hung2_e:
tr_out: RET     0

tr_foreign:
        SVC
        .byte   OS_INLINE, m_for_e - m_for
m_for:  .byte   '{{RESULTS}} on this disc is not from this build of {{PROGRAM}}.', 13, 10
        .byte   'Rename or delete it (and {{RUN}}), then run again.', 13, 10
m_for_e:
        MOVD    H'F00044, R1
        SVC
        .byte   OS_SETVDT
        SVC
        .byte   OS_EXIT

; ---------------------------------------------------------------------------------------
; Printing.

print_hex:
        MOVQD   7, R3
        ADDQD   1, R3
ph_loop:
        ROTD    4, R2
        MOVD    R2, R1
        ANDD    15, R1
        MOVZBD  hexdigits[R1:B], R1
        SVC
        .byte   OS_WRCH
        ACBD    -1, R3, ph_loop
        RET     0

print_dec:
        MOVQD   0, R3
pd_div: MOVD    R2, R1
        REMD    10, R1
        ADDD    '0', R1
        MOVD    R1, TOS
        ADDQD   1, R3
        QUOD    10, R2
        CMPQD   0, R2
        BNE     pd_div
pd_out: MOVD    TOS, R1
        SVC
        .byte   OS_WRCH
        ACBD    -1, R3, pd_out
        RET     0

; ---------------------------------------------------------------------------------------
; Data.

hexdigits:
        .byte   '0123456789ABCDEF'
rname:  .byte   '{{RESULTS}}'
rname_e:
pname:  .byte   '{{RUN}}'
pname_e:

        .align  4
row_index:      .double 0
cur_row:        .double 0
cur_rec:        .double 0
cur_l:          .double 0
saved_sp:       .double 0
saved_sb:       .double 0
saved_fp:       .double 0
saved_mod:      .double 0
progress:       .double 0
t0:             .double 0
prev:           .double 0
p16:            .double 0
p256:           .double 0
m_ticks:        .double 0
m_spins:        .double 0
m_value:        .double 0
over_val:       .double 0
chk_fsr:        .double 0               ; what a check left: these six, in this order
chk_r0:         .double 0
chk_r1:         .double 0
chk_f0:         .double 0
chk_f1:         .double 0
chk_psr:        .double 0
b_rowa:         .double 0
b_lo:           .double 0
b_hi:           .double 0
b_mlo:          .double 0
b_mhi:          .double 0
b_thr:          .double 0
b_steps:        .double 0
clkbuf:         .blkb   8
wregs:          .blkb   32              ; R0-R6, then a spare word
wfregs:         .blkb   32              ; F0-F7: must follow wregs
trapped:        .byte   0, 0            ; the vector number, and "it trapped"
over_reg:       .byte   0
resumed:        .byte   0
        .align  4
entry_area:     .blkb   56
errbuf:         .blkb   84

; Buffers that string kernels may use.
        .align  4
buf1:           .blkb   256
buf2:           .blkb   256
