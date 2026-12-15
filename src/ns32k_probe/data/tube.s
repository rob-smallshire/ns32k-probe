; tube.s: the 32016's half of PROBE5, which measures the Tube. The BBC's half is
; tubehost.6502; its opening comment describes how the two talk.
;
; The generator adds ROW_COUNT, SUITE_HASH, rows, host_code, host_code_end, suite_title,
; suite_title_end, results and results_end. Layouts shared with ns32k_probe/probe5/:
;
;   row (16 bytes)                           record (32 bytes)
;     0  kind: tubehost.6502's tests,          0  status: 0 not run, 2 done, 4 hung, 5 skipped
;        H'20 a system call, H'FF heading      1  mark printed on screen
;     1  reg    2  wait    3  pages            2  bytes received wrongly, all repetitions (word)
;     4  reps (at most 6)  5  aux              4  kind 8: where Pandora's transfer pointer
;     6  kernel: index into kernels               ended, less where it began, last repetition
;     7  direction: 1 if the 32016 receives    8  time of each repetition in us (6 doubles);
;     8  count, or heading's text                 -1 if the BBC's timer ran out. System calls:
;    12  heading's length                         centiseconds
;
;   header (256 bytes): 'PRB5', version and record size (words), ROW_COUNT, SUITE_HASH, runs,
;   complete, row reached, OS_CONFIG, OS_VERSION, BBC's OS type (doubles)
;
; A row with 5 repetitions is one pace of a sweep, which goes from slow to fast. After 8 paces in a row
; with errors, the rest are skipped: the BBC is outrunning the 32016.
;
; Results are saved at each heading, with the row reached. If that row's group never finishes,
; the next run marks the rest of the group as hung and goes on to the next.

S1:     .equ    -16                     ; the Tube's registers: absolute addresses
D1:     .equ    -14
S2:     .equ    -12
D2:     .equ    -10
S3:     .equ    -8
D3:     .equ    -6
HOST:   .equ    H'FFFF2000              ; where the BBC's half goes
USERV:  .equ    H'FFFF0200

        .org    H'1000
        .entry  start

start:  SVC
        .byte   OS_SVR
        BICPSRW H'200                   ; use the interrupt stack for everything. If the BBC
                                        ; outruns Pandora's NMI handlers they nest, up to 256
                                        ; deep, and would grow down into a stack below it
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

        MOVQD   0, R0                   ; the pattern, as the BBC's: n * 167 + 13
        MOVD    13, R1
fill:   MOVB    R1, pattern[R0:B]
        ADDD    167, R1
        ADDQD   1, R0
        CMPD    1024, R0
        BNE     fill

        BSR     load_host
        CMPQD   0, R0
        BNE     load_failed
        BSR     run_rows
        MOVQD   1, results+20
        BSR     save_results
        BSR     unhook
        SVC
        .byte   OS_INLINE, m_done_e - m_done
m_done: .byte   13, 10, 13, 10, 'Finished. The results are in the file RESULT5.', 13, 10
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

; ---------------------------------------------------------------------------------------
; load_host: write the BBC's half into the BBC, check it, and hook USERV. R0 = bytes wrong.

load_host:
        SVC
        .byte   OS_INLINE, m_ld_e - m_ld
m_ld:   .byte   'Loading the BBC', 39, 's half', 13, 10
m_ld_e:
        MOVD    USERV, R4               ; the BBC's USERV, for calls that are not ours
        BSR     peek
        MOVB    R0, host_code
        ADDQD   1, R4
        BSR     peek
        MOVB    R0, host_code+1
        ADDR    pattern, host_code+2
        ADDR    target, host_code+6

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
        MOVD    H'0A, R0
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
        ADDR    rows[R6:B], R6          ; R6: the row
        ASHD    5, R7
        ADDR    results+256[R7:B], R7   ; R7: its record
        CMPB    H'FF, 0(R6)
        BEQ     rr_heading
        CMPQB   0, 0(R7)
        BNE     rr_mark                 ; done in an earlier run
        CMPB    H'20, 0(R6)
        BEQ     rr_call
        CMPB    5, 4(R6)                ; only a pace of a sweep has 5 repetitions
        BNE     rr_run
        CMPB    8, failures
        BHI     rr_run
        MOVB    5, 0(R7)
        MOVB    '-', 1(R7)
        BR      rr_mark
