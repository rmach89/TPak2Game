; SPDX-License-Identifier: GPL-2.0-or-later
; Prints a checkered strip on a Game Boy Printer, then counts in the save each time A is pressed. rgbasm + rgblink + rgbfix -v -m 0x1B -r 3
SECTION "start", ROM0[$100]
    nop
    jp Main
    ds $150 - @, 0
Main:
    di
    ld sp, $FFFE
    xor a
    ldh [$FF40], a
    ld a, $0A
    ld [$0000], a          ; the save can be written
    ld hl, Init
    ld bc, InitEnd - Init
    call Send
    ld hl, Head
    ld bc, HeadEnd - Head
    call Send
    ; 640 bytes: 40 tiles, light and dark in turn. The sum of $3C and $FF pairs
    ld de, 320
.tile
    ld a, $FF
    call Byte
    ld a, $0F
    call Byte
    dec de
    ld a, d
    or e
    jr nz, .tile
    ; checksum: 4 + $80 + 2 + 320 * ($FF + $0F) = $15206
    ld a, $06
    call Byte
    ld a, $52
    call Byte
    xor a
    call Byte
    xor a
    call Byte
    ld [$A010], a          ; the printer's status after the data
    ld hl, Empty
    ld bc, EmptyEnd - Empty
    call Send
    ld hl, Go
    ld bc, GoEnd - Go
    call Send
    ld [$A011], a          ; and after printing
    ld a, $42
    ld [$A000], a
    ld a, $91
    ldh [$FF40], a
Loop:
.vblank
    ldh a, [$FF44]
    cp 144
    jr nz, .vblank
    ld a, $10
    ldh [$FF00], a
    ldh a, [$FF00]
    ldh a, [$FF00]
    cpl
    and 1
    ld b, a
    ld a, [$C000]
    cp b
    jr z, .same
    ld a, b
    ld [$C000], a
    or a
    jr z, .same
    ld hl, $A001
    inc [hl]
.same
.out
    ldh a, [$FF44]
    cp 144
    jr z, .out
    jr Loop
Send:                       ; bc bytes at hl. a = the last answer
    ld a, [hl+]
    call Byte
    push af
    dec bc
    ld a, b
    or c
    jr z, .done
    pop af
    jr Send
.done
    pop af
    ret
Byte:
    ldh [$FF01], a
    ld a, $81
    ldh [$FF02], a
.wait
    ldh a, [$FF02]
    bit 7, a
    jr nz, .wait
    ldh a, [$FF01]
    ret
Init: db $88,$33,1,0,0,0,1,0,0,0
InitEnd:
Head: db $88,$33,4,0,$80,2
HeadEnd:
Empty: db $88,$33,4,0,0,0,4,0,0,0
EmptyEnd:
Go: db $88,$33,2,0,4,0,1,$13,$E4,$40,$3E,1,0,0
GoEnd:
