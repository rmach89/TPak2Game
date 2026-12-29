import os,sys,time
from pathlib import Path
import pytest
from test_pak import t,ST,RED  # noqa: F401
from test_tools import screen,go,wait,label
from fake_pak import Bench,Pak,Cart,plug_in
import mempak as M
def letters(s): return bytes(0x0F if c==' ' else ord(c)-48+0x10 if c.isdigit() else ord(c)-65+0x1A for c in s)
def pak(*notes):
    d=bytearray(M.blank()); page=5
    for i,(code,name,pages) in enumerate(notes):
        d[0x300+i*32:0x320+i*32]=code.encode()+b'01'+page.to_bytes(2,'big')+b'\2\0\0\0'+letters('A')+b'\0\0\0'+letters(name).ljust(16,b'\0')
        for k in range(pages):
            d[(page+k)*256:(page+k+1)*256]=os.urandom(256); d[0x100+(page+k)*2:0x102+(page+k)*2]=(1 if k==pages-1 else page+k+1).to_bytes(2,'big')
        page+=pages
    d[0x101]=sum(d[0x10A:0x200])&255; d[0x200:0x300]=d[0x100:0x200]; return bytes(d)
KART=pak(('NKTE','MARIOKART64',121)); TWO=pak(('NKTE','MARIOKART64',20),('NTEA','TETRIS 64',3))
def n64(code,crc,little=False):
    d=bytearray(0x1000); d[:4]=b'\x80\x37\x12\x40'; d[0x10:0x18]=bytes.fromhex(crc); d[0x3B:0x3F]=code.encode()
    return b''.join(d[i:i+4][::-1] for i in range(0,len(d),4)) if little else bytes(d)
@pytest.fixture
def g(t):
    U=t.U; r=U/'roms/n64'; (r/'Mario Kart 64 (USA).z64').write_bytes(n64('NKTE','3E5055B62E92DA52')); (r/'Super Mario 64 (USA).z64').write_bytes(n64('NSME','635A2BFF8B022326')); (r/'Dr. Hack.n64').write_bytes(n64('NHKE','1122334455667788',True))
    (r/'Tetris 64 (Japan).z64').write_bytes(n64('NTEJ','963ADBA6F7D5C89B')); t.PAK_GAMES.clear(); return t
def kart(t): return str(t.U/'roms/n64/Mario Kart 64 (USA).z64')
def test_reading(tmp_path):
    assert M.notes(M.blank())==[] and M.formatted(M.blank()) and M.notes(TWO)==[{'slot':0,'code':'NKTE','name':'MARIOKART64.A','pages':20},{'slot':1,'code':'NTEA','name':'TETRIS 64.A','pages':3}]
    assert M.read_file(M.DEXDRIVE.ljust(0x1040,b'\0')+KART)==KART and M.read_file(KART)==KART and M.read_file(M.blank()+TWO+M.blank()*2)==TWO and M.read_file(M.blank()*4)
    for bad in (b'',(b'not a pak'*4000)[:0x8000],bytes(0x8000),KART[:-1],b'\xff'*0x20000): assert M.read_file(bad) is None
    broken=bytearray(TWO); broken[0x101]^=9; assert M.notes(broken)==M.notes(TWO); broken[0x201]^=9; assert M.read_file(bytes(broken)) is None          # the second list saves it
    loop=bytearray(KART); loop[0x100+20]=0; loop[0x101+20]=5; loop[0x101]=sum(loop[0x10A:0x200])&255; assert M.notes(loop)
def test_games_that_use_one(g):
    names=[x['name'] for x in g.pak_games()]; assert 'Mario Kart 64' in names and 'Super Mario 64' not in names and 'Dr. Hack' in names; assert g.bio_game().endswith('Tetris 64 (Japan).z64')
