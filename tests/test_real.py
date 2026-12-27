import os,random,sys
from pathlib import Path
import pytest
from test_pak import t,play,gen1,gen2,ST,RED,RS  # noqa: F401
from fake_pak import ACRC,Bench,Cart,Pak,crc,plug_in

def rom(kind,ram,banks=2,title=b'TEST',color=0):
    d=bytearray(random.Random(kind*999+banks).randbytes(banks<<14)); d[0x134:0x150]=bytes(28); d[0x134:0x134+len(title)]=title
    d[0x143]=color or d[0x143]; d[0x147]=kind; d[0x148]=(banks>>1).bit_length()-1; d[0x149]=ram; d[0x14A]=1
    d[0x14D]=(-sum(d[0x134:0x14D])-25)&255; s=sum(d)-d[0x14E]-d[0x14F]&0xFFFF; d[0x14E:0x150]=s.to_bytes(2,'big'); return bytes(d)
@pytest.fixture
def rp(monkeypatch):
    sys.path.insert(0,str(Path(__file__).parent.parent/'app')); import realpak; return realpak
def test_checksums(rp):
    for a in range(0,0x10000,32): assert rp.with_crc(a)==a|ACRC[a]
    for _ in range(50): d=os.urandom(32); assert rp.data_crc(d)==crc(d)
KINDS=[(3,3,64,0x8000),(3,2,8,0x2000),(6,0,16,512),(9,2,2,0x2000),(0x13,3,64,0x8000),(0x10,5,128,0x10000),(0x1b,3,128,0x8000),(0x1b,4,512,0x20000),(0xfc,4,64,0x20000)]
@pytest.mark.parametrize('kind,ram,banks,size',KINDS)
def test_every_chip(rp,monkeypatch,kind,ram,banks,size):
    R=rom(kind,ram,banks); S=os.urandom(size); c=Cart(R,S); b=Bench(None,('n64',Pak(c))); b.noise=.02; plug_in(rp,b,monkeypatch)
    with rp.connected() as k:
        want=k.tidy(S); assert k.ram==size and k.read_save()==want
        if banks<=128: assert k.read_rom()==R
        new=os.urandom(size); k.write_save(new,want); assert k.read_save()==k.tidy(new) and k.tidy(bytes(c.ram))==k.tidy(new)
    assert not c.on and not b.suspended and b.open==0 and not b.pads[1][1].power
def test_what_is_missing(rp,monkeypatch):
    class Memory(Pak):
        def read(self,a): return bytes(32)
        def write(self,a,d): pass
    for pads,words in [((),'no N64 controller'),((('gc',None),),'no N64 controller'),((('n64',None),),'nothing is in its slot'),
                       ((('n64',Memory(None)),),"isn't a Transfer Pak"),((('n64',Pak(None)),),'no cartridge in it')]:
        b=Bench(*pads); plug_in(rp,b,monkeypatch)
        with pytest.raises(rp.NotReady,match=words):
            with rp.connected(): pass
        assert not b.suspended and b.open==0
def test_finds_the_adapter(rp,monkeypatch,tmp_path):
    def node(n,pid,iface,desc,vid='0000289B'):
        d=tmp_path/f'usb/i{n}/dev{n}'; d.mkdir(parents=True); (d/'uevent').write_text(f'DRIVER=hid-generic\nHID_ID=0003:{vid}:{pid:08X}\nHID_NAME=raphnet.net {pid:x}\n')
        (d/'report_descriptor').write_bytes(bytes(desc)); (d.parent/'bInterfaceNumber').write_text(f'{iface:02x}\n')
        (tmp_path/f'cls/hidraw{n}').mkdir(parents=True); (tmp_path/f'cls/hidraw{n}/device').symlink_to(d)
    D=[6,0,255,9,1,0xa1,1,0x15,0,0x26,255,0,0x75,8,0x95,63,9,1,0xb1,0,0xc0]
    monkeypatch.setattr(rp,'SYS',str(tmp_path/'cls')); assert rp.adapters()==([],False)
    node(0,1,0,D); assert rp.adapters()==([],True)
    with pytest.raises(rp.NotReady,match='older model'):
        with rp.connected(): pass
    node(1,0x64,0,[5,1]); node(2,0x64,1,[5,1]); node(3,0x64,2,D); node(10,0x61,1,D[:15]+[40]+D[16:]); node(4,0x61,1,D,'0000046D'); node(5,0x2f,2,D)
    assert rp.adapters()[0]==[('/dev/hidraw3','raphnet.net 64',63),('/dev/hidraw10','raphnet.net 61',40)]

