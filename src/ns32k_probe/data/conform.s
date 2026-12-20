; conform.s: the fixed part of CONFORM, which checks an emulator against what a real Acorn 32016
; second processor does. CONFORM is several programs, CONF1 and so on, that differ only in their tests. The
; generated source defines BUILD_HASH; after this file come the table `tests`, the kernels and the cases.
;
; The program runs under Acorn's Pandora, in supervisor mode, with its own virtual dispatch table, so
; that every trap comes here. A test is a kernel, which is a piece of code that ends by jumping to
; `capture`, and a table of cases to run it with.
;
; Everything about the machine that a case can set or check is held in a state of 40 double words:
;
;      0  R0 to R7          12  PSR, 16 bits          22  trap: its vector, or 255 for none
;      8  SP                13  FSR                   23  PC that the trap saved, or 0
;      9  FP                14  F0 to F7              24  the sandbox, 64 bytes
;     10  SB
;     11  MOD, 16 bits
;
; For each case the program makes three states: `in`, to start from; `expected`; and `mask`, the bits
; to compare. `in` is a copy of `defaults` with some changes, `expected` a copy of `in` with some changes, and
; `mask` is all ones with some changes. So whatever a case doesn't mention must not change. A case holds
; only the changes:
;
;      .byte   how many for in, for expected, for mask
;      then for each change: a byte, the state's index plus 40 times the form, which is one of:
;        0  a byte, sign-extended   1  a word, sign-extended   2  a double word
;        3  a byte n, then n double words for this index and those after it
;        4  a byte that replaces the low byte   5  a word that replaces the low word
;
; The program tests the processor that it runs on, so it uses plain instructions where it can: no string
; or block instructions, and no bit fields. If those that it uses are badly broken, it won't get as far as saying so.

        .org    H'1000
        .entry  start

start:  BR      main

; ---------------------------------------------------------------------------------------
; Things at addresses that the tests know (ns32k_probe/conform/model.py).

        .org    H'1100
sandbox:        .blkb   64              ; the test's stack starts at its end
sandbox_end:

kernel_at:      .double 0               ; the kernel to enter: see rc_go

        .org    H'1200
module1:        .double sandbox+16, links, 0, 0
module2:        .double sandbox+24, links2, H'1000, 0
links:          .double sandbox+8                       ; EXT(0): a variable
                .word   module2, xproc1 - H'1000        ; EXT(1): a procedure in module 2
                .word   module2, xproc2 - H'1000        ; EXT(2): one with arguments
                .double sandbox+40                      ; EXT(3): another variable
links2:         .double sandbox+48                      ; module 2's EXT(0)
                .word   module1, xproc3                 ; its EXT(1): a procedure in module 1

        .org    H'1240
translation:
{{TRANSLATION}}

; Procedures for CXP and CXPD. They report where they found themselves.
xproc1: SPRW    MOD, R1
        SPRD    SB, R2
        SPRD    SP, R3
        RXP     0
xproc2: MOVD    8(SP), R1               ; the argument
        ADDR    EXT(0), R2              ; by way of module 2's own link table
        RXP     4
xproc3: SPRW    MOD, R4
        RXP     0
xproc4: CXP     EXT(1)                  ; from module 2, back into module 1
        SPRW    MOD, R5
        RXP     0

; ---------------------------------------------------------------------------------------
; The virtual dispatch table, as in harness.s. Its handlers must stay below H'10000.

        .align  4
moddesc:        .double 0, 0, 0, 0
vdt:    .word   moddesc, h_nvi          ;  0 NVI
        .word   moddesc, h_nmi          ;  1 NMI
        .word   moddesc, h_abt          ;  2 ABT
        .word   moddesc, h_fpu          ;  3 FPU
        .word   moddesc, h_ill          ;  4 ILL
        .word   moddesc, h_svc          ;  5 SVC
        .word   moddesc, h_dvz          ;  6 DVZ
        .word   moddesc, h_flg          ;  7 FLG
        .word   moddesc, h_bpt          ;  8 BPT
        .word   moddesc, h_trc          ;  9 TRC
        .word   moddesc, h_und          ; 10 UND

        .align  2                       ; RETT at an even address: Rev. N's fault (UI85 pdf 4)
h_nvi:
h_nmi:  RETT    0

h_abt:  MOVB    2, got_trap
        BR      trapped
h_fpu:  MOVB    3, got_trap
        BR      trapped
h_ill:  MOVB    4, got_trap
        BR      trapped
h_svc:  MOVB    5, got_trap
        BR      trapped
h_dvz:  MOVB    6, got_trap
        BR      trapped
h_flg:  MOVB    7, got_trap
        BR      trapped
h_bpt:  MOVB    8, got_trap
        BR      trapped
h_trc:  MOVB    9, got_trap
        BR      trapped
h_und:  MOVB    10, got_trap

trapped:
        MOVD    R0, got
        MOVD    R1, got+4
        MOVD    R2, got+8
        MOVD    R3, got+12
        MOVD    R4, got+16
        MOVD    R5, got+20
        MOVD    R6, got+24
        MOVD    R7, got+28
        MOVD    0(SP), got_pc
        MOVZWD  4(SP), got_mod
        MOVZWD  6(SP), got_psr
        SPRD    FP, got_fp
        BISPSRW H'200                   ; look at the program's own stack pointer
        SPRD    SP, got_sp
        BICPSRW H'200
        ADJSPB  -8                      ; drop the trap's frame: we never return from it
        BR      captured

