import os,sys,time,zlib,struct
from pathlib import Path
import pytest
from test_pak import t,ST,RED,RS  # noqa: F401
from test_tools import screen,go,wait,label
from test_mempak import pak,Mem,g,kart,bio,KART,TWO,M  # noqa: F401
from fake_pak import Bench,Pak,Cart
import camera
class Slot:                                    # Rumble Pak or Bio Sensor
    def __init__(s,number): s.n,s.reg,s.on,s.log=number,0,0,[]
    def read(s,a): return bytes([s.reg if 0x8000<=a<0xA000 else 0])*32
    def write(s,a,v):
        if 0x8000<=a<0xA000: s.reg=s.n if v[0]==s.n else 0
        elif a>=0xC000: s.log.append(v[0])
class Desk(Bench):
    def __init__(s,*pads): super().__init__(*pads); s.ms=5; s.state=bytes(4)
    def command(s,d):
        if d[0]==1: s.ms=d[2]; return d[:2]
        if d[0]==2: return bytes([2,d[1],s.ms])
        return super().command(d)
    def controller(s,kind,slot,tx):
        if kind=='mouse': return b'\2\0\0'
        if tx[0]==1: return s.state() if callable(s.state) else s.state
        return super().controller(kind,slot,tx)
def desks(t,mp,*ds):
    class Fake(t.realpak.Adapter):
        def __init__(s,device,name,size): s.b=ds[int(device)]; s.name,s.size=name,size; s.b.open+=1; assert s.b.open==1
        def close(s): s.b.open-=1
        def feature(s,n,data):
            if n==6: s.b.answer=s.b.command(bytes(data[1:])); return len(data)
            a,s.b.answer=s.b.answer[:s.size],b''; data[1:1+len(a)]=a; return len(a)+1 if a else 0
    mp.setattr(t.realpak,'Adapter',Fake); mp.setattr(t.realpak,'adapters',lambda:([(str(i),f'Dual N64 {i}',63,2) for i in range(len(ds))],False)); mp.setattr(t.realpak.time,'sleep',lambda s:None); t.realpak.chosen=None
def rom(title,kind=0x13,ram=3,size=2):
    d=bytearray(0x8000<<size); d[0x134:0x134+len(title)]=title.encode(); d[0x147],d[0x148],d[0x149],d[0x14A]=kind,size,ram,1; d[0x14D]=(-sum(d[0x134:0x14D])-25)&255; s=sum(d)&0xffff; d[0x14E:0x150]=s.to_bytes(2,'big'); return bytes(d)
def rest(*ds): return all(not d.open and not d.suspended for d in ds)
def test_four_controllers(t,monkeypatch):
    a=Desk(('n64',Mem(KART)),('n64',Slot(0x80))); b=Desk(('n64',Pak(Cart(rom('POKEMON YELLOW'),os.urandom(0x8000)))),('n64',Slot(0x81))); desks(t,monkeypatch,a,b)
    got=t.realpak.look(); assert [(x['player'],x['pak'],x['title']) for x in got]==[(1,'Memory Pak',''),(2,'Rumble Pak',''),(3,'Transfer Pak','POKEMON YELLOW'),(4,'Bio Sensor','')] and {x['interval'] for x in got}=={5} and rest(a,b)
    t.realpak.set_interval(1); assert a.ms==b.ms==1 and rest(a,b); t.realpak.buzz(2); assert a.pads[1][1].log==[1,0]
    with pytest.raises(t.PakError,match='no Rumble'): t.realpak.buzz(1)
    with pytest.raises(t.PakError,match="isn't there"): t.realpak.buzz(5)
    c=Desk(None,('mouse',None)); d=Desk(('gc',None),('n64',None)); desks(t,monkeypatch,c,d); assert [(x['pad'],x['pak']) for x in t.realpak.look()]==[('',''),('N64 mouse',''),('GameCube controller',''),('N64 controller','')]
    e=Desk(('n64',Pak(None)),('n64',Mem(KART,'odd'))); desks(t,monkeypatch,e); assert [(x['pak'],x['title']) for x in t.realpak.look()]==[('Transfer Pak',''),('Memory Pak','')] and rest(e)
    a.noise=.02; desks(t,monkeypatch,a,b); assert [x['pak'] for x in t.realpak.look()][:3]==['Memory Pak','Rumble Pak','Transfer Pak']
    three=[Desk(None,None) for _ in range(3)]; desks(t,monkeypatch,*three); assert len(t.realpak.look())==4                 # an N64 has four
    monkeypatch.setattr(t.realpak,'adapters',lambda:([],False))
    with pytest.raises(t.PakError,match='No adapter'): t.realpak.look()