def test_put_and_take(g):
    t,U,k=g,g.U,kart(g); f=t.PAKS/'mine.mpk'; f.parent.mkdir(parents=True); f.write_bytes(KART); sa,srm=t.pak_files(k); assert sa.name=='Mario Kart 64 (USA).z64.mpk' and srm.name=='Mario Kart 64 (USA).srm'
    assert t.game_pak(k) is None and t.put_pak(f,k) is None; assert len(sa.read_bytes())==0x20000 and sa.read_bytes()[:0x8000]==KART and len(srm.read_bytes())==0x48800 and srm.read_bytes()[0x800:0x8800]==KART
    for i in range(1,4): assert M.formatted(sa.read_bytes()[i*0x8000:(i+1)*0x8000]) and M.formatted(srm.read_bytes()[0x800+i*0x8000:][:0x8000])
    s=bytearray(srm.read_bytes()); s[0:4]=b'eep!'; s[0x20800:0x20804]=b'sram'; srm.write_bytes(s); st=srm.with_suffix('.state.auto'); st.write_bytes(b'x'); two=t.PAKS/'two.n64'; two.write_bytes(M.DEXDRIVE.ljust(0x1040,b'\0')+TWO)
    n=len(list(t.PAKS.iterdir())); assert t.put_pak(two,k)==str(f) and len(list(t.PAKS.iterdir()))==n                    # the old one is there already
    s2=srm.read_bytes(); assert s2[:4]==b'eep!' and s2[0x20800:0x20804]==b'sram' and s2[0x800:0x8800]==TWO and not st.exists()
    played=pak(('NKTE','NEW GHOST',9)); sa.write_bytes(played+sa.read_bytes()[0x8000:]); os.utime(sa,(time.time()+9,)*2); assert t.game_pak(k)==played          # the emulator that was used last counts
    kept=t.put_pak(f,k); assert Path(kept).read_bytes()==played and Path(kept).name.startswith('Mario Kart 64, before 20')
    out=t.take_pak(k); assert Path(out).read_bytes()==KART and len(t.scan_paks())==3; t.delete_pak(f); assert not f.exists() and list((t.BACKUPS/'memory-paks').iterdir())
def test_refusals(g,monkeypatch):
    t,U,k=g,g.U,kart(g); t.PAKS.mkdir(parents=True); f=t.PAKS/'a.mpk'; f.write_bytes(KART); bad=t.PAKS/'b.mpk'; bad.write_bytes(b'x'*0x8000)
    assert [x['notes'] is None for x in sorted(t.scan_paks(),key=lambda x:x['name'])]==[False,True]
    with pytest.raises(t.PakError,match='damaged'): t.put_pak(bad,k)
    with pytest.raises(t.PakError,match='no saves'): t.take_pak(k)
    t.insert(U/ST,U/RED,'gb')
    with pytest.raises(t.PakError,match="Player 1's controller has a Transfer Pak"): t.put_pak(f,U/ST)
    _,srm=t.pak_files(k); srm.parent.mkdir(parents=True,exist_ok=True); srm.write_bytes(b'#RZIPv\1#zz')
    with pytest.raises(t.PakError,match='compression'): t.put_pak(f,k)
    assert srm.read_bytes()==b'#RZIPv\1#zz' and not t.pak_files(k)[0].exists(); srm.unlink()
    monkeypatch.setattr(t,'game_running',lambda:True)
    with pytest.raises(t.PakError,match='still running'): t.put_pak(f,k)
def test_other_pak_in_retroarch(g):
    t,k=g,kart(g); t.PAKS.mkdir(parents=True); f=t.PAKS/'a.mpk'; f.write_bytes(KART); t.conf_edit({'n64.mupen64plus-pak1':'rumble'}); t.put_pak(f,k)
    assert t.conf_get('n64["Mario Kart 64 (USA).z64"].mupen64plus-pak1')=='memory' and t.conf_get('n64["Mario Kart 64 (USA).z64"].parallel-n64-pak1') is None
class Mem:
    def __init__(s,data,kind='memory'): s.d,s.kind,s.reg,s.writes,s.after,s.stuck=bytearray(data),kind,0,0,None,None
    def read(s,a):
        if a<0x8000: return bytes(s.d[a:a+32])
        return bytes([s.reg if s.kind in('rumble','odd') else 0])*32
    def write(s,a,v):
        if a>=0x8000: s.reg=v[0] if s.kind=='odd' or v[0]==0x80 else 0; return
        s.writes+=1
        if a!=s.stuck and (s.after is None or s.writes<=s.after or s.writes>s.after+3): s.d[a:a+32]=v
def bench(t,mp,slot): b=Bench(None,('n64',slot)); plug_in(t.realpak,b,mp); return b
@pytest.mark.parametrize('kind',['memory','odd'])
def test_real_pak(g,monkeypatch,kind):
    t=g; m=Mem(TWO,kind); b=bench(t,monkeypatch,m); b.noise=.01; seen=[]; out=t.dump_pak(seen.append); assert Path(out).read_bytes()==TWO and m.writes==0 and not b.open and not b.suspended and seen==sorted(seen)
    f=t.PAKS/'k.mpk'; f.write_bytes(KART); seen.clear(); kept=t.write_pak(f,seen.append); assert bytes(m.d)==KART and kept==out and seen==sorted(seen) and max(seen)<=99 and m.reg==0 and not t.realpak.writing