; Every kernel ends by coming here. Nothing may change before it is saved.
capture:
        MOVD    R0, got
        MOVD    R1, got+4
        MOVD    R2, got+8
        MOVD    R3, got+12
        MOVD    R4, got+16
        MOVD    R5, got+20
        MOVD    R6, got+24
        MOVD    R7, got+28
        SPRW    PSR, got_psr
        SPRD    SP, got_sp
        SPRD    FP, got_fp
        SPRD    SB, got_sb
        SPRW    MOD, got_mod
captured:
        LPRW    PSR, our_psr            ; whatever mode the kernel left, this is ours
        LPRD    SP, our_sp
        LPRW    MOD, module1_number
        LPRD    SB, module1
        CMPQB   0, uses_fpu
        BEQ     cd_memory
        SFSR    got_fsr
        MOVF    F0, got_f
        MOVF    F1, got_f+4
        MOVF    F2, got_f+8
        MOVF    F3, got_f+12
        MOVF    F4, got_f+16
        MOVF    F5, got_f+20
        MOVF    F6, got_f+24
        MOVF    F7, got_f+28
        LFSR    0
cd_memory:
        MOVD    16, R3
cd_l:   MOVD    sandbox-4[R3:D], got_memory-4[R3:D]
        ACBD    -1, R3, cd_l
        RET     0                       ; to whoever called run_case or find_fpu

; ---------------------------------------------------------------------------------------
; run_case: R5 = the case. Leaves the differences in the number `differences`, and R5 after the case.

run_case:
        MOVD    40, R3
rc_defaults:
        MOVD    defaults-4[R3:D], R0
        MOVD    R0, in-4[R3:D]
        MOVQD   -1, mask-4[R3:D]
        ACBD    -1, R3, rc_defaults

        MOVZBD  0(R5), R3
        MOVZBD  1(R5), R6
        MOVZBD  2(R5), R7
        ADDQD   3, R5
        ADDR    in, R2
        BSR     change
        MOVD    40, R3
rc_copy:
        MOVD    in-4[R3:D], R0
        MOVD    R0, expected-4[R3:D]
        MOVD    R0, got-4[R3:D]         ; for what isn't captured
        ACBD    -1, R3, rc_copy
        MOVD    R6, R3
        ADDR    expected, R2
        BSR     change
        MOVD    R7, R3
        ADDR    mask, R2
        BSR     change
        MOVD    R5, next_case

        MOVD    16, R3
rc_sandbox:
        MOVD    in_memory-4[R3:D], sandbox-4[R3:D]
        ACBD    -1, R3, rc_sandbox
        MOVQD   0, got_psr
        MOVQD   0, got_mod

        CMPQB   0, uses_fpu
        BEQ     rc_enter
        MOVF    in_f, F0
        MOVF    in_f+4, F1
        MOVF    in_f+8, F2
        MOVF    in_f+12, F3
        MOVF    in_f+16, F4
        MOVF    in_f+20, F5
        MOVF    in_f+24, F6
        MOVF    in_f+28, F7
        LFSR    in_fsr
rc_enter:
        BSR     rc_go                   ; `captured` returns from this
        MOVQD   0, R4
        MOVD    40, R3
rc_compare:
        MOVD    got-4[R3:D], R0
        XORD    expected-4[R3:D], R0
        ANDD    mask-4[R3:D], R0
        CMPQD   0, R0
        BEQ     rc_same
        ADDQD   1, R4
rc_same:
        ACBD    -1, R3, rc_compare
        MOVD    R4, differences
        MOVD    next_case, R5
        RET     0

rc_go:  SPRD    SP, our_sp
        LPRD    SP, in_sp
        LPRD    FP, in_fp
        LPRB    UPSR, in_psr
        MOVD    in, R0
        MOVD    in+4, R1
        MOVD    in+8, R2
        MOVD    in+12, R3
        MOVD    in+16, R4
        MOVD    in+20, R5
        MOVD    in+24, R6
        MOVD    in+28, R7
        JUMP    0((kernel_at - sandbox - 16)(SB))       ; SB is sandbox+16, and no register is free

; change: make R3 changes, read from R5, to the state at R2. Uses R0, R1.
change: CMPQD   0, R3
        BEQ     ch_end
ch_l:   MOVZBD  0(R5), R0
        ADDQD   1, R5
        MOVQD   0, R1                   ; R1 = the form, R0 = the index
ch_form:
        CMPD    40, R0
        BHI     ch_formed
        SUBD    40, R0
        ADDQD   1, R1
        BR      ch_form
ch_formed:
        CMPQD   4, R1
        BEQ     ch_low_byte
        CMPQD   5, R1
        BEQ     ch_low_word
        CMPQD   0, R1
        BEQ     ch_byte
        CMPQD   1, R1
        BEQ     ch_word
        CMPQD   2, R1
        BEQ     ch_double
        MOVZBD  0(R5), R1               ; a run
        ADDQD   1, R5
ch_run: MOVD    0(R5), 0(R2)[R0:D]
        ADDQD   4, R5
        ADDQD   1, R0
        ACBD    -1, R1, ch_run
        BR      ch_next
ch_low_byte:
        MOVB    0(R5), 0(R2)[R0:D]
        ADDQD   1, R5
        BR      ch_next
ch_low_word:
        MOVW    0(R5), 0(R2)[R0:D]
        ADDQD   2, R5
        BR      ch_next
ch_byte:
        MOVXBD  0(R5), 0(R2)[R0:D]
        ADDQD   1, R5
        BR      ch_next