def broken():
    d=bytearray(gen1()); d[0x2600]^=0x55; return bytes(d)
def setup(t,monkeypatch,save,path=RED):
    c=Cart((t.U/path).read_bytes(),save); b=Bench(('n64',Pak(c))); plug_in(t.realpak,b,monkeypatch)
    k=t.U/'system/scripts/transfer-pak'; k.write_text('#!/bin/bash\n'); k.chmod(0o755)
    return c,b,t.look_at_cart()
def test_there_and_back(t,monkeypatch):
    U=t.U; A=gen1(); mine=(U/RS).read_bytes(); c,b,i=setup(t,monkeypatch,A); t.insert(U/ST,U/RED,'gb')
    assert i['rom']==(str(U/RED),'gb') and i['firmware']=='3.6.1' and i['title']=='POKEMON RED'
    copy,used=t.dump_save(i['id']); assert used and Path(copy).read_bytes()==A==(U/RS).read_bytes()==Path(str(U/ST)+'.sav').read_bytes()
    assert mine in [p.read_bytes() for p in (t.BACKUPS/'gb').rglob('*.srm')]
    assert t.put_save(i['id']) is False                    # nothing to do
    B=gen1(); play(t,'n64',U/ST,str(U/ST)+'.sav',B); assert c.ram==A    # not live: the cartridge is left alone
    assert t.put_save(i['id']) is True and c.ram==B and A in [p.read_bytes() for p in (t.BACKUPS/'real-cartridges').rglob('*.sav')]
def test_never_overwrites_unseen_progress(t,monkeypatch):
    U=t.U; A,B,C=gen1(),gen1(),gen1(); c,b,i=setup(t,monkeypatch,A); (U/RS).write_bytes(B)
    with pytest.raises(t.realpak.Changed): t.put_save(i['id'])
    assert c.ram==A; t.dump_save(i['id']); c.ram[:]=C; (U/RS).write_bytes(B)     # played on a real Game Boy since
    with pytest.raises(t.realpak.Changed): t.put_save(i['id'])
    assert c.ram==C; t.put_save(i['id'],True); assert c.ram==B and C in [p.read_bytes() for p in t.BACKUPS.rglob('*.sav')]
def test_bad_saves_stay_put(t,monkeypatch):
    U=t.U; A=gen1(); c,b,i=setup(t,monkeypatch,A); mine=(U/RS).read_bytes()
    for bad in (broken(),b'\xff'*0x8000):
        (U/RS).write_bytes(bad)
        with pytest.raises(t.PakError): t.put_save(i['id'],True)
        assert c.ram==A
        c.ram[:]=bad; (U/RS).write_bytes(mine)
        with pytest.raises(t.PakError): t.dump_save(i['id'])
        assert (U/RS).read_bytes()==mine; c.ram[:]=A
def test_comes_loose_while_writing(t,monkeypatch):
    U=t.U; A,B=gen1(),gen1(); c,b,i=setup(t,monkeypatch,A); t.dump_save(i['id']); (U/RS).write_bytes(B)
    b.unplug_after,b.back=300,True                         # a hiccup: the old save goes back
    with pytest.raises(t.PakError,match='old save was put back'): t.put_save(i['id'])
    assert c.ram==A
    b.unplug_after,b.back,b.save_writes=300,False,0        # really out: half written
    with pytest.raises(t.realpak.Damaged): t.put_save(i['id'])
    assert c.ram not in (A,B) and not b.suspended; b.dead=False
    assert t.put_save(i['id']) is True and c.ram==B          # and finishing it needs no "are you sure"
def test_other_cartridge(t,monkeypatch):
    c,b,i=setup(t,monkeypatch,gen1()); b.pads[0]=('n64',Pak(Cart(rom(0x13,3),bytes(0x8000))))
    for f in (t.put_save,t.dump_save,t.copy_rom):
        with pytest.raises(t.PakError,match='different cartridge'): f(i['id'])
    j=t.look_at_cart(); assert j['rom'] is None
    b.pads[0][1].cart.ram[:]=S=os.urandom(0x8000); copy,used=t.dump_save(j['id']); assert not used and Path(copy).read_bytes()==S
    new=t.copy_rom(j['id']); assert Path(new).read_bytes()==b.pads[0][1].cart.rom and t.look_at_cart()['rom'][0]==new
    t.dump_save(j['id']); assert t.save_file(new,'gb').read_bytes()==S
