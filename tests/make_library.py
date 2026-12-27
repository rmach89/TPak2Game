import sys,os,zipfile
from pathlib import Path
U=Path(sys.argv[1])
def gb(title,cart,ram,jp=0,cgb=0):
    d=bytearray(0x8000); t=title.encode(); d[0x134:0x134+len(t)]=t; d[0x143]=cgb; d[0x147]=cart; d[0x149]=ram; d[0x14A]=0 if jp else 1; d[0x14D]=(-sum(d[0x134:0x14D])-25)&255; return bytes(d)
def n64(crc,region,order='z'):
    d=bytearray(0x1000); d[:4]=b'\x80\x37\x12\x40'; d[0x10:0x18]=bytes.fromhex(crc); d[0x3E]=ord(region)
    if order=='v': d=bytearray(b''.join(bytes(d[i:i+2][::-1]) for i in range(0,len(d),2)))
    if order=='n': d=bytearray(b''.join(bytes(d[i:i+4][::-1]) for i in range(0,len(d),4)))
    return bytes(d)
for p in ('roms/n64','roms/gb','roms/gbc','saves/gb','saves/gbc','saves/n64','system/scripts','system/services'): (U/p).mkdir(parents=True,exist_ok=True)
N=U/'roms/n64'
(N/'Pokemon Stadium (USA).z64').write_bytes(n64('90F5D9B39D0EDCF0','E'))
(N/'Pokemon Stadium 2 (USA).n64').write_bytes(n64('03571182892FD06D','E','n'))
(N/'Mario Golf (USA).v64').write_bytes(n64('664BA3D4678A80B7','E','v'))
(N/'Mario Tennis (Europe).z64').write_bytes(n64('839F3AD5406D15FA','P'))
(N/'Pokemon Stadium (Hack = #1).z64').write_bytes(n64('0000000000000001','E'))
(N/'Super Something 64 (USA).z64').write_bytes(n64('1111111111111111','E'))
with zipfile.ZipFile(N/'Perfect Dark (USA) (Rev 1).zip','w') as z: z.writestr('Perfect Dark (USA) (Rev 1).z64',n64('41F2B98FB458B466','E'))
G=U/'roms/gb';C=U/'roms/gbc'
(G/'Pokemon - Red Version (USA, Europe).gb').write_bytes(gb('POKEMON RED',0x13,3))
(G/'Pocket Monsters - Midori (Japan).gb').write_bytes(gb('POKEMON GREEN',3,3,1))
with zipfile.ZipFile(G/'Pokemon - Blue Version (USA, Europe).zip','w') as z: z.writestr('Pokemon - Blue Version (USA, Europe).gb',gb('POKEMON BLUE',0x13,3))
(G/'Tetris (World).gb').write_bytes(gb('TETRIS',0,0))
(C/'Pokemon - Crystal Version (USA).gbc').write_bytes(gb('PM_CRYSTAL',0x10,3,0,0xC0))
(C/'Pokemon - Gold Version (USA, Europe).gbc').write_bytes(gb('POKEMON_GLD',0x10,3,0,0x80))
(C/'Mario Golf (USA).gbc').write_bytes(gb('MARIO GOLF',0x1b,3,0,0x80))
(C/'Mario Tennis (USA).gbc').write_bytes(gb('MARIO TENNIS',0x1b,3,0,0x80))
(C/'Perfect Dark (USA).gbc').write_bytes(gb('PERFECT DARK',0x1b,3,0,0xC0))
(U/'saves/gb/Pokemon - Red Version (USA, Europe).srm').write_bytes(os.urandom(0x8000))
(U/'saves/gbc/Mario Golf (USA).srm').write_bytes(os.urandom(0x8000))
(U/'system/batocera.conf').write_bytes('system.language=en_US\n# comment\nn64["Pokemon Stadium (USA).z64"].emulator=mupen64plus\nglobal.name=caf\u00e9\n'.encode('latin1'))

(N/'Mario Golf 64 (Japan).z64').write_bytes(n64('734F816BC6A6EB67','J'))
(N/'Nushi Tsuri 64 (Japan) (Rev 1).z64').write_bytes(n64('C5F1DE795D4BEB6E','J'))
(N/'Puyo Puyo~n Party (Japan).z64').write_bytes(n64('4B4672B92DBE5DE7','J'))
(N/'Pocket Monsters Stadium (Japan).z64').write_bytes(n64('665E8259D098BD1D','J'))
(C/'Umi no Nushi Tsuri 2 (Japan).gbc').write_bytes(gb('NUSHI2',0x1b,3,1,0x80))
(C/'Mario Golf (Europe).gbc').write_bytes(gb('MARIO GOLF',0x1b,3,0,0x80))
E=Path(sys.argv[2]) if len(sys.argv)>2 else None   # Batocera's own menu files, cut down
if E:
    E.mkdir(parents=True,exist_ok=True)
    CMD='emulatorlauncher %CONTROLLERSCONFIG% -system %SYSTEM% -rom %ROM% -gameinfoxml %GAMEINFOXML% -systemname %SYSTEMNAME%'
    (E/'es_systems.cfg').write_text(f"""<?xml version="1.0"?>
<systemList>
  <system><fullname>Game Boy</fullname><name>gb</name><command>{CMD}</command><emulators><emulator name="libretro"><cores><core default="true">gambatte</core></cores></emulator></emulators></system>
  <system><fullname>Nintendo 64</fullname><name>n64</name><command>{CMD}</command>
    <emulators>
      <emulator name="mupen64plus"><cores><core default="true" incompatible_extensions=".zip .7z">glide64mk2</core><core>gliden64</core></cores></emulator>
      <emulator name="libretro"><cores><core>mupen64plus-next</core><core>parallel_n64</core></cores></emulator>
    </emulators></system>
</systemList>
""")
    (E/'es_features.cfg').write_text("""<?xml version="1.0" encoding="UTF-8" ?>
<features>
  <sharedFeatures><feature name="BEZEL" value="bezel" preset="bezel" /></sharedFeatures>
  <emulator name="libretro" features="ratio, cheevos">
    <sharedFeature value="bezel" />
    <cores>
      <core name="gambatte" features="colorization"/>
      <core name="mupen64plus-next" features="netplay, cheevos">
        <feature name="CONTROLLER PAK" value="mupen64plus-pak1" submenu="CONTROLLER 1"><choice name="Memory Pak" value="memory"/></feature>
        <feature name="RDP PLUGIN" value="mupen64plus-rdpPlugin"><choice name="GLideN64" value="gliden64"/></feature>
      </core>
    </cores>
  </emulator>
</features>
""")