ch_word:
        MOVXWD  0(R5), 0(R2)[R0:D]
        ADDQD   2, R5
        BR      ch_next
ch_double:
        MOVD    0(R5), 0(R2)[R0:D]
        ADDQD   4, R5
ch_next:
        ACBD    -1, R3, ch_l
ch_end: RET     0

; ---------------------------------------------------------------------------------------

main:   MOVD    R0, entry_state         ; as Pandora entered us
        MOVD    R1, entry_state+4
        MOVD    R2, entry_state+8
        MOVD    R3, entry_state+12
        MOVD    R4, entry_state+16
        SPRD    SP, entry_state+20
        SPRD    SB, entry_state+24
        SPRW    MOD, entry_state+28
        SPRB    UPSR, entry_state+30

        SVC
        .byte   OS_SVR
        SPRW    PSR, entry_state+32
        SPRW    PSR, our_psr
        SPRD    INTBASE, entry_state+36
        LPRW    MOD, module1_number
        LPRD    SB, module1

        BSR     read_arguments          ; before anything else uses the I/O processor's command line
        ADDR    vdt, R1
        SVC
        .byte   OS_SETVDT

        MOVQD   1, out_to
        MOVB    22, R1                  ; MODE 3: 80 columns, 25 lines
        SVC
        .byte   OS_WRCH
        MOVQD   3, R1
        SVC
        .byte   OS_WRCH
        BSR     read_options
        BSR     open_log                ; first, so that everything below is in it
        BSR     say
        .byte   m_title_e - m_title
m_title: .byte  '{{NAME}}: does this behave like an Acorn 32016 second processor?  Build '
m_title_e:
        MOVD    BUILD_HASH, R2
        BSR     print_hex
        BSR     newline
        CMPQB   0, stop
        BNE     m_help
        BSR     say                     ; how Pandora entered us
        .byte   m_entry_e - m_entry
m_entry: .byte  'Started with SP '
m_entry_e:
        MOVD    entry_state+20, R2
        BSR     print_hex
        BSR     say
        .byte   m_ent2_e - m_ent2
m_ent2: .byte   ', UPSR '
m_ent2_e:
        MOVZBD  entry_state+30, R2
        BSR     print_hex
        BSR     say
        .byte   m_ent3_e - m_ent3
m_ent3: .byte   ', INTBASE '
m_ent3_e:
        MOVD    entry_state+36, R2
        BSR     print_hex
        BSR     newline

        TBITB   2, options              ; paged?
        BFC     m_fpu
        MOVB    14, R1
        SVC
        .byte   OS_WRCH
m_fpu:  BSR     find_fpu
        CMPQB   0, have_fpu
        BNE     m_run
        BSR     say
        .byte   m_nofpu_e - m_nofpu
m_nofpu: .byte  'There is no floating-point unit, so its tests are skipped.'
m_nofpu_e:
        BSR     newline
m_run:  BSR     run_all
        BSR     summary
        BSR     close_log
        TBITB   2, options
        BFC     m_end
        MOVB    15, R1
        SVC
        .byte   OS_WRCH

m_end:  CMPQB   0, log_failed           ; its message has long since scrolled away
        BEQ     finish
        BSR     say
        .byte   m_nolog_e - m_nolog
m_nolog: .byte  'THE LOG IS MISSING OR INCOMPLETE: it could not be written.'
m_nolog_e:
        BSR     newline
        BR      finish

m_help: BSR     newline
        ADDR    help, R1
        MOVD    help_end - help, R2
        BSR     puts

finish: MOVD    H'F00044, R1            ; give Pandora back its own table
        SVC
        .byte   OS_SETVDT
        LPRW    MOD, entry_state+28
        SVC
        .byte   OS_EXIT

; Does MOVF trap? Then there is no FPU, or it isn't turned on.
find_fpu:
        MOVQB   0, uses_fpu
        MOVD    255, got_trap
        BSR     ff_try
        CMPD    255, got_trap
        SEQB    have_fpu
        RET     0
ff_try: SPRD    SP, our_sp
        MOVF    F0, F0
        BR      capture

; ---------------------------------------------------------------------------------------
; run_all: every test that the options choose.

run_all:
        MOVQD   0, number
        MOVQD   0, heading
        ADDR    tests, test
ra_next:
        MOVD    test, R7
        MOVZWD  0(R7), R0               ; what sort of entry
        CMPD    255, R0
        BEQ     ra_done
        TBITB   2, R0
        BFC     ra_test
        MOVD    R7, heading             ; a heading: print it when one of its tests runs
        BR      ra_step
ra_test:
        ADDQD   1, number
        BSR     chosen
        BFC     ra_step
        BSR     run_test
        SVC                             ; ESCAPE stops the run
        .byte   OS_ESCAPE
        BFC     ra_step
        MOVD    H'7E, R1
        SVC
        .byte   OS_BYTE
        BSR     newline
        BSR     say
        .byte   m_esc_e - m_esc
m_esc:  .byte   'Stopped by ESCAPE.'
m_esc_e:
        BSR     newline
        BR      ra_done
ra_step:
        ADDD    20, test
        BR      ra_next
ra_done:
        RET     0

; chosen: F = 1 if test R7, number `number`, is to be run.
chosen: CMPD    first_test, number
        BHI     cn_no
        CMPD    number, last_test
        BHI     cn_no
        MOVZBD  2(R7), R0
        BSR     kind_number
        TBITB   R1, kinds
        RET     0
cn_no:  BICPSRB H'20
        RET     0

; kind_number: R1 = 0 to 4 for the letter in R0: M, B, D, P or T. 5 if it is none of them.
kind_number:
        MOVQD   0, R1
