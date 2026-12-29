@ Charmera Firmware Studio — Position-Independent SD Payload Loader (ARMv4 / ARM7TDMI)
@
@ Replaces the body of the stock SD update check (FW_LOADER), called once the card mounts.
@ On first call per power cycle, reads C:\HACK.BIN (up to 64 KiB) into heap RAM and calls
@ offset 0 with r0 = load address. Always returns 0 so the stock SD updater stays disabled
@ unless the payload's restore hook patches FW_LOADER_RESULT to return 1.

        .arm
        .section .text
        .global loader
loader:
        push    {r4, r5, r6, lr}
        adr     r0, ran_once
        ldr     r1, [r0]
        cmp     r1, #0
        bne     out
        mov     r1, #1
        str     r1, [r0]

        adr     r0, path
        mov     r1, #0                  @ O_RDONLY
        bl      fw_open
        movs    r4, r0                  @ r4 = fd
        bmi     out

        mov     r0, #0x10000
        bl      fw_malloc
        movs    r5, r0                  @ r5 = buffer
        beq     close

        mov     r0, r4
        mov     r1, r5
        mov     r2, #0x10000
        bl      fw_read
        mov     r6, r0                  @ r6 = bytes read
        mov     r0, r4
        bl      fw_close

        cmp     r6, #4
        blt     discard
        mov     r0, r5
        mov     lr, pc
        mov     pc, r5                  @ payload(r0 = load address)
        b       out

discard:
        mov     r0, r5
        bl      fw_free
        b       out
close:
        mov     r0, r4
        bl      fw_close
out:
        mov     r0, #0                  @ never trigger stock updater unless restore.c patches this
        pop     {r4, r5, r6, pc}

ran_once:
        .word   0
path:
        .asciz  "C:\\HACK.BIN"
        .align  2