rr_run:
        BSR     session
        BR      rr_judge
rr_call:
        BSR     time_calls
rr_judge:
        MOVQB   2, 0(R7)
        MOVB    '.', 1(R7)
        CMPQW   0, 2(R7)
        BEQ     rr_clean
        MOVB    'x', 1(R7)
        ADDQD   1, failures
        BR      rr_mark
rr_clean:
        MOVQD   0, failures
rr_mark:
        MOVZBD  1(R7), R1
        SVC
        .byte   OS_WRCH
rr_next:
        ADDQD   1, row_index
        BR      rr_loop

rr_heading:
        MOVQD   0, failures
        MOVD    row_index, results+24
        MOVQB   2, 0(R7)
        BSR     save_results
        SVC
        .byte   OS_NEWL
        MOVD    8(R6), R1
        MOVD    12(R6), R2
        SVC
        .byte   OS_STRING
        MOVD    ' ', R1
        SVC
        .byte   OS_WRCH
        BR      rr_next
rr_end: RET     0

; ---------------------------------------------------------------------------------------
; session: run the row at R6 and fill in the record at R7.

session:
        MOVQD   0, R1                   ; a call with an answer, so that the BBC has finished
        MOVQD   1, R2                   ; with every character sent before it
        SVC
        .byte   OS_BYTE
        MOVD    @H'38, old_nmi
        ADDR    cli_test, R1
        MOVD    cli_test_e - cli_test, R2
        SVC
        .byte   OS_CLI
        ; The BBC is now in our code, with its interrupts off.
        MOVQD   6, R4
        ADDR    0(R6), R5
se_p:   MOVB    0(R5), R0               ; kind, reg, wait, pages, reps, aux
        BSR     send
        ADDQD   1, R5
        ACBD    -1, R4, se_p
        BSR     receive                 ; ACK

        MOVZBD  4(R6), reps_left
        ADDR    8(R7), next_time
se_rep: BSR     prepare
        MOVB    'R', R0
        BSR     send
        BSR     receive                 ; GO
        ; The kernel: R1 data, R2 and R4 registers' status addresses, R3 count.
        MOVZBD  1(R6), R2
        ANDD    7, R2                   ; &E0, &E2... is status register -16, -12...
        ADDD    R2, R2
        ADDR    @S1, R0
        ADDD    R0, R2
        MOVZBD  5(R6), R4
        ANDD    7, R4
        ADDD    R4, R4
        ADDD    R0, R4
        MOVD    8(R6), R3
        ADDR    pattern, R1
        CMPQB   0, 7(R6)
        BEQ     se_go
        ADDR    target, R1
se_go:  MOVZBD  6(R6), R5
        MOVD    kernels[R5:D], R5
        JUMP    0(R5)
kernel_done:
        BSR     receive                 ; the time
        MOVB    R0, R5
        BSR     receive
        MOVZBD  R5, R5
        MOVZBD  R0, R0
        ASHD    8, R0
        ORD     R0, R5
        BSR     receive                 ; the timer ran out?
        CMPQB   0, R0
        BEQ     se_time
        MOVQD   -1, R5
se_time:
        MOVD    next_time, R1
        MOVD    R5, 0(R1)
        ADDQD   4, next_time
        BSR     receive                 ; the BBC's count of wrong bytes
        MOVZBD  R0, R5
        BSR     receive
        MOVZBD  R0, R0
        ASHD    8, R0
        ORD     R0, R5
        ADDW    R5, 2(R7)
        CMPQB   0, 7(R6)
        BEQ     se_next
        BSR     compare