kn_l:   CMPB    kind_letters[R1:B], R0
        BEQ     kn_end
        ADDQD   1, R1
        CMPQD   5, R1
        BNE     kn_l
kn_end: RET     0

; run_test: R7 = the test's entry:
;   0  .word   what it is: bit 0 needs the FPU, bit 1 timing, bit 2 a heading; or 255, the end
;   2  .byte   the kind's letter, then the length of the title
;   4  .word   how many cases
;   6  .word   0
;   8  .double the kernel, the title, the cases

run_test:
        TBITB   1, options              ; failures only?
        BFS     rt_quiet
        BSR     print_line
        BR      rt_go
rt_quiet:
        MOVD    number, R2              ; just the number, to be written over
        BSR     screen_only
        BSR     print_dec4
        BSR     out_as_before
        MOVB    13, R1
        SVC
        .byte   OS_WRCH
rt_go:  MOVD    test, R7
        MOVZBD  0(R7), R0
        ANDD    1, R0
        MOVB    R0, uses_fpu
        CMPQB   0, R0
        BEQ     rt_able
        CMPQB   0, have_fpu
        BNE     rt_able
        MOVQB   0, uses_fpu
        MOVQD   2, R4                   ; skipped
        BR      rt_mark
rt_able:
        BSR     do_cases
        MOVQD   0, R4                   ; passed
        CMPQD   0, failed_cases
        BEQ     rt_mark
        MOVQD   1, R4                   ; failed
rt_mark:
        MOVD    R4, outcome             ; count it: counts[kind][outcome]
        MOVD    test, R7
        MOVZBD  2(R7), R0
        BSR     kind_number
        MULD    3, R1
        ADDD    R4, R1
        ADDQD   1, counts[R1:D]

        TBITB   1, options
        BFC     rt_print
        BSR     screen_only             ; rub the number out
        ADDR    blanks, R1
        MOVQD   4, R2
        BSR     puts
        BSR     out_as_before
        MOVB    13, R1
        SVC
        .byte   OS_WRCH
        CMPQD   1, outcome
        BNE     rt_end                  ; failures only, and this isn't one
        BSR     print_line
rt_print:
        MOVD    outcome, R1
        MULD    6, R1
        ADDR    marks[R1:B], R1
        MOVQD   6, R2
        BSR     puts
        BSR     newline
        CMPQD   1, outcome
        BNE     rt_end
        MOVD    failures, R0            ; remember which
        CMPD    R0, MOST_FAILURES
        BHS     rt_count
        MOVW    number, failure_numbers[R0:W]
rt_count:
        ADDQD   1, failures
        BSR     report
rt_end: RET     0

; print_line: the group's heading, if it hasn't been printed, then "  12 M title".
print_line:
        MOVD    heading, R7
        CMPQD   0, R7
        BEQ     pl_test
        MOVQD   0, heading
        BSR     newline
        MOVD    12(R7), R1
        MOVZBD  3(R7), R2
        BSR     puts
        BSR     newline
pl_test:
        MOVD    number, R2
        BSR     print_dec4
        MOVB    ' ', R1
        BSR     putc
        MOVD    test, R7
        MOVB    2(R7), R1
        BSR     putc
        MOVB    ' ', R1
        BSR     putc
        MOVD    12(R7), R1
        MOVZBD  3(R7), R2
        BSR     puts
        MOVD    test, R7
        MOVZBD  3(R7), R0
        MOVD    66, R2                  ; line up the marks
        SUBD    R0, R2
        ADDR    blanks, R1
        BR      puts

; do_cases: run the cases of `test`. failed_cases = how many failed.
do_cases:
        MOVQD   0, failed_cases
        MOVD    test, R7
        MOVD    8(R7), kernel_at
        MOVD    16(R7), R5
        MOVZWD  4(R7), cases_left
        TBITB   1, 0(R7)
        BFS     do_timing
dc_l:   BSR     run_case
        CMPQD   0, differences
        BEQ     dc_next
        ADDQD   1, failed_cases
dc_next:
        ACBD    -1, cases_left, dc_l
        RET     0

; ---------------------------------------------------------------------------------------
; Timing. The single case is: passes of the loop, hundredths of a second expected and allowed
; either way, then R0 to R7 and F0 to F7. The kernel ends with RET 0.

do_timing:
        MOVD    R5, next_case
        CMPQB   0, uses_fpu
        BEQ     dt_start
        MOVF    44(R5), F0
        MOVF    48(R5), F1
        MOVF    52(R5), F2
        MOVF    56(R5), F3
        MOVF    60(R5), F4
        MOVF    64(R5), F5
        MOVF    68(R5), F6
        MOVF    72(R5), F7
        LFSR    0
dt_start:
        BSR     read_clock              ; start as the clock ticks
        MOVD    R0, R6
dt_edge:
        BSR     read_clock
        CMPD    R0, R6
        BEQ     dt_edge
        MOVD    R0, started
        MOVD    next_case, R5
        ADDR    dt_back, TOS
        MOVD    kernel_at, TOS
        MOVD    12(R5), R0
        MOVD    16(R5), R1
        MOVD    20(R5), R2
        MOVD    24(R5), R3
        MOVD    28(R5), R4
        MOVD    36(R5), R6
        MOVD    0(R5), R7
        MOVD    32(R5), R5
        BICPSRW H'800                   ; no interrupts while we time
        RET     0