def test_stick(t,monkeypatch):
    n=[0]
    def state(): n[0]+=1; return [b'\x80\x20\x50\x00',b'\x10\x00\xb0\xb4',b'\x00\x01\x00\x47'][n[0]%3]
    d=Desk(None,('n64',None)); d.state=state; desks(t,monkeypatch,d); got=t.realpak.try_controller(2,.05); assert got=={'left':80,'right':80,'up':71,'down':76,'buttons':got['buttons']} and set(got['buttons'])=={'A','Start','L','C right'} and rest(d)
    d.pads[1]=None
    with pytest.raises(t.PakError,match='stopped answering'): t.realpak.try_controller(2,1)
    assert rest(d)
def test_each_controller_can_be_chosen(t,monkeypatch):
    saves=[os.urandom(0x8000) for _ in range(4)]; carts=[Cart(rom(f'GAME {i}'),s) for i,s in enumerate(saves)]; ds=[Desk(*[('n64',Pak(c)) for c in carts[i:i+2]]) for i in (0,2)]; desks(t,monkeypatch,*ds)
    for n in range(4):
        t.realpak.chosen=n+1; info=t.look_at_cart(); assert info['title']==f'GAME {n}'; copy,_=t.dump_save(info['id']); assert Path(copy).read_bytes()==saves[n]
    t.realpak.chosen=None; assert t.look_at_cart()['title']=='GAME 0' and rest(*ds); t.realpak.wake()
    ids=[x['id'] for x in t.realpak.look()]; assert t.real_player(ids[2])==3 and t.real_player('nope') is None
def test_live_finds_its_cartridge(t,monkeypatch):
    h=t.USERDATA/'system/scripts/tpak2game'; h.parent.mkdir(parents=True,exist_ok=True); h.write_text('#!/bin/bash\n'); h.chmod(0o755)
    U=t.U; data=(U/RED).read_bytes(); other=Cart(rom('POKEMON BLUE'),os.urandom(0x8000)); save=bytes([7])*0x100+os.urandom(0x7f00); mine=Cart(data,save); monkeypatch.setattr(t,'pokemon_save_ok',lambda *a:None)
    ds=[Desk(('n64',Pak(other)),None),Desk(None,('n64',Pak(mine)))]; desks(t,monkeypatch,*ds); t.insert(U/ST,U/RED,'gb'); t.set_live(str(U/ST),True); before=bytes(other.ram)
    t.hook('gameStart','n64','libretro','mupen64plus-next',str(U/ST)); assert t.save_file(U/RED,'gb').read_bytes()[:0x8000]==save, t.load_state()
    new=os.urandom(0x8000); t.save_file(U/RED,'gb').write_bytes(new); t.hook('gameStop','n64','libretro','mupen64plus-next',str(U/ST)); assert bytes(mine.ram)==new and bytes(other.ram)==before and rest(*ds)
def test_moving_one_save():
    a=pak(('NKTE','GHOST',100),('NTEA','TETRIS',3)); b=pak(('NDYE','DKR',20),)
    c=M.with_save(b,a,1); assert [n['name'] for n in M.notes(c)]==['DKR.A','TETRIS.A'] and M.left(c)==100 and M.left(b)==103
    body=lambda p,i: b''.join(p[x*256:x*256+256] for x in M._pages(p,i)); assert body(c,1)==body(a,1) and body(c,0)==body(b,0)
    d=M.without(c,0); assert [n['slot'] for n in M.notes(d)]==[1] and M.left(d)==120; e=M.with_save(d,a,0); assert body(e,0)==body(a,0) and body(e,1)==body(a,1) and M.left(e)==20           # fills the gap
    again=M.with_save(e,a,1); assert len(M.notes(again))==2 and M.twin(a,1,e) and not M.twin(a,1,b)
    with pytest.raises(M.NoRoom,match='100 pages, and the other Memory Pak has 20'): M.with_save(pak(('NAAE','BIG',103)),a,0)
    full=pak(*[('NAAE',f'S{i}',1) for i in range(16)])
    with pytest.raises(M.NoRoom,match='16 saves'): M.with_save(full,a,1)
    broken=bytearray(a); p=M._pages(a,1)[1]; broken[0x100+p*2+1]=p; broken=bytes(M._with_index(broken,bytearray(broken[0x100:0x200])))
    with pytest.raises(M.NoRoom,match='damaged'): M.with_save(b,broken,1)
