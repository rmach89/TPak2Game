"""A made-up Game Boy ROM."""
def gb(title,cart,ram,jp=0,cgb=0):
    d=bytearray(0x8000); t=title.encode(); d[0x134:0x134+len(t)]=t; d[0x143]=cgb; d[0x147]=cart; d[0x149]=ram; d[0x14A]=0 if jp else 1; d[0x14D]=(-sum(d[0x134:0x14D])-25)&255; return bytes(d)