se_next:
        ACBD    -1, reps_left, se_rep

        BSR     receive                 ; ACK: register 3 towards the BBC is empty
        MOVB    0, @D3                  ; leave a byte there, as a reset does
        MOVB    @D3, R0                 ; and nothing the other way
        MOVB    @D3, R0
        MOVD    old_nmi, @H'38
        BISPSRW H'800
        MOVB    'R', R0
        BSR     send
        BR      receive                 ; the MOS's own answer to *LINE

; prepare: before each repetition. Spoil what will be received, and put register 3 and the
; interrupts as the kind needs them.

prepare:
        CMPQB   0, 7(R6)
        BEQ     pr_r3
        ADDR    target, R1
        MOVQD   0, R0
pr_sp:  COMB    pattern[R0:B], R2
        MOVB    R2, 0(R1)
        ADDQD   1, R1
        ADDQD   1, R0
        CMPD    1024, R0
        BNE     pr_sp
pr_r3:  MOVB    @D3, R0                 ; empty register 3 from the BBC
        MOVB    @D3, R0
        CMPB    8, 0(R6)
        BEQ     pr_on
        CMPB    10, 0(R6)
        BEQ     pr_on
        BICPSRW H'800
        CMPQB   6, 0(R6)
        BNE     pr_recv
        ADDR    nmi_echo, @H'38
        BR      pr_full
pr_recv:
        CMPQB   0, 7(R6)
        BEQ     pr_out
pr_full: MOVB   0, @D3                  ; receiving: while register 3 to the BBC is empty, its
pr_out: RET     0                       ; status reads as if there were a byte to take
pr_on:  BISPSRW H'800
        RET     0

; compare: count the bytes received wrongly: 8(R6) of them were expected.

compare:
        MOVD    8(R6), R3
        MOVQD   0, R0
cm_l:   CMPB    target[R0:B], pattern[R0:B]
        BEQ     cm_ok
        ADDQW   1, 2(R7)
cm_ok:  ADDQD   1, R0
        ACBD    -1, R3, cm_l
        RET     0

send:   TBITB   6, @S2
        BFC     send
        MOVB    R0, @D2
        RET     0
receive:
        CMPQB   0, @S2
        BLE     receive
        MOVB    @D2, R0
        RET     0

; ---------------------------------------------------------------------------------------
; The kernels. A status register is at 0(R2), its data register at 2(R2). Those that receive
; are aligned, because their speed depends on it.

        .align  4
k_out:  TBITB   6, 0(R2)                ; send R3 bytes from R1: bit 6, room
        BFC     k_out
        MOVB    0(R1), 2(R2)
        ADDQD   1, R1
        ACBD    -1, R3, k_out
        BR      kernel_done

        .align  4
k_in:   CMPQB   0, 0(R2)                ; receive R3 bytes at R1: bit 7, a byte
        BLE     k_in
        MOVB    2(R2), 0(R1)
        ADDQD   1, R1
        ACBD    -1, R3, k_in
        BR      kernel_done

        .align  4
k_out3: CMPQB   0, 0(R2)                ; send through register 3: bit 7, empty
        BLE     k_out3
        MOVB    0(R1), 2(R2)
        ADDQD   1, R1
        ACBD    -1, R3, k_out3
        BR      kernel_done

        .align  4
k_out3p: CMPQB  0, 0(R2)                ; the same, in pairs
        BLE     k_out3p
        MOVB    0(R1), 2(R2)
        MOVB    1(R1), 2(R2)
        ADDQD   2, R1
        ACBD    -2, R3, k_out3p
        BR      k_finished

        .align  4
k_in3p: CMPQB   0, 0(R2)                ; receive in pairs
        BLE     k_in3p
        MOVB    2(R2), 0(R1)
        MOVB    2(R2), 1(R1)
        ADDQD   2, R1
        ACBD    -2, R3, k_in3p
        BR      kernel_done

        .align  4
