; SPDX-License-Identifier: GPL-2.0-or-later
; Takes a photo with the Game Boy Camera's sensor each time A is pressed.
SECTION "start", ROM0[$100]
    nop
    jp Main
    ds $150 - @, 0
Main:
    di
    ld sp, $FFFE
    ld a, $0A
    ld [$0000], a
    ld a, $10
    ld [$4000], a           ; the camera's settings
    ld hl, $A001
    xor a
    ld [hl+], a
    ld a, $06               ; how long it looks
    ld [hl+], a
    xor a
    ld [hl+], a
    ld [hl+], a
    ld [hl+], a
    ld c, 16                ; the same three steps for every dot
.steps
    ld a, 64
    ld [hl+], a
    ld a, 128
    ld [hl+], a
    ld a, 192
    ld [hl+], a
    dec c
    jr nz, .steps
.up
    call Held
    jr nz, .up
.down
    call Held
    jr z, .down
    ld a, 1
    ld [$A000], a
.busy
    ld a, [$A000]
    and 1
    jr nz, .busy
    jr .up
Held:
    ld a, $10
    ldh [$FF00], a
    ldh a, [$FF00]
    ldh a, [$FF00]
    cpl
    and 1
    ret