dt_back:
        BISPSRW H'800
        BSR     read_clock
        SUBD    started, R0
        MOVD    R0, took
        MOVD    next_case, R5
        SUBD    4(R5), R0
        ABSD    R0, R0
        CMPD    R0, 8(R5)
        BLE     dt_end
        MOVQD   1, failed_cases
dt_end: RET     0

; read_clock: R0 = the low half of the BBC's clock, in hundredths of a second (OS_WORD 1).
read_clock:
        MOVQD   1, R1
        ADDR    clock, R2
        SVC
        .byte   OS_WORD
        MOVD    clock, R0
        RET     0

; ---------------------------------------------------------------------------------------
; report: say what went wrong with `test`, on the screen if it was asked for, and in the log. The cases run
; again, and the first few that fail are described.

report: MOVD    out_to, R0
        MOVD    R0, was_out_to
        TBITB   0, options              ; details on the screen?
        BFS     rp_go
        ANDD    2, R0
        MOVD    R0, out_to
rp_go:  CMPQD   0, out_to
        BEQ     rp_end
        MOVD    test, R7
        TBITB   1, 0(R7)
        BFS     rp_timing
        MOVD    failed_cases, to_report
        MOVQD   0, reported
        MOVD    16(R7), R5
        MOVQD   1, case_number
rp_l:   BSR     run_case
        MOVD    R5, R7
        CMPQD   0, differences
        BEQ     rp_next
        MOVD    R7, TOS
        BSR     describe
        MOVD    TOS, R7
        ADDQD   1, reported
        CMPD    reported, report_limit
        BHS     rp_more
rp_next:
        MOVD    R7, R5
        ADDQD   1, case_number
        MOVD    test, R7
        MOVZWD  4(R7), R0
        CMPD    case_number, R0
        BLS     rp_l
        BR      rp_end
rp_more:
        MOVD    to_report, R2
        SUBD    reported, R2
        CMPQD   0, R2
        BGE     rp_end
        BSR     indent                  ; which uses R2
        MOVD    to_report, R2
        SUBD    reported, R2
        MOVQD   0, R4
        BSR     print_dec
        BSR     say
        .byte   m_more_e - m_more
m_more: .byte   ' more cases failed'
m_more_e:
        BSR     newline
rp_end: MOVD    was_out_to, out_to
        RET     0

rp_timing:
        BSR     indent
        BSR     say
        .byte   m_took_e - m_took
m_took: .byte   'took '
m_took_e:
        MOVD    took, R2
        MOVQD   0, R4
        BSR     print_dec
        BSR     say
        .byte   m_tk2_e - m_tk2
m_tk2:  .byte   ' hundredths of a second; the board takes '
m_tk2_e:
        MOVD    test, R7
        MOVD    16(R7), R7
        MOVD    4(R7), R2
        MOVQD   0, R4
        BSR     print_dec
        BSR     newline
        BR      rp_end

; describe: the case just run: what it started with, then each difference.
describe:
        BSR     indent
        BSR     say
        .byte   m_case_e - m_case
m_case: .byte   'case '
m_case_e:
        MOVD    case_number, R2
        MOVQD   0, R4
        BSR     print_dec
        MOVB    ':', R1
        BSR     putc
        MOVQD   0, R7
        MOVQD   0, on_line
ds_in:  CMPD    in[R7:D], defaults[R7:D]
        BEQ     ds_in_next
        CMPQD   5, on_line
        BNE     ds_in_show
        BSR     newline
        BSR     indent
        MOVQD   0, on_line
ds_in_show:
        ADDQD   1, on_line
        MOVB    ' ', R1
        BSR     putc
        BSR     print_slot
        MOVB    '=', R1
        BSR     putc
        MOVD    in[R7:D], R2
        BSR     print_value
ds_in_next:
        ADDQD   1, R7
        CMPD    40, R7
        BNE     ds_in
        BSR     newline
        MOVQD   0, R7
ds_out: MOVD    got[R7:D], R0
        XORD    expected[R7:D], R0
        ANDD    mask[R7:D], R0
        CMPQD   0, R0
        BEQ     ds_out_next
        BSR     indent
        BSR     indent
        BSR     print_slot
        BSR     say
        .byte   m_got_e - m_got
m_got:  .byte   '  got '
m_got_e:
        MOVD    got[R7:D], R2
        BSR     print_value
        BSR     say
        .byte   m_exp_e - m_exp
m_exp:  .byte   '  expected '
m_exp_e:
        MOVD    expected[R7:D], R2
        BSR     print_value
        MOVD    mask[R7:D], R2
        CMPQD   -1, R2
        BEQ     ds_line
        MOVD    R2, TOS
        BSR     say
        .byte   m_bits_e - m_bits
m_bits: .byte   '  comparing bits '
m_bits_e:
        MOVD    TOS, R2
        BSR     print_hex
ds_line:
        BSR     newline
ds_out_next:
        ADDQD   1, R7
        CMPD    40, R7
        BNE     ds_out
        RET     0

; print_slot: the name of the state's double word R7.
print_slot:
        CMPD    24, R7
        BHI     ps_name
        MOVB    '+', R1                 ; the sandbox, by its offset
        BSR     putc
        MOVD    R7, R2
        SUBD    24, R2
        MULD    4, R2
        MOVQD   0, R4
        BR      print_dec
ps_name:
        MOVD    R7, R1
        MULD    4, R1
        ADDR    slot_names[R1:B], R1
        MOVQD   4, R2
        BR      puts

; print_value: R2, as the state's double word R7 is best shown.
print_value:
        CMPD    22, R7
        BNE     print_hex
        CMPD    255, R2
        BNE     pv_trap
        BSR     say
        .byte   4, 'none'
        RET     0