def test_real_pak_trouble(g,monkeypatch):
    t=g; t.PAKS.mkdir(parents=True); f=t.PAKS/'k.mpk'; f.write_bytes(KART); m=Mem(TWO); m.after=50; bench(t,monkeypatch,m)
    with pytest.raises(t.PakError,match='old content was put back'): t.write_pak(f)
    assert bytes(m.d)==TWO; m=Mem(TWO); m.stuck=0x500; bench(t,monkeypatch,m)
    with pytest.raises(t.PakError,match='old content was put back'): t.write_pak(f)
    assert bytes(m.d)==TWO and any(p.read_bytes()==TWO for p in t.PAKS.iterdir())
    for slot,why in ((Mem(TWO,'rumble'),"isn't a Memory Pak"),(Pak(None),"isn't a Memory Pak"),(None,'nothing is in its slot')):
        bench(t,monkeypatch,slot)
        with pytest.raises(t.PakError,match=why): t.dump_pak()
        with pytest.raises(t.PakError,match=why): t.write_pak(f)
    b=Bench(None,None); plug_in(t.realpak,b,monkeypatch)
    with pytest.raises(t.PakError,match='no N64 controller'): t.dump_pak()
    monkeypatch.setattr(t.realpak,'adapters',lambda:([],True))
    with pytest.raises(t.PakError,match="can't reach a Memory Pak"): t.dump_pak()
@pytest.fixture
def bio(g,tmp_path,monkeypatch):
    t=g; b=tmp_path/'bin'; b.mkdir(); (b/'mupen64plus').write_text('real'); monkeypatch.setattr(t,'BIN',b/'mupen64plus'); monkeypatch.setattr(t,'REAL_BIN',b/'mupen64plus.batocera'); monkeypatch.setattr(t,'RUN',tmp_path/'run')
    h=t.USERDATA/'system/scripts/tpak2game'; h.parent.mkdir(parents=True,exist_ok=True); h.write_text('#!/bin/bash\n'); h.chmod(0o755); return t
K=['n64["Tetris 64 (Japan).z64"].'+x for x in ('emulator','core')]
def test_bio(bio,tmp_path,monkeypatch):
    t=bio; rom=t.bio_game(); monkeypatch.setattr(t.esmenu,'usual_emulator',lambda:'mupen64plus'); t.set_bio(rom,True); assert t.has_bio(t.load_state(),rom) and t.conf_get(K[0]) is None and not t.load_state().get('restart')
    t.hook('gameStart','n64','mupen64plus','glide64mk2',rom); assert t.REAL_BIN.read_text()=='real' and 'tpak.py' in t.BIN.read_text()
    c=tmp_path/'cfg'; c.mkdir(); (c/'mupen64plus.cfg').write_text('[Core]\nVersion = 1.01\n[Input-SDL-Control1]\nplugin = 2\nplugged = True\n[Input-SDL-Control2]\nplugin = 2\n'); before=(c/'mupen64plus.cfg').read_text()
    ran=[]; monkeypatch.setattr(t.os,'execv',lambda *a:ran.append(a)); args=['--corelib','x','--configdir',str(c),'--datadir',str(c),rom]; t.start_several(args)
    got=ran[0][1]; assert got[got.index('--configdir')+1]==str(t.RUN) and got[got.index('--datadir')+1]==str(c) and got[-1]==rom and (t.RUN/'mupen64plus.cfg').read_text().count('plugin = 0')==2 and (c/'mupen64plus.cfg').read_text()==before
    t.hook('gameStop','n64','mupen64plus','glide64mk2',rom); assert t.BIN.read_text()=='real' and not t.REAL_BIN.exists()
    t.hook('gameStart','n64','libretro','mupen64plus-next',rom); t.hook('gameStart','n64','mupen64plus','x',kart(t)); assert t.BIN.read_text()=='real'
    t.set_bio(rom,False); assert not t.has_bio(t.load_state(),rom); t.hook('gameStart','n64','mupen64plus','x',rom); assert t.BIN.read_text()=='real'
