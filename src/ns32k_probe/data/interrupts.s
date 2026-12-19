; interrupts.s: the 32016's half of PROBEA, which times interrupts. The BBC's half is interrupthost.6502.
;
; The BBC interrupts at fixed times, between a first interrupt and a last. Meanwhile the 32016 counts
; passes of a short loop, so the passes that an interrupt costs give its time. Nothing here depends on either
; computer's clock being read.
;
; The generator adds ROW_COUNT, SUITE_HASH, rows, host_code, host_code_end, suite_title, suite_title_end,
; results and results_end. Layouts shared with ns32k_probe/probea/:
;
;   row (16 bytes)                           record (32 bytes)
;     0-3  flag, data, every, blocks:          0  status: 0 not run, 2 done, 4 hung
;          interrupthost.6502's parameters     1  mark printed on screen
;     4  the loop: index into kernels          4  passes of the loop between the first interrupt and
;     5  the handler: index into handlers         the last, for each of 3 repetitions (doubles)
;     6  1 for an NMI, 0 for an INT           16  interrupts taken, for each repetition (words)
;                                             22  deepest nesting (word)
;                                             24  repetitions whose last interrupt never came (word)
;
;   header (256 bytes): 'PRBA', version and record size (words), ROW_COUNT, SUITE_HASH, runs, complete,
;   row reached, OS_CONFIG, OS_VERSION, the BBC's OS type (doubles)
;
; Results are saved before each row. If a row never finishes, the next run marks it as hung, and goes on.

D1:     .equ    -14                     ; the Tube's registers: absolute addresses
S2:     .equ    -12
D2:     .equ    -10
D3:     .equ    -6
HOST:   .equ    H'FFFF2000              ; where the BBC's half goes
USERV:  .equ    H'FFFF0200
LIMIT:  .equ    H'200000                ; passes before a loop gives up: about 7 seconds

        .org    H'1000
        .entry  start

start:  BR      main

; The interrupt dispatch table's entries hold 16-bit addresses, so these come first.

        .align  4
module: .double 0, 0, 0, 0
table:  .blkb   64

; The handlers. Each takes the byte, which ends the request, and looks at what it says. R5 is theirs;
; R7 counts the loop's passes down. The n_ handlers read register 3, and the i_ ones register 1.

n_rett: ADDQW   1, taken
        MOVB    @D3, R5
        CMPQB   0, R5
        BNE     ends
        RETT    0
i_rett: ADDQW   1, taken
        MOVB    @D1, R5
        CMPQB   0, R5
        BNE     ends
        RETT    0
i_reti: ADDQW   1, taken
        MOVB    @D1, R5
        CMPQB   0, R5
        BNE     ends
        RETI
n_long: ADDQW   1, taken                ; as n_rett, with a multiplication: to check the method
        MOVB    @D3, R5
        MULD    R5, R6
        CMPQB   0, R5
        BNE     ends
        RETT    0
ends:   CMPQB   1, R5
        BNE     ends_last
        MOVD    R7, first
        RETT    0
ends_last:
        MOVD    R7, last
        MOVQD   1, R7                   ; the loop ends after this pass
        MOVQB   1, ended
        RETT    0

n_nest: ADDQW   1, taken                ; stays for about 150 us, and notes how deep it is
        ADDQW   1, depth
        CMPW    depth, deepest
        BLE     nn_in
        MOVW    depth, deepest
nn_in:  MOVB    @D3, R5
        SAVE    [R0]
        MOVD    45, R0
nn_l:   ACBD    -1, R0, nn_l
        RESTORE [R0]
        ADDQW   -1, depth
        RETT    0

; ---------------------------------------------------------------------------------------

main:   SVC
        .byte   OS_SVR
        BICPSRW H'200                   ; the interrupt stack for everything
        SVC
        .byte   OS_NEWL
        ADDR    suite_title, R1
        MOVD    suite_title_end - suite_title, R2
        SVC
        .byte   OS_STRING
        MOVD    SUITE_HASH, R2
        BSR     print_hex
        SVC
        .byte   OS_NEWL

        BSR     try_resume
        ADDQD   1, results+16
        SVC
        .byte   OS_CONFIG
        MOVD    R1, results+28
        SVC
        .byte   OS_VERSION
        MOVD    R1, results+32
        MOVQD   0, R1
        MOVQD   1, R2
        SVC
        .byte   OS_BYTE
        MOVD    R2, results+36

        BSR     load_host
        CMPQD   0, R0
        BNE     load_failed
        BSR     run_rows
        MOVQD   1, results+20
        BSR     save_results
        BSR     unhook
        SVC
        .byte   OS_INLINE, m_done_e - m_done
m_done: .byte   13, 10, 'Finished. The results are in the file RESULTA.', 13, 10
m_done_e:
        SVC
        .byte   OS_EXIT

load_failed:
        SVC
        .byte   OS_INLINE, m_load_e - m_load