k_echo: CMPQB   0, 0(R2)                ; return each byte on the register at R4
        BLE     k_echo
        MOVB    2(R2), 2(R4)
        ACBD    -1, R3, k_echo
        BR      kernel_done

k_wait: BSR     receive                 ; interrupts do the work: wait for 'S'
        BR      kernel_done

k_official:
        BSR     receive
        MOVD    @H'30, R0               ; Pandora's transfer pointer
        ADDR    pattern, R1
        CMPQB   0, 7(R6)
        BEQ     ko_p
        ADDR    target, R1
ko_p:   SUBD    R1, R0
        MOVD    R0, 4(R7)
k_finished:
        MOVB    0, @D1                  ; finished
k_null: BR      kernel_done

; As k_out3 to k_in3p, for a BBC that does not poll: say when finished. R3's register is fixed.
; R2 is set here because reg is a transfer type.

k_paced:
        ADDR    @S3, R2
        MOVZBD  1(R6), R5
        MOVD    paced[R5:D], R5
        JUMP    0(R5)
        .align  4
p_out:  CMPQB   0, 0(R2)
        BLE     p_out
        MOVB    0(R1), 2(R2)
        ADDQD   1, R1
        ACBD    -1, R3, p_out
        BR      k_finished
        .align  4
p_in:   CMPQB   0, 0(R2)
        BLE     p_in
        MOVB    2(R2), 0(R1)
        ADDQD   1, R1
        ACBD    -1, R3, p_in
        BR      k_finished
        .align  4
p_out2: CMPQB   0, 0(R2)
        BLE     p_out2
        MOVB    0(R1), 2(R2)
        MOVB    1(R1), 2(R2)
        ADDQD   2, R1
        ACBD    -2, R3, p_out2
        BR      k_finished
        .align  4
p_in2:  CMPQB   0, 0(R2)
        BLE     p_in2
        MOVB    2(R2), 0(R1)
        MOVB    2(R2), 1(R1)
        ADDQD   2, R1
        ACBD    -2, R3, p_in2
        BR      k_finished

        .align  4
k_alu:  ADDQD   1, R0                   ; for contention: no data from memory
        ACBD    -1, R3, k_alu
        BR      k_finished
        .align  4
k_ram:  MOVB    @H'40, R0               ; a byte from RAM
        ACBD    -1, R3, k_ram
        BR      k_finished
        .align  4
k_tube: MOVB    @S3, R0                 ; a byte from the Tube, with an address as long
        ACBD    -1, R3, k_tube
        BR      k_finished

; The NMI handler for kind 6. Pandora's vector enters at the address in H'38, as module H'30.

nmi_echo:
        MOVB    @D3, @D1
        RETT    0

        .align  4
kernels:
        .double k_null, k_out, k_in, k_out3, k_out3p, k_in3p, k_echo, k_wait
        .double k_official, k_paced, k_alu, k_ram, k_tube
paced:  .double p_out, p_in, p_out2, p_in2

; ---------------------------------------------------------------------------------------
; time_calls: 8(R6) system calls, by the BBC's clock. reg chooses the call.

time_calls:
        BSR     read_clock
        MOVD    R0, R4
tc_s:   BSR     read_clock              ; start on a tick
        CMPD    R0, R4
        BEQ     tc_s
        MOVD    R0, t0
        MOVD    8(R6), R5
        MOVZBD  1(R6), R4
        MOVD    calls[R4:D], R4
tc_l:   JSR     0(R4)
        ACBD    -1, R5, tc_l
        BSR     read_clock
        SUBD    t0, R0
        MOVD    R0, 8(R7)
        RET     0

        .align  4
calls:  .double c_version, c_byte, c_bytel, c_clock, c_word, c_wordo, c_wordi, c_wrch
        .double c_string, c_line