pv_trap:
        MULD    3, R2
        ADDR    trap_names[R2:B], R1
        MOVQD   3, R2
        BR      puts

; ---------------------------------------------------------------------------------------
; summary: for each kind, how many passed, failed and were skipped, then the numbers that failed.

summary:
        BSR     newline
        BSR     say
        .byte   m_head_e - m_head
m_head: .byte   '                                passed  failed  skipped'
m_head_e:
        BSR     newline
        MOVQD   0, R7
su_l:   MOVD    R7, R6                  ; nothing of this kind?
        MULD    3, R6
        MOVD    counts[R6:D], R0
        ADDD    counts+4[R6:D], R0
        ADDD    counts+8[R6:D], R0
        CMPQD   0, R0
        BEQ     su_next
        MOVB    kind_letters[R7:B], R1
        BSR     putc
        MOVB    ' ', R1
        BSR     putc
        MOVD    R7, R1
        MULD    30, R1
        ADDR    kind_names[R1:B], R1
        MOVD    30, R2
        BSR     puts
        MOVD    R7, R6
        MULD    3, R6
        MOVD    counts[R6:D], R2
        BSR     print_dec6
        MOVD    counts+4[R6:D], R2
        BSR     print_dec8
        MOVD    counts+8[R6:D], R2
        BSR     print_dec8
        BSR     newline
su_next:
        ADDQD   1, R7
        CMPQD   5, R7
        BNE     su_l
        BSR     newline
        CMPQD   0, failures
        BNE     su_failed
        BSR     say
        .byte   m_ok_e - m_ok
m_ok:   .byte   'Everything that ran passed.'
m_ok_e:
        BR      newline
su_failed:
        BSR     say
        .byte   m_bad_e - m_bad
m_bad:  .byte   'Failed:'
m_bad_e:
        MOVQD   0, R7
        MOVQD   0, on_line
su_n:   CMPD    R7, failures
        BHS     su_end
        CMPD    R7, MOST_FAILURES
        BHS     su_many
        CMPD    14, on_line
        BNE     su_show
        BSR     newline
        BSR     say
        .byte   7, '       '
        MOVQD   0, on_line
su_show:
        ADDQD   1, on_line
        MOVB    ' ', R1
        BSR     putc
        MOVZWD  failure_numbers[R7:W], R2
        MOVQD   0, R4
        BSR     print_dec
        ADDQD   1, R7
        BR      su_n
su_many:
        BSR     say
        .byte   4, ' ...'
su_end: BR      newline

; ---------------------------------------------------------------------------------------
; The command line. OS_ARGS gives its address in the I/O processor, and OS_WORD 5 reads it a byte at a
; time (Pandora Definition 2.1.12).

read_arguments:
        MOVQD   0, R7                   ; its length
        MOVQD   1, R1
        MOVQD   0, R2
        SVC
        .byte   OS_ARGS
        BFS     ar_end
        MOVD    R3, byte_at
ar_l:   MOVQD   5, R1
        ADDR    byte_at, R2
        SVC
        .byte   OS_WORD
        BFS     ar_end
        MOVZBD  byte_at+4, R0
        CMPB    R0, ' '                 ; the RETURN at its end, or anything else that isn't text
        BLO     ar_end
        CMPB    R0, 'a'
        BLO     ar_store
        CMPB    R0, 'z'
        BHI     ar_store
        BICB    H'20, R0                ; capitals
ar_store:
        MOVB    R0, arguments[R7:B]
        ADDQD   1, R7
        ADDQD   1, byte_at
        CMPD    78, R7
        BNE     ar_l
ar_end: MOVQB   0, arguments[R7:B]
        RET     0

read_options:
        ADDR    arguments, R7
ro_l:   BSR     skip_blanks
        CMPQB   0, 0(R7)
        BEQ     ro_end
        CMPB    '-', 0(R7)
        BNE     ro_bad
        MOVB    1(R7), R0
        ADDQD   2, R7
        MOVQD   0, R1
        CMPB    'D', R0
        BEQ     ro_flag
        MOVQD   1, R1
        CMPB    'F', R0
        BEQ     ro_flag
        MOVQD   2, R1
        CMPB    'P', R0
        BEQ     ro_flag
        CMPB    'A', R0
        BEQ     ro_all
        CMPB    'K', R0
        BEQ     ro_kinds
        CMPB    'T', R0
        BEQ     ro_tests
        CMPB    'L', R0
        BEQ     ro_log
        CMPB    'N', R0
        BEQ     ro_nolog
ro_bad: MOVQB   1, stop                 ; -H, or something we don't know
        RET     0
ro_flag:
        SBITB   R1, options
        BR      ro_l
ro_all: MOVQD   -1, report_limit
        BR      ro_l
ro_kinds:
        BSR     skip_blanks
        MOVQB   0, kinds
        BSR     no_default_log
rk_l:   MOVB    0(R7), R0
        CMPB    'A', R0
        BHI     ro_l
        BSR     kind_number
        CMPQD   5, R1
        BEQ     ro_bad
        SBITB   R1, kinds
        ADDQD   1, R7
        BR      rk_l
ro_tests:
        BSR     skip_blanks
        BSR     read_number
        CMPQD   0, R1
        BEQ     ro_bad
        MOVD    R1, first_test
        MOVD    R1, last_test
        BSR     no_default_log
        CMPB    '-', 0(R7)
        BNE     ro_l
        CMPB    '0', 1(R7)              ; -T 5- is from 5 on, and -T 5 -D two options
        BHI     rt_open
        CMPB    1(R7), '9'
        BHI     rt_open
        ADDQD   1, R7
        BSR     read_number
        MOVD    R1, last_test
        BR      ro_l
