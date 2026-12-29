; SPDX-License-Identifier: GPL-2.0-or-later
; Infrared: shines while A is held, and counts in the save how often it sees the other one's light start.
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
    ld [$A000], a
    ld [$A001], a
    ld [$C000], a           ; light seen last time
    ld [$C001], a           ; my own light
    ld a, $C0
    ldh [$FF56], a
Loop:
    ld a, $10
    ldh [$FF00], a
    ldh a, [$FF00]
    ldh a, [$FF00]
    cpl
    and 1
    ld b, a
    ld a, [$C001]
    cp b
    jr z, .same
    ld a, b
    ld [$C001], a
    or $C0
    ldh [$FF56], a
.same
    ldh a, [$FF56]
    and 2                   ; 0 when there's light
    ld b, a
    ld a, [$C000]
    cp b
    jr z, Loop
    ld a, b
    ld [$C000], a
    or a
    jr nz, Loop
    ld hl, $A000
    inc [hl]
    jr Loop