m_load: .byte   'The BBC', 39, 's half did not load correctly at &2000.', 13, 10
m_load_e:
        SVC
        .byte   OS_EXIT

; load_host: write the BBC's half into the BBC, check it, and hook USERV. R0 = bytes wrong.

load_host:
        MOVD    USERV, R4               ; the BBC's USERV, for calls that are not ours
        BSR     peek
        MOVB    R0, host_code
        ADDQD   1, R4
        BSR     peek
        MOVB    R0, host_code+1
        ADDR    host_code, R5
        MOVD    HOST, R4
        MOVD    host_code_end - host_code, R6
lh_w:   MOVZBD  0(R5), R0
        BSR     poke
        ADDQD   1, R4
        ADDQD   1, R5
        ACBD    -1, R6, lh_w
        ADDR    host_code, R5
        MOVD    HOST, R4
        MOVD    host_code_end - host_code, R6
        MOVQD   0, R7
lh_r:   BSR     peek
        CMPB    R0, 0(R5)
        BEQ     lh_ok
        ADDQD   1, R7
lh_ok:  ADDQD   1, R4
        ADDQD   1, R5
        ACBD    -1, R6, lh_r
        MOVD    R7, R0
        CMPQD   0, R0
        BNE     lh_out
        MOVD    USERV+1, R4             ; high byte first: nothing calls USERV meanwhile
        MOVD    H'20, R0
        BSR     poke
        MOVD    USERV, R4
        MOVQD   2, R0
        BSR     poke
        MOVQD   0, R0
lh_out: RET     0

unhook: MOVD    USERV, R4
        MOVZBD  host_code, R0
        BSR     poke
        ADDQD   1, R4
        MOVZBD  host_code+1, R0
        BR      poke

; poke: the byte R0 to the BBC's address R4. peek: the reverse. Both keep R4 to R7.

poke:   MOVD    R4, wblock
        MOVB    R0, wblock+4
        MOVQD   6, R1
        ADDR    wblock, R2
        SVC
        .byte   OS_WORD
        RET     0
peek:   MOVD    R4, wblock
        MOVQD   5, R1
        ADDR    wblock, R2
        SVC
        .byte   OS_WORD
        MOVZBD  wblock+4, R0
        RET     0

; ---------------------------------------------------------------------------------------

run_rows:
        MOVQD   0, row_index
rr_loop:
        MOVD    row_index, R7
        CMPD    ROW_COUNT, R7
        BEQ     rr_end
        MOVD    R7, R6
        ASHD    4, R6
        ADDR    rows[R6:B], R6
        MOVD    R6, cur_row
        ASHD    5, R7
        ADDR    results+256[R7:B], R7
        MOVD    R7, cur_rec
        CMPQB   0, 0(R7)
        BNE     rr_mark                 ; done in an earlier run
        MOVD    row_index, results+24
        BSR     save_results
        MOVQD   0, repetition
rr_rep: BSR     session
        ADDQD   1, repetition
        CMPQD   3, repetition
        BNE     rr_rep
        MOVD    cur_rec, R7
        MOVQB   2, 0(R7)
        MOVB    '.', 1(R7)
        CMPQW   0, 24(R7)
        BEQ     rr_mark
        MOVB    'x', 1(R7)
rr_mark:
        MOVD    cur_rec, R7
        MOVZBD  1(R7), R1
        SVC
        .byte   OS_WRCH
        ADDQD   1, row_index
        BR      rr_loop
rr_end: RET     0

; session: one repetition of cur_row.

session:
        MOVQD   0, R1                   ; a call with an answer, so that the BBC has finished with
        MOVQD   1, R2                   ; every character sent before it
        SVC
        .byte   OS_BYTE
        MOVQW   0, taken
        MOVQW   0, depth
        MOVQW   0, deepest
        MOVQB   0, ended
        MOVQD   0, first
        MOVQD   0, last

        ADDR    cli_test, R1
        MOVD    cli_test_e - cli_test, R2
        SVC
        .byte   OS_CLI
        ; The BBC is now in our code, with its interrupts off.
        BICPSRW H'800
        MOVD    cur_row, R6
        MOVQD   4, R4
        ADDR    0(R6), R5
se_p:   MOVB    0(R5), R0
        BSR     send
        ADDQD   1, R5
        ACBD    -1, R4, se_p
        BSR     receive                 ; ACK

        SPRD    INTBASE, old_base       ; our own copy of Pandora's table, with our handler
        MOVD    16, R0
        MOVD    old_base, R1
        ADDR    table, R2
        MOVSD
        MOVZBD  5(R6), R0
        MOVD    handlers[R0:D], module+8
        MOVZBD  6(R6), R0               ; entry 0 is INT's, and 1 NMI's
        ADDR    module, table[R0:D]
        ADDR    table, R0
        LPRD    INTBASE, R0

        MOVB    @D3, R0                 ; nothing in register 3 from the BBC, nor in register 1
        MOVB    @D3, R0
        MOVB    @D1, R0
        MOVB    0, @D3                  ; and a byte towards it, or M alone causes an NMI
        MOVB    'R', R0
        BSR     send
        BSR     receive                 ; GO
        MOVD    LIMIT, R7
        MOVQD   3, R6
        MOVD    cur_row, R0
        MOVZBD  4(R0), R0
        MOVD    kernels[R0:D], R0
        BISPSRW H'800
        JUMP    0(R0)