def test_bio_changes_the_emulator_and_back(bio,monkeypatch):
    t=bio; rom=t.bio_game(); monkeypatch.setattr(t.esmenu,'usual_emulator',lambda:'libretro'); t.conf_edit({K[1]:'parallel_n64'}); t.set_bio(rom,True); t.set_bio(rom,True)
    assert [t.conf_get(k) for k in K]==['mupen64plus','glide64mk2'] and t.load_state()['restart']; t.eject_all(); assert [t.conf_get(k) for k in K]==[None,'parallel_n64'] and not t.load_state()['bio']
def test_bio_refusals(bio,monkeypatch):
    t=bio; rom=t.bio_game()
    with pytest.raises(t.PakError,match='zipped'): t.set_bio(rom[:-4]+'.zip',True)
    (t.USERDATA/'system/scripts/tpak2game').chmod(0o644)
    if not os.access(t.USERDATA/'system/scripts/tpak2game',os.X_OK):
        with pytest.raises(t.PakError,match='drive'): t.set_bio(rom,True)
    t.BIN.unlink()
    with pytest.raises(t.PakError,match="doesn't have Mupen64Plus"): t.set_bio(rom,True)
    assert not t.load_state().get('bio')
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_screens(bio,monkeypatch,size):
    t=bio; t.PAKS.mkdir(parents=True); (t.PAKS/'Old pak.mpk').write_bytes(TWO); (t.PAKS/'Junk.mpk').write_bytes(b'z'*99); monkeypatch.setattr(t.esmenu,'usual_emulator',lambda:'mupen64plus'); a=screen(t,monkeypatch,size)
    go(a,'alt'); label(a,'Accessories'); label(a,'Bio Sensor'); go(a,'ok'); assert t.has_bio(t.load_state(),t.bio_game()) and [i for i in a.pages[-1]['items'] if i[0]=='Bio Sensor'][0][1]().startswith('On'); label(a,'Bio Sensor'); go(a,'ok'); assert not t.has_bio(t.load_state(),t.bio_game())
    label(a,'Memory Paks'); label(a,'Junk'); assert a.dialog; a.dialog=None; label(a,'Old pak'); label(a,'Put it in a game'); assert a.pages[-1]['items'][0][0]=='Mario Kart 64' and 'Has a save' in a.pages[-1]['items'][0][1]
    go(a,'ok'); assert a.dialog; go(a,'ok'); assert t.game_pak(kart(t))==TWO and a.pages[-1]['title']=='Memory Paks'
    label(a,'Take one out of a game'); label(a,'Mario Kart 64'); assert a.pages[-1]['title']=='Memory Paks'
    bench(t,monkeypatch,Mem(KART)); label(a,'Copy a real Memory Pak'); assert not a.dialog and any(i[0].startswith('Real Memory Pak') for i in a.pages[-1]['items'])
    label(a,'Old pak'); label(a,'Delete'); go(a,'left','ok'); assert not (t.PAKS/'Old pak.mpk').exists() and a.pages[-1]['title']=='Memory Paks' and not a.dialog; go(a,'back','back','back'); assert not a.pages
def test_every_player_has_one(g):
    t,k=g,kart(g); t.PAKS.mkdir(parents=True); f=t.PAKS/'a.mpk'; f.write_bytes(KART); t.put_pak(f,k); f.write_bytes(TWO)
    for n in (3,4): t.put_pak(f,k,n)
    assert [t.game_pak(k,n)==x for n,x in ((1,KART),(3,TWO),(4,TWO))]==[True]*3 and M.notes(t.game_pak(k,2))==[] and t.conf_get('n64["Mario Kart 64 (USA).z64"].mupen64plus-pak3')=='memory' and t.conf_get('n64["Mario Kart 64 (USA).z64"].mupen64plus-pak1') is None
    sa,srm=t.pak_files(k); assert len(sa.read_bytes())==0x20000 and len(srm.read_bytes())==0x48800 and t.take_pak(k,3)==str(f); t.move_note(('game',k,3),1,('game',k,2),True); assert [n['name'] for n in M.notes(t.game_pak(k,2))]==['TETRIS 64.A'] and len(M.notes(t.game_pak(k,3)))==1 and t.game_pak(k,1)==KART
    U=t.U; t.insert(U/ST,U/RED,'gb'); t.put_pak(f,str(U/ST),2); assert t.game_pak(U/ST,2)==TWO