rt_open:
        CMPB    1(R7), ' '
        BHI     ro_l
        ADDQD   1, R7
        MOVD    H'7FFF, last_test
        BR      ro_l
ro_nolog:
        MOVQD   0, log_name_length
        BR      ro_l
ro_log: BSR     skip_blanks
        MOVD    R7, log_name
        MOVQD   0, R3
rl_l:   CMPB    0(R7), ' '
        BLS     rl_end
        ADDQD   1, R7
        ADDQD   1, R3
        BR      rl_l
rl_end: MOVD    R3, log_name_length
        CMPQD   0, R3
        BEQ     ro_bad
        BR      ro_l
ro_end: RET     0

; A run of only some tests mustn't replace the log of a whole one, so it has a log only if it names one.
no_default_log:
        ADDR    default_log, R0
        CMPD    R0, log_name
        BNE     nd_end
        MOVQD   0, log_name_length
nd_end: RET     0

open_log:
        CMPQB   0, stop
        BNE     nd_end
        CMPQD   0, log_name_length
        BEQ     nd_end
        MOVD    H'80, R1                ; open for output
        MOVD    log_name, R2
        MOVD    log_name_length, R3
        SVC
        .byte   OS_FIND
        BFS     log_error
        MOVD    R1, log_handle
        MOVQD   3, out_to               ; the screen and the log
        RET     0

skip_blanks:
        CMPB    ' ', 0(R7)
        BNE     sk_end
        ADDQD   1, R7
        BR      skip_blanks
sk_end: RET     0

; read_number: R1 = the decimal number at R7.
read_number:
        MOVQD   0, R1
rn_l:   MOVZBD  0(R7), R0
        SUBD    '0', R0
        CMPD    R0, 9
        BHI     rn_end
        MULD    10, R1
        ADDD    R0, R1
        ADDQD   1, R7
        BR      rn_l
rn_end: RET     0

; ---------------------------------------------------------------------------------------
; Output. out_to: bit 0 the screen, bit 1 the log. These keep R4 to R7.

screen_only:
        MOVD    out_to, was_out_to
        MOVQD   1, out_to
        RET     0
out_as_before:
        MOVD    was_out_to, out_to
        RET     0

say:    MOVD    0(SP), R1               ; print the string after the call: its length, then the text
        MOVZBD  0(R1), R2
        ADDQD   1, R1
        ADDR    0(R1)[R2:B], 0(SP)

puts:   CMPQD   0, R2                   ; print R2 characters from R1
        BGE     pu_end
        TBITB   0, out_to
        BFC     pu_log
        SVC
        .byte   OS_STRING
pu_log: TBITB   1, out_to
        BFC     pu_end
pu_l:   MOVB    0(R1), R0
        BSR     log_byte
        ADDQD   1, R1
        ACBD    -1, R2, pu_l
pu_end: RET     0

putc:   TBITB   0, out_to               ; print the character in R1
        BFC     pc_log
        SVC
        .byte   OS_WRCH
pc_log: TBITB   1, out_to
        BFC     pc_end
        MOVB    R1, R0
        BR      log_byte
pc_end: RET     0

newline:
        TBITB   0, out_to
        BFC     nl_log
        SVC
        .byte   OS_NEWL
nl_log: TBITB   1, out_to
        BFC     pc_end
        MOVB    13, R0

log_byte:                               ; add R0 to the log's buffer. Uses R3
        MOVD    log_count, R3
        MOVB    R0, log_buffer[R3:B]
        ADDQD   1, log_count
        CMPD    LOG_SIZE - 1, R3
        BHI     pc_end

flush_log:
        CMPQD   0, log_count
        BEQ     pc_end
        SAVE    [R0, R1, R2, R4, R5]
        MOVQD   2, R1                   ; put bytes, at the end
        MOVD    log_handle, R2
        ADDR    log_buffer, R3
        MOVD    log_count, R4
        MOVQD   0, R5
        SVC
        .byte   OS_GBPB
        MOVQD   0, log_count
        BFC     fl_end
        MOVQD   1, out_to
        BSR     log_error
fl_end: RESTORE [R0, R1, R2, R4, R5]
        RET     0

close_log:
        TBITB   1, out_to
        BFC     pc_end
        BSR     flush_log
        MOVQD   0, R1
        MOVD    log_handle, R2
        SVC
        .byte   OS_FIND
        BFC     pc_end

log_error:                              ; the log can't be written: say why, and go on without it
        MOVQD   1, out_to
        BSR     newline
        BSR     say
        .byte   m_lerr_e - m_lerr
m_lerr: .byte   'No log: '
m_lerr_e:
        ADDR    error_buffer, R1
        MOVD    80, R2
        SVC
        .byte   OS_ERROR
        ADDR    error_buffer, R1
        BSR     puts
        BSR     newline
        MOVQB   1, log_failed
        RET     0

indent: BSR     say
        .byte   7, '       '
        RET     0

print_hex:                              ; R2 as eight digits
        SAVE    [R6, R7]
        MOVD    R2, R6
        MOVD    8, R7
ph_l:   ROTD    4, R6
        MOVD    R6, R1
        ANDD    15, R1
        MOVB    hex_digits[R1:B], R1
        BSR     putc
        ACBD    -1, R7, ph_l
        RESTORE [R6, R7]
        RET     0