kernel_done:
        BICPSRW H'800
        BSR     receive                 ; 'S': the BBC has sent its last interrupt
        MOVB    @D1, R0
        MOVB    @D3, R0
        MOVB    0, @D3
        LPRD    INTBASE, old_base
        MOVB    'R', R0
        BSR     send
        BSR     receive                 ; the MOS's own answer to *LINE
        BISPSRW H'800

        MOVD    cur_rec, R1
        MOVD    repetition, R2
        MOVD    first, R0
        SUBD    last, R0
        MOVD    R0, 4(R1)[R2:D]
        MOVW    taken, 16(R1)[R2:W]
        CMPW    deepest, 22(R1)
        BLE     se_end
        MOVW    deepest, 22(R1)
se_end: MOVD    cur_row, R0
        CMPQB   0, 3(R0)                ; the nesting rows have no last interrupt
        BEQ     se_out
        CMPQB   0, ended
        BNE     se_out
        ADDQW   1, 24(R1)
se_out: RET     0

send:   TBITB   6, @S2
        BFC     send
        MOVB    R0, @D2
        RET     0
receive:
        CMPQB   0, @S2
        BLE     receive
        MOVB    @D2, R0
        RET     0

; The loops, which count R7 down.

        .align  4
k_acb:  ACBD    -1, R7, k_acb
        BR      kernel_done
        .align  4
k_mul:  MULD    R6, R4                  ; long instructions: an interrupt waits for one to finish
        ACBD    -1, R7, k_mul
        BR      kernel_done
        .align  4
k_ram:  MOVD    wblock, R4              ; the bus kept busy
        ACBD    -1, R7, k_ram
        BR      kernel_done
        .align  4
k_wait: WAIT                            ; a pass for each interrupt
        ACBD    -1, R7, k_wait
        BR      kernel_done

        .align  4
kernels:  .double k_acb, k_mul, k_ram, k_wait
handlers: .double n_rett, n_long, n_nest, i_rett, i_reti

; ---------------------------------------------------------------------------------------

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
        BFC     sr_out
        SVC
        .byte   OS_INLINE, m_ferr_e - m_ferr
m_ferr: .byte   13, 10, 'Could not save RESULTA', 13, 10
m_ferr_e:
sr_out: RET     0

; try_resume: carry on from RESULTA, if this build made it and did not finish.

try_resume:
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
        ADDR    target, R4
        MOVQD   0, R5
        SVC
        .byte   OS_FILE
        BFS     tr_foreign
        CMPD    'PRBA', target
        BNE     tr_foreign
        CMPD    SUITE_HASH, target+12
        BNE     tr_foreign
        CMPQD   0, target+20
        BNE     tr_foreign              ; finished
        ADDR    target, R1
        ADDR    results, R2
        MOVD    (results_end - results) / 4, R0
        MOVSD
        SVC
        .byte   OS_INLINE, m_res_e - m_res
m_res:  .byte   'Continuing the run saved in RESULTA: H marks a test that did not finish.', 13, 10
m_res_e:
        MOVD    results+24, R1
        ASHD    5, R1
        ADDR    results+256[R1:B], R1
        CMPQB   0, 0(R1)
        BNE     tr_out
        MOVQB   4, 0(R1)
        MOVB    'H', 1(R1)
tr_out: RET     0

tr_foreign:
        SVC
        .byte   OS_INLINE, m_for_e - m_for
m_for:  .byte   'There is already a RESULTA, finished or from another build.', 13, 10
        .byte   'Rename or delete it, then run again.', 13, 10
m_for_e:
        SVC
        .byte   OS_EXIT

print_hex:
        MOVD    8, R3
ph_loop:
        ROTD    4, R2
        MOVD    R2, R1
        ANDD    15, R1
        MOVZBD  hexdigits[R1:B], R1
        SVC
        .byte   OS_WRCH
        ACBD    -1, R3, ph_loop
        RET     0

hexdigits: .byte '0123456789ABCDEF'
rname:  .byte   'RESULTA'
rname_e:
cli_test: .byte 'LINE T', 13
cli_test_e:
ended:  .byte   0
        .align  4
wblock: .blkb   8
cur_row: .double 0
cur_rec: .double 0
row_index: .double 0
repetition: .double 0
old_base: .double 0
first:  .double 0
last:   .double 0
taken:  .word   0
depth:  .word   0
deepest: .word  0
        .align  4
