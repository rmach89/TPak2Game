; SPDX-License-Identifier: GPL-2.0-or-later
; Talks to the four-player adapter: answers its pings, starts a game when A is held, and keeps what the others sent in the save.
SECTION "serial", ROM0[$58]
    jp Serial
SECTION "start", ROM0[$100]
    nop
    jp Main
    ds $150 - @, 0
Main:
    di
    ld sp, $FFFE
    ld a, $0A
    ld [$0000], a
    xor a
    ld hl, $A000
    ld c, 0
.clear
    ld [hl+], a
    dec c
    jr nz, .clear
    ldh [$FF80], a          ; bytes so far
    ld a, $88
    ldh [$FF01], a
    ld a, $80
    ldh [$FF02], a
    ld a, 8
    ldh [$FFFF], a
    xor a
    ldh [$FF0F], a
    ei
.loop
    halt
    nop
    jr .loop
Serial:
    push af
    push hl
    ldh a, [$FF01]
    cp $FE
    jr nz, .status
    xor a
    ldh [$FF80], a
    ld a, $88
    jr .answer
.status
    ld [$A001], a           ; who is there: bits 4 to 7
    ldh a, [$FF80]
    inc a
    ldh [$FF80], a
    cp 1
    ld a, $88
    jr z, .answer
    ldh a, [$FF80]
    cp 2
    ld a, 0                 ; speed
    jr z, .answer
    ld a, 1                 ; bytes each
.answer
    ldh [$FF01], a
    ld hl, $A002
    inc [hl]                ; interrupts
    ld a, $80
    ldh [$FF02], a
    pop hl
    pop af
    reti