def test_moving_between_everything(g,monkeypatch):
    t,k=g,kart(g); t.PAKS.mkdir(parents=True); f=t.PAKS/'a.mpk'; f.write_bytes(TWO); m1,m2=Mem(M.blank()),Mem(pak(('NDYE','DKR',20))); d1,d2=Desk(('n64',m1),None),Desk(None,('n64',m2)); desks(t,monkeypatch,d1,d2); seen=[]
    names=lambda d:[n['name'] for n in M.notes(bytes(d))]
    t.move_note(('file',str(f)),1,('real',4),progress=seen.append); assert names(m2.d)==['DKR.A','TETRIS 64.A'] and names(f.read_bytes())==['MARIOKART64.A','TETRIS 64.A'] and seen==sorted(seen) and max(seen)<100
    t.move_note(('real',4),0,('real',1),remove=True); assert names(m2.d)==['TETRIS 64.A'] and names(m1.d)==['DKR.A'] and rest(d1,d2)
    t.move_note(('file',str(f)),0,('game',k),remove=True); assert names(t.game_pak(k))==['MARIOKART64.A'] and names(f.read_bytes())==['TETRIS 64.A']
    t.move_note(('game',k),0,('real',1)); assert names(m1.d)==['DKR.A','MARIOKART64.A'] and any(names(p.read_bytes())==['DKR.A'] for p in t.PAKS.iterdir())
    with pytest.raises(t.PakError,match='different'): t.move_note(('real',1),0,('real',1))
    before=bytes(m1.d); t.PAKS.joinpath('full.mpk').write_bytes(pak(('NAAE','BIG',123)))
    with pytest.raises(t.PakError,match='has 0 left'): t.move_note(('real',1),0,('file',str(t.PAKS/'full.mpk')),remove=True)
    assert bytes(m1.d)==before
def test_when_a_pak_comes_loose_nothing_is_lost(g,monkeypatch):
    t=g; src=pak(('NKTE','GHOST',9)); m1,m2=Mem(src),Mem(pak(('NDYE','DKR',20))); before=bytes(m2.d); m2.stuck=0x500; d=Desk(('n64',m1),('n64',m2)); desks(t,monkeypatch,d); m2.stuck=256*25
    with pytest.raises(t.PakError,match='old content was put back'): t.move_note(('real',1),0,('real',2),remove=True)
    assert bytes(m1.d)==src and bytes(m2.d)==before and rest(d)
def film(n=3):
    d=bytearray(0x20000); d[0x11B2:0x11D0]=b'\xff'*30
    for i in range(n): d[0x11B2+i+4]=n-1-i; d[0x2000+(i+4)*0x1000:0x2E00+(i+4)*0x1000]=bytes([0x80,0x01]*8*224) if i else bytes(range(256))*14
    return bytes(d)
