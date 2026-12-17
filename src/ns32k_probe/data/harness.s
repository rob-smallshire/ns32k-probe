; harness.s: the fixed part of the probe program. The generated source defines TEST_COUNT,
; SUITE_HASH, run_tests, suite_title, suite_title_end, results and results_end, then
; includes this file.
;
; The program runs under Acorn's Pandora. It enters supervisor mode (OS_SVR), installs its
; own virtual dispatch table (OS_SETVDT) so that every trap comes here, runs each test with a
; known register and flag state, and records the outcome in the results buffer, which it
; saves to the file {{RESULTS}} after each group. Before each test it saves the test's number in
; {{RUN}}, so that after a hang the next run can mark that test as hung and carry on.
;
; Layouts shared with the host (ns32k_probe/model.py, results.py):
;
;   results header (256 bytes)          record (128 bytes), and the capture area
;     0  '{{MAGIC}}'                           0  status: 0 not run, 2 done, 3 trapped, 4 hung
;     4  format version (word)            1  trap: vector number (0 NVI .. 10 UND)
;     6  record size (word)               2  mark printed on screen
;     8  test count                       4  trap PC
;    12  suite hash                       8  MOD (low word) and PSR (high word) at the trap
;    16  runs started                    12  R0-R7 after the test (or at the trap)
;    20  complete (1 when finished)      44  PSR after the test (word)
;    24  entry R0-R7                     48  FSR (FPU tests)
;    56  entry SP, FP, SB                52  F0-F7 (FPU tests)
;    68  entry MOD (word), UPSR (byte)   84  the 32-byte sandbox after the test
;    72  PSR after OS_SVR (word)
;    76  INTBASE
;    80  OS_VERSION, OS_CONFIG, OS_BYTE &83 and &84 (R2), OS_BYTE 0 (R2)

        .org    H'1000
        .entry  start

start:  BR      main