c_version:
        SVC
        .byte   OS_VERSION
        RET     0
c_byte: MOVQD   0, R1
        MOVQD   1, R2
        SVC
        .byte   OS_BYTE
        RET     0
c_bytel:
        MOVD    H'DA, R1                ; read the VDU queue's length: harmless
        MOVQD   0, R2
        MOVD    H'FF, R3
        SVC
        .byte   OS_BYTE
        RET     0
c_clock:
        MOVQD   1, R1
        ADDR    wblock, R2
        SVC
        .byte   OS_WORD
        RET     0
c_word: ADDR    block22, R2
        BR      c_w
c_wordo: ADDR   blockout, R2
        BR      c_w
c_wordi: ADDR   blockin, R2
c_w:    MOVD    H'E0, R1                ; unknown to the MOS, so passed to our USERV
        SVC
        .byte   OS_WORD
        RET     0
c_wrch: MOVQD   0, R1
        SVC
        .byte   OS_WRCH
        RET     0
c_string:
        ADDR    nulls, R1
        MOVD    64, R2
        SVC
        .byte   OS_STRING
        RET     0
c_line: ADDR    cli_null, R1
        MOVD    cli_null_e - cli_null, R2
        SVC
        .byte   OS_CLI
        RET     0

read_clock:
        MOVQD   1, R1
        ADDR    wblock, R2
        SVC
        .byte   OS_WORD
        MOVD    wblock, R0
        RET     0

; ---------------------------------------------------------------------------------------

save_results:
        MOVQD   0, R1
        ADDR    rname, R2
        MOVD    rname_e - rname, R3
        ADDR    results, R4
        MOVD    R4, R5
        MOVD    R6, TOS
        MOVD    R7, TOS
        MOVD    R4, R6
        ADDR    results_end, R7
        SVC
        .byte   OS_FILE
        MOVD    TOS, R7
        MOVD    TOS, R6
        BFC     sr_out
        SVC
        .byte   OS_INLINE, m_ferr_e - m_ferr
m_ferr: .byte   13, 10, 'Could not save RESULT5', 13, 10
m_ferr_e:
sr_out: RET     0

; try_resume: carry on from RESULT5, if this build made it and did not finish.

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
        ADDR    target, R4              ; the size of results is free there
        MOVQD   0, R5
        SVC
        .byte   OS_FILE
        BFS     tr_foreign
        CMPD    'PRB5', target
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
m_res:  .byte   'Continuing the run saved in RESULT5: H marks tests that did not finish.', 13, 10
m_res_e:
        MOVD    results+24, R0          ; the rest of the group it was in
tr_h:   ADDQD   1, R0
        CMPD    ROW_COUNT, R0
        BEQ     tr_out
        MOVD    R0, R1
        ASHD    4, R1
        CMPB    H'FF, rows[R1:B]
        BEQ     tr_out
        ASHD    1, R1
        ADDR    results+256[R1:B], R1
        MOVQB   4, 0(R1)
        MOVB    'H', 1(R1)
        BR      tr_h
tr_out: RET     0

tr_foreign:
        SVC
        .byte   OS_INLINE, m_for_e - m_for
m_for:  .byte   'There is already a RESULT5, finished or from another build.', 13, 10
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
rname:  .byte   'RESULT5'
rname_e:
cli_test: .byte 'LINE T', 13
cli_test_e:
cli_null: .byte 'LINE N', 13
cli_null_e:
        .align  4
block22:  .byte 2, 2, 0, 0
blockout: .byte 128, 2
        .blkb   126
blockin:  .byte 2, 128
        .blkb   126
nulls:  .blkb   64
        .align  4
wblock: .blkb   8
row_index: .double 0
failures: .double 0                     ; rows with errors, one after another
reps_left: .double 0
next_time: .double 0
old_nmi: .double 0
t0:     .double 0
        .align  4
pattern: .blkb  1028