def test_camera(t,monkeypatch):
    p=camera.photos(film()); assert [n for n,_ in p]==[1,2,3] and len(p[0][1])==128*112 and p[0][1][:9]==bytes([170,255,255,255,255,255,255,85,170]) and set(p[0][1])=={255,170,85}
    assert camera.photos(bytes(0x20000))==[] and camera.photos(b'')==[] and len(camera.photos(bytearray(b'\0'*0x2000)+os.urandom(0x1E000)))==30
    png=camera.png(p[0][1]); assert png[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',png[16:24])==(512,448)
    c=Cart(rom('GAMEBOYCAMERA',0xFC,4,3),film()); d=Desk(None,('n64',Pak(c))); desks(t,monkeypatch,d); out=t.dump_camera(); assert Path(out).read_bytes()==film() and t.dump_camera()==out and rest(d)
    f=t.films(t.scan_gb())[0]; assert t.save_photos(f,f['photos'])==3 and len(list((t.USERDATA/'screenshots').glob('*.png')))==3
    d.pads[1]=('n64',Pak(Cart(rom('POKEMON RED'),bytes(0x8000))))
    with pytest.raises(t.PakError,match='POKEMON RED, not a Game Boy Camera'): t.dump_camera()
def test_direct(bio,tmp_path,monkeypatch):
    t=bio; U=t.U; monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); d=Desk(('n64',None),None); desks(t,monkeypatch,d); k=kart(t); st=str(U/ST); start=lambda r,e='mupen64plus': t.hook('gameStart','n64',e,'glide64mk2',r); stop=lambda r: t.hook('gameStop','n64','mupen64plus','glide64mk2',r); on=lambda: 'tpak.py' in t.BIN.read_text()
    start(k); assert not on(); t.set_direct(True); start(k,'libretro'); assert not on(); start(k); assert on()
    c=tmp_path/'cfg'; c.mkdir(); (c/'mupen64plus.cfg').write_text('[Core]\nR4300Emulator = 2\nSaveSRAMPath = "/x/"\n'); ran=[]; monkeypatch.setattr(t.os,'execv',lambda *a:ran.append(a[1])); args=lambda r:['--corelib','c','--gfx','g','--configdir',str(c),'--datadir',str(c),r]
    t.start_several(args(k)); assert ran[-1][1:3]==['--input',str(t.DIRECT)] and ran[-1][3:]==args(k); d.suspended=True; stop(k); assert not on() and not d.suspended and 'stepped_in' not in t.load_state()
    t.start_several(args(st)); a=ran[-1]; cfg=(t.RUN/'mupen64plus.cfg').read_text(); assert '--input' in a and a[a.index('--corelib')+1]==str(t.ENGINE) and 'R4300Emulator = 1' in cfg and 'SaveSRAMPath = "/x/"' in cfg and a[-1]==st       # Stadium with a real Transfer Pak
    t.set_bio(t.bio_game(),True); assert not t.has_direct(t.load_state(),t.bio_game()); t.insert(st,U/RED,'gb'); assert not t.has_direct(t.load_state(),st) and t.has_direct(t.load_state(),k)
    monkeypatch.setattr(t.realpak,'adapters',lambda:([],False)); start(k); assert not on()                                          # nothing plugged in: as always
    t.set_direct(False); monkeypatch.setenv('TPAK_ENGINE_LOADS','no')
    with pytest.raises(t.PakError,match='only work on a PC'): t.set_direct(True)
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_screens_with_four(bio,monkeypatch,size):
    t=bio; monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); m1,m3=Mem(TWO),Mem(pak(('NDYE','DKR',20))); film_cart=Cart(rom('GAMEBOYCAMERA',0xFC,4,3),film()); a_,b_=Desk(('n64',m1),('n64',Slot(0x80))),Desk(('n64',m3),('n64',Pak(film_cart))); desks(t,monkeypatch,a_,b_); a=screen(t,monkeypatch,size); say=[]; monkeypatch.setattr(a,'say',say.append)
    go(a,'alt'); label(a,'Accessories'); label(a,'Real controllers'); wait(a); p=a.pages[-1]; assert [i[0] for i in p['items']]==[f'Controller {n}: N64 controller' for n in (1,2,3,4)]+['Direct controllers: off','Lag: 5 ms','Look again'], a.dialog
    label(a,'Direct controllers: off'); go(a,'ok'); assert a.pages[-1]['items'][4][0]=='Direct controllers: on'; label(a,'Lag: 5 ms'); go(a,'ok'); wait(a); assert a_.ms==b_.ms==1 and a.pages[-1]['items'][5][0]=='Lag: 1 ms'
    label(a,'Controller 2: N64 controller'); label(a,'Shake'); assert say[-1]=='Did it shake?' and a_.pads[1][1].log==[1,0]; monkeypatch.setattr(t.realpak,'try_controller',lambda n,progress=None:{'left':80,'right':79,'up':70,'down':66,'buttons':['A']}); label(a,'Test stick and buttons'); assert '66 down' in a.dialog['text']; a.dialog=None; go(a,'back','back')
    label(a,'Camera photos'); label(a,'Copy a real Camera'); wait(a); assert len(a.pages[-1]['items'])==2 and not a.dialog; go(a,'down','ok','down'); label(a,'Save them all'); assert '3 pictures' in say[-1]; go(a,'back','back')
    label(a,'Memory Paks'); label(a,'Copy a real Memory Pak'); wait(a); assert [i[0] for i in a.pages[-1]['items']]==['Controller 1','Controller 3']; go(a,'down','ok'); wait(a); assert any(M.notes(p.read_bytes())[0]['name']=='DKR.A' for p in t.PAKS.iterdir())
    label(a,'Move one save'); wait(a); assert [i[0] for i in a.pages[-1]['items'][:2]]==['Controller 1','Controller 3'] and 'Mario Kart 64' in [i[0] for i in a.pages[-1]['items']]; label(a,'Controller 1'); wait(a); label(a,'TETRIS 64.A'); wait(a); assert 'Controller 1' not in [i[0] for i in a.pages[-1]['items']]
    label(a,'Controller 3'); go(a,'right','ok'); wait(a); assert [n['name'] for n in M.notes(bytes(m1.d))]==['MARIOKART64.A'] and len(M.notes(bytes(m3.d)))==2 and a.pages[-1]['title']=='Memory Paks' and 'moved' in say[-1]; go(a,'back','back','back'); assert not a.pages and rest(a_,b_)