def test_live(t,monkeypatch):
    U=t.U; A,B,C,D=[gen1() for _ in range(4)]; c,b,i=setup(t,monkeypatch,A); t.insert(U/ST,U/'roms/gb/Pokemon - Blue Version (USA, Europe).zip','gb')
    side=str(U/ST)+'.sav'; t.set_live(U/ST,True); L=lambda:t.load_state()['links'][str(U/ST)]
    assert play(t,'n64',U/ST,side,None)!=A or L()['gb']==str(U/RED)
    assert L()['gb']==str(U/RED) and (U/RS).read_bytes()==A and L()['live']
    assert play(t,'n64',U/ST,side,B)==A and c.ram==B and t.status(str(U/ST),L())[1].startswith('Played live. Your')
    play(t,'gb',U/RED,U/RS,C); assert c.ram==B                # this computer gets ahead...
    assert play(t,'n64',U/ST,side,None)==C and c.ram==C       # ...and the cartridge catches up
    c.ram[:]=D; assert play(t,'n64',U/ST,side,None)==D        # played on a real Game Boy
    pads,b.pads=b.pads,[]; n=t.BACKUPS; assert play(t,'n64',U/ST,side,A)==D and not t.status(str(U/ST),L())[0]   # not connected: plays on
    b.pads=pads; assert play(t,'n64',U/ST,side,None)==A and c.ram==A
    t.hook('gameStart','n64','libretro','mupen64plus-next',str(U/ST)); Path(side).write_bytes(B); b.pads=[]; t.hook('gameStop','n64','libretro','mupen64plus-next',str(U/ST))
    assert (U/RS).read_bytes()==B and 'not on the real cartridge' in t.status(str(U/ST),L())[1]
    b.pads=pads; t.put_save(i['id']); assert c.ram==B
def test_live_half_saved(t,monkeypatch):
    U=t.U; A=gen1(); c,b,i=setup(t,monkeypatch,A); t.insert(U/ST,U/RED,'gb'); t.set_live(U/ST,True)
    play(t,'n64',U/ST,str(U/ST)+'.sav',broken()); assert c.ram==A==(U/RS).read_bytes()
def test_live_wrong_game(t,monkeypatch):
    U=t.U; c,b,i=setup(t,monkeypatch,b'\1\2'*0x4000,'roms/gbc/Mario Golf (USA).gbc'); before=bytes(c.ram)
    t.insert(U/ST,U/RED,'gb'); t.set_live(U/ST,True); play(t,'n64',U/ST,str(U/ST)+'.sav',gen1()); assert c.ram==before
    assert t.load_state()['links'][str(U/ST)]['gb']==str(U/RED)
def test_clock_kept(t,monkeypatch):
    U=t.U; p='roms/gbc/Pokemon - Crystal Version (USA).gbc'; A=gen2(0x2B83,0x2D0D); c,b,i=setup(t,monkeypatch,A,p)
    S=U/'saves/gbc/Pokemon - Crystal Version (USA).srm'; S.write_bytes(gen2(0x2B83,0x2D0D)+b'clockclock'); t.dump_save(i['id']); assert S.read_bytes()==A+b'clockclock'
    assert t.put_save(i['id']) is False
def test_moved_folder(t):
    U=t.U; b=U/'roms/gb/Pokemon - Blue Version (USA, Europe).zip'; t.insert(U/ST,b,'gb'); old=t.OLD_HOME
    s=t.load_state(); l=s['links'][str(U/ST)]; l['cart']=l['cart'].replace(str(t.HOME),str(old)); t.save_state(s)
    side=Path(str(U/ST)+'.gb')
    if side.is_symlink(): side.unlink(); side.symlink_to(l['cart'])
    t.moved(); assert side.read_bytes()[0x134:0x138]==b'POKE' and str(t.HOME) in t.load_state()['links'][str(U/ST)]['cart'] and not old.exists()
def test_installer_names_every_file():
    import re
    root=Path(__file__).parent.parent; names=set(re.search(r'FILES="([^"]*)"',(root/'install.sh').read_text())[1].split())
    assert names=={p.name for p in (root/'app').iterdir() if p.is_file()}
