import os
def junk(n=0x8000):
    """Random bytes that no Pokemon game takes for a good save. Its check is one byte, so 1 in 256 would pass."""
    d=bytearray(os.urandom(n))
    if n>0x3523 and ~sum(d[0x2598:0x3523])&255==d[0x3523]: d[0x3523]^=0x55
    return bytes(d)