; ---------------------------------------------------------------------------------------
; The virtual dispatch table. Each entry is an external procedure descriptor: the module
; descriptor's address in the low word, and the routine's offset from the module's program
; base (0 here, so the offset is the routine's address) in the high word. Pandora enters the
; routine with the CPU's trap frame on the supervisor stack: 0(SP) the PC, 4(SP) the MOD, and
; 6(SP) the PSR. Everything here must stay below H'10000.

        .align  4
moddesc:
        .double 0                       ; SB
        .double 0                       ; link table
        .double 0                       ; program base
        .double 0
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

; Interrupts that Pandora passes on are not ours: return as Pandora's own table does.
h_nvi:
h_nmi:  RETT    0

h_abt:  MOVB    2, cap_trap
        BR      trap_common
h_fpu:  MOVB    3, cap_trap
        BR      trap_common
h_ill:  MOVB    4, cap_trap
        BR      trap_common
h_svc:  MOVB    5, cap_trap
        BR      trap_common
h_dvz:  MOVB    6, cap_trap
        BR      trap_common
h_flg:  MOVB    7, cap_trap
        BR      trap_common
h_bpt:  MOVB    8, cap_trap
        BR      trap_common
h_trc:  MOVB    9, cap_trap
        BR      trap_common
h_und:  MOVB    10, cap_trap

; Record the registers and the trap frame, then return to the current test's resume point.
trap_common:
        MOVD    R0, cap_r
        MOVD    R1, cap_r+4
        MOVD    R2, cap_r+8
        MOVD    R3, cap_r+12
        MOVD    R4, cap_r+16
        MOVD    R5, cap_r+20
        MOVD    R6, cap_r+24
        MOVD    R7, cap_r+28
        MOVD    0(SP), cap_tpc
        MOVD    4(SP), cap_tmod
        MOVW    6(SP), cap_psr
        MOVB    3, cap_status
        MOVD    resume_pc, 0(SP)
        RETT    0

; ---------------------------------------------------------------------------------------

main:   MOVD    R0, entry_area          ; the state Pandora entered us with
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
        .byte   OS_INLINE, m_tests_e - m_tests
m_tests: .byte  ', '
m_tests_e:
        MOVD    TEST_COUNT, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_tests2_e - m_tests2
m_tests2: .byte ' tests)', 13, 10
m_tests2_e:

        BSR     try_resume
        CMPQB   0, resumed
        BNE     m_counted
        MOVD    14, R0                  ; a fresh run: keep how we were entered
        ADDR    entry_area, R1
        ADDR    results+24, R2
        MOVSD
m_counted:
        ADDQD   1, results+16           ; runs started

        SVC                             ; what we are running on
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

        BSR     save_results            ; so that a hang in the first group can be resumed, and
                                        ; a hung test's mark is kept if another hangs
        BSR     run_tests

        MOVQD   1, results+20           ; complete
        MOVQD   -1, progress
        BSR     save_progress
        BSR     save_results
        BSR     summary

        MOVD    H'F00044, R1            ; give Pandora back its own table
        SVC
        .byte   OS_SETVDT
        SVC
        .byte   OS_EXIT

; ---------------------------------------------------------------------------------------
; begin_test: R0 = the test's record, R1 = its resume address, R2 = its number.

begin_test:
        MOVD    R0, cur_rec
        MOVD    R1, resume_pc
        MOVD    R2, progress
        ADDR    cap, R1
        MOVD    32, R3
bt_clear:
        MOVQD   0, -4(R1)[R3:D]
        ACBD    -1, R3, bt_clear
        MOVB    H'FF, cap_trap
        BSR     save_progress
        RET     0

; capture_normal: called with BSR straight after a test's code, which it must not disturb.

capture_normal:
        MOVD    R0, cap_r
        MOVD    R1, cap_r+4
        MOVD    R2, cap_r+8
        MOVD    R3, cap_r+12
        MOVD    R4, cap_r+16
        MOVD    R5, cap_r+20
        MOVD    R6, cap_r+24
        MOVD    R7, cap_r+28
        SPRW    PSR, cap_psr
        MOVB    2, cap_status
        RET     0

; end_test: R1 = the test's expectation block. Copies the capture into the record, decides
; the mark, stores and prints it.
;
; Expectation block: 0 has expectations (byte), 1 expected trap (byte, H'FF none), 2 mask of
; R0-R7 to check (byte), 4 PSR mask (word), 6 PSR value (word), 8 R0-R7.

end_test:
        MOVD    R1, R4
        MOVMD   sandbox, cap_sandbox, 4
        MOVMD   sandbox+16, cap_sandbox+16, 4
        MOVD    32, R0
        ADDR    cap, R1
        MOVD    cur_rec, R2
        MOVSD

        CMPQB   0, 0(R4)
        BNE     et_check
        MOVB    '?', R5
        CMPB    3, cap_status
        BNE     et_mark
        MOVB    't', R5
        BR      et_mark
et_check:
        CMPB    3, cap_status
        BEQ     et_trapped
        CMPB    H'FF, 1(R4)
        BNE     et_bad
        MOVQD   0, R2
et_reg: TBITB   R2, 2(R4)
        BFC     et_next
        CMPD    cap_r[R2:D], 8(R4)[R2:D]
        BNE     et_bad
et_next:
        ADDQD   1, R2
        CMPQD   7, R2
        BGE     et_reg
        MOVZWD  cap_psr, R3
        XORW    6(R4), R3
        ANDW    4(R4), R3
        CMPQW   0, R3
        BNE     et_bad
        BR      et_good
et_trapped:
        CMPB    cap_trap, 1(R4)
        BEQ     et_good
        MOVB    'T', R5
        CMPB    H'FF, 1(R4)
        BEQ     et_mark
et_bad: MOVB    'x', R5
        BR      et_mark
et_good:
        MOVB    '.', R5
et_mark:
        MOVD    cur_rec, R2
        MOVB    R5, 2(R2)
        MOVZBD  R5, R1
        SVC
        .byte   OS_WRCH
        RET     0

; ---------------------------------------------------------------------------------------
; Files. OS_FILE: R1 action, R2 name, R3 name length, R4 load, R5 exec, R6 start, R7 end.

save_results:
        MOVQD   0, R1
        ADDR    rname, R2
        MOVQD   7, R3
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

file_error:                             ; report the BBC's error and carry on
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

; try_resume: if {{RESULTS}} holds an unfinished run of this suite, load it, and mark the test
; named in {{RUN}} as hung if it has no result.

try_resume:
        MOVQB   0, resumed
        MOVQD   5, R1                   ; read {{RESULTS}}' catalogue entry
        ADDR    rname, R2
        MOVQD   7, R3
        SVC
        .byte   OS_FILE
        BFS     tr_out
        CMPQD   1, R1
        BNE     tr_out                  ; no such file: a fresh run
        CMPD    results_end - results, R6
        BNE     tr_foreign
        MOVD    -1, R1                  ; load it over our buffer
        ADDR    rname, R2
        MOVQD   7, R3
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
        MOVQD   5, R1                   ; which test was running when it stopped?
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
        CMPD    TEST_COUNT, R0
        BLS     tr_out                  ; -1 (finished) or out of range
        MOVD    R0, R1
        ASHD    7, R1
        ADDR    results+256, R2
        ADDD    R1, R2
        CMPQB   0, 0(R2)
        BNE     tr_out                  ; it has a result after all
        MOVB    4, 0(R2)
        MOVB    'H', 2(R2)
        SVC
        .byte   OS_INLINE, m_hung_e - m_hung
m_hung: .byte   'Test '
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
m_for:  .byte   '{{RESULTS}} on this disc is not from this build of the probe.', 13, 10
        .byte   'Rename or delete it (and {{RUN}}), then run again.', 13, 10
m_for_e:
        MOVD    H'F00044, R1
        SVC
        .byte   OS_SETVDT
        SVC
        .byte   OS_EXIT

; summary: count the marks in every record.

summary:
        MOVQD   0, R4                   ; '.'
        MOVQD   0, R5                   ; 'x'
        MOVQD   0, R6                   ; 'T'
        MOVQD   0, R7                   ; '?', 't', 'H' and anything else
        ADDR    results+258, R0
        MOVD    TEST_COUNT, R3
        CMPQD   0, R3
        BEQ     su_print
su_loop:
        MOVB    0(R0), R1
        CMPB    '.', R1
        BNE     su_x
        ADDQD   1, R4
        BR      su_next
su_x:   CMPB    'x', R1
        BNE     su_t
        ADDQD   1, R5
        BR      su_next
su_t:   CMPB    'T', R1
        BNE     su_o
        ADDQD   1, R6
        BR      su_next
su_o:   ADDQD   1, R7
su_next:
        ADDD    128, R0
        ACBD    -1, R3, su_loop
su_print:
        SVC
        .byte   OS_INLINE, m_s1_e - m_s1
m_s1:   .byte   13, 10, 13, 10, 'Finished: '
m_s1_e:
        MOVD    R4, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_s2_e - m_s2
m_s2:   .byte   ' as expected (.), '
m_s2_e:
        MOVD    R5, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_s3_e - m_s3
m_s3:   .byte   ' different (x), '
m_s3_e:
        MOVD    R6, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_s4_e - m_s4
m_s4:   .byte   ' unexpected traps (T),', 13, 10
m_s4_e:
        MOVD    R7, R2
        BSR     print_dec
        SVC
        .byte   OS_INLINE, m_s5_e - m_s5
m_s5:   .byte   ' observations (? t H). Results are in the file {{RESULTS}}.', 13, 10
m_s5_e:
        RET     0

; ---------------------------------------------------------------------------------------
; Printing. print_hex: R2 as 8 hex digits. print_dec: R2 as an unsigned decimal number.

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
pname:  .byte   '{{RUN}}'                ; at most 7 characters, for DFS
pname_e:

        .align  8
fconst: .long   1.0, 2.0, 3.0, 4.0      ; F0/F1, F2/F3, F4/F5, F6/F7 before an FPU test

        .align  4
resume_pc:      .double 0
cur_rec:        .double 0
saved_sp:       .double 0
progress:       .double 0
resumed:        .byte   0
        .align  4
entry_area:     .blkb   56
errbuf:         .blkb   84

; The capture area has the same layout as a record.
        .align  4
cap:            .blkb   128
cap_status:     .equ    cap
cap_trap:       .equ    cap+1
cap_tpc:        .equ    cap+4
cap_tmod:       .equ    cap+8
cap_r:          .equ    cap+12
cap_psr:        .equ    cap+44
cap_fsr:        .equ    cap+48
cap_f:          .equ    cap+52
cap_sandbox:    .equ    cap+84

; Tests may read and write these 32 bytes; they are reset before each test and recorded after.
        .align  4
sandbox:        .blkb   32