print_dec8:
        MOVD    8, R4
        BR      print_dec
print_dec6:
        MOVQD   6, R4
        BR      print_dec
print_dec4:
        MOVQD   4, R4
print_dec:                              ; R2, at least R4 characters wide
        MOVQD   0, R3
pd_l:   MOVD    R2, R1
        REMD    10, R1
        ADDD    '0', R1
        MOVD    R1, TOS
        ADDQD   1, R3
        QUOD    10, R2
        CMPQD   0, R2
        BNE     pd_l
        SUBD    R3, R4
        MOVD    R3, R5
pd_pad: CMPQD   0, R4
        BGE     pd_out
        MOVB    ' ', R1
        BSR     putc
        ADDQD   -1, R4
        BR      pd_pad
pd_out: MOVD    TOS, R1
        BSR     putc
        ACBD    -1, R5, pd_out
        RET     0

; ---------------------------------------------------------------------------------------

LOG_SIZE:       .equ    512
MOST_FAILURES:  .equ    400

marks:          .byte   '[pass][fail][skip]'
kind_letters:   .byte   'MBDPT', 0
kind_names:
        .byte   'Measured on the board         '
        .byte   'Quirk: undocumented or a fault'
        .byte   'Documented by National        '
        .byte   'Pandora and the board         '
        .byte   'Timing, measured              '
hex_digits:     .byte   '0123456789ABCDEF'
trap_names:     .byte   'NVINMIABTFPUILLSVCDVZFLGBPTTRCUND'
slot_names:     .byte   'R0  R1  R2  R3  R4  R5  R6  R7  SP  FP  SB  MOD PSR FSR '
                .byte   'F0  F1  F2  F3  F4  F5  F6  F7  trapPC  '
blanks:         .byte   '                                                                      '
help:   .byte   '{{NAME}} [options]', 10, 13, 10, 13
        .byte   '-L file    Write the log, with the details of each failure, to this file. A run', 10, 13
        .byte   '           of all the tests writes one to {{LOG_NAME}} anyway', 10, 13
        .byte   '-N         No log', 10, 13
        .byte   '-D         Show the details on the screen too', 10, 13
        .byte   '-A         Give details of every failing case, not just the first four of a test', 10, 13
        .byte   '-F         List only the tests that fail', 10, 13
        .byte   '-T n       Run only test n. Also -T n-m, and -T n- for n onwards', 10, 13
        .byte   '-K letters Run only these kinds: M measured on the board, B quirk, undoc-', 10, 13
        .byte   '           umented or a fault, D documented, P Pandora and the board, T timing', 10, 13
        .byte   '-P         Stop at each screenful. SHIFT continues', 10, 13
        .byte   'ESCAPE stops the run.', 10, 13
help_end:

        .align  4
entry_state:    .blkd   10
module1_number: .double module1
our_psr:        .double 0
our_sp:         .double 0
test:           .double 0
number:         .double 0
heading:        .double 0
outcome:        .double 0
next_case:      .double 0
cases_left:     .double 0
failed_cases:   .double 0
differences:    .double 0
case_number:    .double 0
reported:       .double 0
to_report:      .double 0
report_limit:   .double 4
on_line:        .double 0
started:        .double 0
took:           .double 0
failures:       .double 0
first_test:     .double 1
last_test:      .double H'7FFF
out_to:         .double 1
was_out_to:     .double 1
log_handle:     .double 0
log_name:       .double default_log
log_name_length: .double default_log_end - default_log
log_failed:     .double 0
default_log:    .byte   '{{LOG_NAME}}'
default_log_end:
        .align  4
log_count:      .double 0
options:        .double 0               ; bit 0 -D, 1 -F, 2 -P
kinds:          .double H'1F
stop:           .double 0
have_fpu:       .double 0
uses_fpu:       .double 0
clock:          .blkb   8
byte_at:        .blkb   8
counts:         .blkd   15

defaults:
        .double H'C0DE0000, H'C0DE1111, H'C0DE2222, H'C0DE3333
        .double H'C0DE4444, H'C0DE5555, H'C0DE6666, H'C0DE7777
        .double sandbox+64, sandbox+32, sandbox+16, module1, H'A00, 0
        .long   1.0, 2.0, 3.0, 4.0
        .double 255, 0
        .double H'83828180, H'87868584, H'8B8A8988, H'8F8E8D8C
        .double H'93929190, H'97969594, H'9B9A9998, H'9F9E9D9C
        .double H'A3A2A1A0, H'A7A6A5A4, H'ABAAA9A8, H'AFAEADAC
        .double H'B3B2B1B0, H'B7B6B5B4, H'BBBAB9B8, H'BFBEBDBC
in:             .blkd   40
expected:       .blkd   40
mask:           .blkd   40
got:            .blkd   40
in_sp:          .equ    in+32
in_fp:          .equ    in+36
in_psr:         .equ    in+48
in_fsr:         .equ    in+52
in_f:           .equ    in+56
in_memory:      .equ    in+96
got_sp:         .equ    got+32
got_fp:         .equ    got+36
got_sb:         .equ    got+40
got_mod:        .equ    got+44
got_psr:        .equ    got+48
got_fsr:        .equ    got+52
got_f:          .equ    got+56
got_trap:       .equ    got+88
got_pc:         .equ    got+92
got_memory:     .equ    got+96

failure_numbers: .blkw  MOST_FAILURES
arguments:      .blkb   80
error_buffer:   .blkb   84
log_buffer:     .blkb   LOG_SIZE
