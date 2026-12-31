import hashlib,json,os,shutil,struct,sys,time
from pathlib import Path
import pytest
from test_pak import t,ST,RED,RS   # noqa: F401
from test_tools import screen,go,wait,label   # noqa: F401
from test_seventeen import CRY
import camera
ROMDIR=Path(__file__).parent/'roms'
@pytest.fixture
def g(t,monkeypatch):
    import gbplay; monkeypatch.setenv('SDL_AUDIODRIVER','dummy'); monkeypatch.setattr(gbplay,'tpak',t); monkeypatch.setattr(gbplay,'RUN',Path(t.U).parent/'gb-run'); monkeypatch.setattr(gbplay,'KEEP',t.HOME/'gameboy'); gbplay.t=t; return gbplay
@pytest.fixture
def real(g):
    if not g.loads(): pytest.skip('gameboy.so needs SDL2 on x86_64')
    return g
def rom(g,name,to,system='gb'):
    p=g.t.ROMS/system/to; p.parent.mkdir(parents=True,exist_ok=True); shutil.copy(ROMDIR/f'{name}.gb',p); return str(p),system
def until(s,want,seconds=12):
    end=time.time()+seconds
    while time.time()<end and not want(): s.tick(); time.sleep(.02)
    assert want()
def test_printer(real):
    t=real.t; r=rom(real,'printer','Printer Test (USA).gb'); s=real.Session('printer',[r]); b=s.boys[0]['s']; until(s,lambda:s.pictures); auto=t.SAVES/'gb'/'Printer Test (USA).state.auto'; auto.parent.mkdir(parents=True,exist_ok=True); auto.write_text('old')
    path,dots=s.pictures[0]; assert Path(path).parent==t.PHOTOS and Path(path).name.startswith('Printer Test print ') and Path(path).read_bytes()[:4]==b'\x89PNG' and len(dots)==160*16 and dots[:8]==bytes([1,1,1,1,3,3,3,3])
    for _ in range(3):
        f=b.frame; b.buttons=real.A; until(s,lambda:b.frame>f+4); b.buttons=0; until(s,lambda:b.frame>f+9)
    assert s.stop() is None and s.stop() is None; d=(t.SAVES/'gb/Printer Test (USA).srm').read_bytes(); assert len(d)==0x2000 and d[0]==0x42 and d[1]==3 and d[16]&8 and not auto.exists()
    s=real.Session('printer',[r]); until(s,lambda:s.boys[0]['s'].frame>5); s.wait(True); time.sleep(.1); f=s.boys[0]['s'].frame; time.sleep(.2); assert s.boys[0]['s'].frame<=f+1; s.wait(False); assert s.stop() is None and (t.SAVES/'gb/Printer Test (USA).srm').read_bytes()[1]==3 and list((t.BACKUPS/'gb/Printer Test (USA)').glob('*.srm'))
@pytest.mark.parametrize('n',[2,4])
def test_four_players(real,n):
    r=rom(real,'four','F-1 Race (World).gb'); s=real.Session('four',[r]+[(r[0],None)]*(n-1)); until(s,lambda:all(b['s'].linked and b['s'].frame>40 for b in s.boys)); assert s.stop() is None
    who=(1<<n)-1; assert [(real.RUN/str(i)/'game.sav').read_bytes()[1]>>4 for i in range(n)]==[who]*n and sorted((real.RUN/str(i)/'game.sav').read_bytes()[1]&7 for i in range(n))==list(range(1,n+1)) and len(list((real.t.SAVES/'gb').glob('F-1*.srm')))==1
def test_infrared(real):
    a,b=rom(real,'light','One.gbc','gbc'),rom(real,'light','Two.gbc','gbc'); s=real.Session('mystery',[a,b]); x,y=(z['s'] for z in s.boys); until(s,lambda:x.linked and y.linked and x.frame>5)
    for _ in range(4):
        f=x.frame; x.buttons=real.A; until(s,lambda:x.frame>f+4); x.buttons=0; until(s,lambda:x.frame>f+9)
    assert s.stop() is None and (real.t.SAVES/'gbc/Two.srm').read_bytes()[0]==4 and (real.t.SAVES/'gbc/One.srm').read_bytes()[0]==0
    with pytest.raises(real.t.PakError,match='Color'): real.Session('mystery',[rom(real,'printer','A.gb'),rom(real,'printer','B.gb')])
def test_gift(real):
    s=real.Session('pikachu',[rom(real,'light','One.gbc','gbc')],item=3); b=s.boys[0]['s']; until(s,lambda:b.frame>20); b.use+=1; until(s,lambda:b.swipes==1 and b.frame>90); s.swap(item=1); assert s.stop() is None and (real.t.SAVES/'gbc/One.srm').read_bytes()[0]>50
def test_photo(real):
    s=real.Session('camera',[rom(real,'photo','Game Boy Camera (USA).gb')],picture=bytes(x*2 for _ in range(112) for x in range(128))); b=s.boys[0]['s']; until(s,lambda:b.frame>5); b.buttons=real.A; f=b.frame; until(s,lambda:b.frame>f+6); assert s.stop() is None
    d=(real.t.SAVES/'gb/Game Boy Camera (USA).srm').read_bytes(); row=camera._photo(d[0x100:0xF00])[56*128:57*128]; assert len(d)==0x20000 and row[2]==0 and row[-1]==255 and list(row)==sorted(row)
def test_app_is_gone(real):
    s=real.Session('printer',[rom(real,'printer','P.gb')]); until(s,lambda:s.pictures and s.boys[0]['s'].frame>5); p=s.boys[0]['process']; p.terminate(); assert p.wait(5)==0 and (real.RUN/'0/game.sav').read_bytes()[0]==0x42; assert s.stop() is None and (real.t.SAVES/'gb/P.srm').read_bytes()[0]==0x42
def test_clock(g):
    now=1_800_000_000; base=now-(3*86400+4*3600+5*60+6); old=b's'*0x8000; full=g.with_clock(old,0x8000,struct.pack('<Q',base),now); assert len(full)==0x8030 and struct.unpack('<5I',full[0x8000:0x8014])==(6,5,4,3,0)
    data,rtc=g.split_clock(b'n'*0x8000+full[0x8000:],0x8000,old,struct.pack('<Q',base)); assert data==b'n'*0x8000 and struct.unpack('<Q',rtc)[0]==base
    tail=old+b't'*48; assert g.with_clock(tail,0x8000,b'',now)==tail and g.split_clock(full,0x8000,tail,b'')==(full,None); assert g.with_clock(old,0x8000,b'',now)==old and g.with_clock(old,0x8000,b'\xff'*8,now)==old
    long=g.with_clock(old,0x8000,struct.pack('<Q',now-300*86400),now); assert struct.unpack('<5I',long[0x8000:0x8014])[3:]==(44,1) and struct.unpack('<Q',g.split_clock(long,0x8000,old,b'')[1])[0]==now-300*86400
def test_barcodes(g):
    assert hashlib.sha1(g.swipe('4983164730678')).hexdigest()=='644644634589adf7761fb29256bcc8706312807a' and g.full_number('4 902370-501445')=='4902370501445' and g.full_number('012345678905')=='0012345678905'
    for bad in ('','123','12345678901234','49A2370501445'):
        with pytest.raises(g.tpak.PakError): g.full_number(bad)
    for key,cards in g.CARDS.items():
        for _,n in cards: assert len(n)==13 and n.isdigit()
    assert g.cards_for('barcodeboy',{'key':'x battle space jp'}) and not g.cards_for('barcodeboy',{'key':'tetris'}) and len(g.CHOICES['full'])==70
def test_long_prints(g):
    class S: pass
    s=g.Session.__new__(g.Session); s.paper,s.pictures,s.games={},[],[('/x/Pokemon - Yellow (USA).gb','gb')]; piece=lambda b,a,v:b'TPRT'+bytes([b,a,64,1])+bytes([v])*2560
    s.printed(0,piece(1,0,1)); s.printed(0,piece(0,0,2)); assert not s.pictures; s.printed(0,piece(0,3,3)); assert len(s.pictures)==1 and len(s.pictures[0][1])==7680; s.printed(0,piece(1,3,0)); assert len(s.pictures)==2 and s.pictures[0][0]!=s.pictures[1][0]
def test_sonar(g): b=g.sonar_picture(bytes(range(160))*96); assert b[:2]==b'BM' and len(b)==54+160*96*3 and set(b[54:])<={0,0x60,0xC0,0xFF}
def test_which_games(g):
    k=lambda *n:{'key':g.tpak.norm(' '.join(n))}
    for key,name in (('printer','POKEMON YELLOW'),('printer',"Legend of Zelda, The - Link's Awakening DX (USA)"),('mystery','Super Mario Bros. Deluxe (USA)'),('pikachu','PM_CRYSTAL Pokemon - Crystal Version'),('tilt',"Kirby Tilt 'n' Tumble (USA)"),('four','F-1 Race (World)'),
                     ('four','Wave Race (USA, Europe)'),('pad','Dance Dance Revolution GB (Japan)'),('bardigun','Barcode Taisen Bardigun (Japan)'),('barcodeboy','Battle Space (Japan)'),('turbo','RPG Tsukuru GB (Japan)'),('sonar','Gyogun Tanchiki - Pocket Sonar (Japan)'),('camera','Game Boy Camera (USA)')): assert g.fits(key,k(name)),(key,name)
    assert not g.fits('printer',k('Tetris (World)')) and not g.fits('pikachu',k('Pokemon - Gold Version'))
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_screens(real,size,monkeypatch):
    t=real.t; r=rom(real,'printer','Zelda Printer.gb'); rom(real,'four','F-1 Race.gb'); a=screen(t,monkeypatch,size); app=sys.modules['app']; a.dialog=None
    go(a,'alt'); label(a,'Help'); a.draw(); n=len(a.pages[-1]['items'])
    for _ in range(n): go(a,'down'); a.draw()
    go(a,'back'); label(a,'Accessories'); label(a,'Game Boy accessories'); a.draw(); label(a,'Barcode Taisen reader'); assert 'game for this' in a.dialog['text']; a.dialog=None; label(a,'4-player adapter'); label(a,'F-1 Race'); label(a,'2 players'); wait(a); assert a.game_on and a.playing() and len(a.game_on['session'].boys)==2; app.play(a,None,[]); a.game_menu(); a.draw(); assert not a.playing(); a.act('ok'); assert a.playing(); app.play(a,None,[]); a.game_menu(); a.act('right'); a.act('ok'); wait(a); assert not a.game_on
    a.pages=a.pages[:-2]; label(a,'Game Boy Printer'); label(a,'Zelda Printer'); wait(a); end=time.time()+10
    while time.time()<end and not (a.game_on and a.game_on['paper']): app.play(a,None,[]); time.sleep(.01)
    assert a.game_on['paper']; a.draw(); a.end_game(); wait(a); assert 'printout' in a.toast and not a.game_on
def test_buttons(real,monkeypatch):
    r=rom(real,'printer','P.gb'); a=screen(real.t,monkeypatch,(1280,720)); app=sys.modules['app']; a.dialog=None
    class Pads:
        now=[(set(),[0,0,0,0],None)]
        def hold(self): return self.now
    p=Pads(); a.start_gadget('pad',[r]); wait(a); b=a.game_on['session'].boys[0]['s']; p.now=[({'ok'},[0]*4,None)]; app.play(a,p,[]); assert b.buttons==0; p.now=[(set(),[0]*4,None)]; app.play(a,p,[])
    p.now=[({'ok','alt'},[0]*4,None)]; app.play(a,p,[]); assert b.buttons==real.LEFT|real.RIGHT; use=b.use; p.now=[({'l1'},[0]*4,None)]; app.play(a,p,[]); app.play(a,p,[]); assert b.use==use+1
    a.game_on['key']='printer'; p.now=[({'ok'},[-1,0,0,0],None)]; app.play(a,p,[]); assert b.buttons==real.A|real.LEFT; p.now=[({'japan','guide'},[0]*4,None)]; app.play(a,p,[]); assert a.dialog and not a.playing(); a.dialog=None; a.end_game(); wait(a)
def test_report_a_test(g,monkeypatch):
    import report; a=screen(g.t,monkeypatch,(640,480)); wait(a); a.dialog=None; go(a,'report'); a.draw(); go(a,'japan'); a.draw(); assert a.report['test'] and a.report['items'] is report.UNTESTED; go(a,'ok'); assert 'How did it go' in a.dialog['text']; go(a,'right','ok'); a.draw(); assert a.report['worked'] is False
    assert report.title('Link cable',False)=='Test: Link cable does not work right' and report.title('Link cable',True)=='Test: Link cable works' and report.title('X')=='X'; go(a,'back','japan','ok'); assert a.report['step']=='write' and a.report['worked'] is None
@pytest.fixture
def menu(t,monkeypatch):
    """EmulationStation's own way to change a game: see HttpServerThread.cpp there."""
    import threading,http.server; got={'pictures':{},'has':set()}
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def answer(self,code,body=b''): self.send_response(code); self.end_headers(); self.wfile.write(body)
        def do_GET(self): i=self.path.split('/')[4]; g=got['ids'].get(i); self.answer(200,json.dumps({'path':g,**({'cartridge':'/x'} if g in got['has'] else {})}).encode()) if g else self.answer(404)
        def do_POST(self): p=self.path.split('/'); b=self.rfile.read(int(self.headers['Content-Length'])); assert p[1]=='systems' and p[5:]==['media','cartridge'] and self.headers['Content-Type']=='image/png'; got['pictures'][got['ids'][p[4]]]=b; got['has'].add(got['ids'][p[4]]); self.answer(200)
    s=http.server.HTTPServer(('127.0.0.1',0),H); threading.Thread(target=s.serve_forever,daemon=True).start(); monkeypatch.setattr(t,'MENU',f'http://127.0.0.1:{s.server_port}'); yield got; s.shutdown()
def test_pictures_in_the_game_list(t,menu,monkeypatch):
    red,cry=str(t.U/RED),str(t.U/CRY); menu['ids']={hashlib.md5(p.encode()).hexdigest():p for p in (red,cry)}; before={p:p.read_bytes() for p in t.ROMS.rglob('gamelist.xml')}
    for p in (red,cry): f=t.PICTURES/Path(p).parent.name/(Path(p).stem+'.png'); f.parent.mkdir(parents=True,exist_ok=True); f.write_bytes(b'\x89PNG'+p.encode())
    menu['has'].add(cry); a=screen(t,monkeypatch,(640,480)); a.dialog=None; go(a,'alt'); label(a,'Cartridge pictures'); a.draw(); go(a,'ok'); wait(a); assert menu['pictures']=={red:b'\x89PNG'+red.encode()} and 'got 1 picture.' in a.dialog['text'] and t.load_state()['menu_pictures']
    a.dialog=None; assert t.pictures_to_menu([red,cry,str(t.U/ST)])==0 and before=={p:p.read_bytes() for p in t.ROMS.rglob('gamelist.xml')}; monkeypatch.setattr(t,'MENU','http://127.0.0.1:9')
    with pytest.raises(t.PakError,match='answer'): t.pictures_to_menu([red])
def test_which_pictures_are_missing(t,monkeypatch):
    a=screen(t,monkeypatch,(640,480)); a.dialog=None; monkeypatch.setattr(t,'missing_pictures',lambda *x:[(str(t.U/RED),'USA'),(str(t.U/CRY),'USA')]); monkeypatch.setattr(t,'own_artwork',dict); monkeypatch.setattr(t,'fetch_picture',lambda p,r,own:p==str(t.U/CRY)); a.get_pictures(); wait(a); a.draw(); assert [i[0] for i in a.pages[-1]['items']]==[t.nice(RED)] and 'Got 1' in a.pages[-1]['note']
def add_on(t,name): import xml.etree.ElementTree as E; return E.parse(getattr(t.esmenu,name)).getroot()
def accessories(t): return {s.get('name'):[(c.get('name'),c.get('value')) for c in s.iter('choice')] for s in add_on(t,'FEATURES').iter('system')}
def test_option_in_the_menu(real,monkeypatch):
    t=real.t; rom(real,'printer','Zelda Printer.gb'); rom(real,'four','F-1 Race (World).gb'); t.offer_gadgets(); got=accessories(t); assert ('GAME BOY PRINTER','printer') in got['gb'] and ('4-PLAYER ADAPTER','four') in got['gb'] and not any(k=='tilt' for _,k in got['gb'])
    systems={s.findtext('name'):s for s in add_on(t,'SYSTEMS').iter('system')}; c=systems['gb'].findtext('command'); assert 'n64' not in systems and c.startswith("$(grep -q 'tpak_accessory' '") and '%ROM%' in c; assert systems['gb'].find('emulators') is None and t.load_state()['reload']
    before=t.esmenu.SYSTEMS.read_bytes(); t.insert(t.U/ST,t.U/RED,'gb'); assert 'n64' in [s.findtext('name') for s in add_on(t,'SYSTEMS').iter('system')] and accessories(t)==got; t.eject(str(t.U/ST)); assert t.esmenu.SYSTEMS.read_bytes()==before
    for p in ('Zelda Printer.gb','F-1 Race (World).gb'): (t.ROMS/'gb'/p).unlink()
    monkeypatch.setattr(real,'fits',lambda k,x:False); t.offer_gadgets(); assert not t.esmenu.SYSTEMS.exists()
def test_the_start_command(real):
    import subprocess; t=real.t; r,_=rom(real,'printer','Zelda Printer.gb'); t.offer_gadgets(); c=next(s.findtext('command') for s in add_on(t,'SYSTEMS').iter('system') if s.findtext('name')=='gb'); prefix=c[:c.index(') ')+1]; run=lambda: subprocess.run(['bash','-c',f'echo {prefix}'],capture_output=True,text=True).stdout.strip()
    assert run()==''; t.conf_edit({'gb["Zelda Printer.gb"].tpak_accessory':'printer'}); assert run().endswith('tpak.py launch')==Path(t.__file__).exists()
def test_which_accessory(real):
    t=real.t; r,_=rom(real,'printer','Zelda = Printer #1.gb'); f1,_=rom(real,'four','F-1 Race (World).gb'); go_=lambda p,s='gb':t.gadget_for(['emulatorlauncher','-system',s,'-rom',p,'-systemname','x']); assert go_(r) is None
    t.conf_edit({'gb["Zelda  Printer 1.gb"].tpak_accessory':'printer'}); assert go_(r)==('printer','gb',r) and go_(f1) is None and go_(r,'n64') is None; t.conf_edit({'gb["Zelda  Printer 1.gb"].tpak_accessory':'nonsense'}); assert go_(r) is None
    t.conf_edit({'gb["Zelda  Printer 1.gb"].tpak_accessory':'auto','gb.tpak_accessory':'four'}); assert go_(r) is None and go_(f1)==('four','gb',f1); t.eject_all(); assert go_(f1) is None and b'tpak_accessory' not in t.CONF.read_bytes()
def test_from_the_menu(real,tmp_path):
    import signal,subprocess; t=real.t; r,_=rom(real,'printer','Zelda Printer.gb'); t.conf_edit({'gb["Zelda Printer.gb"].tpak_accessory':'printer'}); usual=tmp_path/'usual'; e=tmp_path/'emulatorlauncher'; e.write_text(f'#!/bin/sh\ntouch {usual}\n'); e.chmod(0o755)
    env={**os.environ,'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy','TPAK_RUN':str(tmp_path/'run'),'TPAK_WINDOW':'640x480'}; start=lambda **k: subprocess.Popen([sys.executable,t.__file__,'launch',str(e),'-system','gb','-rom',r],env={**env,**k},start_new_session=True)
    p=start(); end=time.time()+25
    while time.time()<end and not list(t.PHOTOS.glob('Zelda Printer print*')): time.sleep(.1)
    assert list(t.PHOTOS.glob('Zelda Printer print*')) and p.poll() is None; os.kill(int(subprocess.run(['pgrep','-f',f'app.py --play printer gb {r}'],capture_output=True,text=True).stdout.split()[0]),signal.SIGTERM); assert p.wait(25)==0 and not usual.exists() and (t.SAVES/'gb/Zelda Printer.srm').read_bytes()[0]==0x42
    p=start(SDL_VIDEODRIVER='broken'); assert p.wait(25)==0 and usual.exists()                 # no window: the game opens as usual
    usual.unlink(); t.conf_edit({'gb["Zelda Printer.gb"].tpak_accessory':None}); assert start().wait(25)==0 and usual.exists()
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_only_that_game(real,size,monkeypatch):
    t=real.t; a=rom(real,'light','Pokemon - Gold Version (X).gbc','gbc')[0]; b=rom(real,'light','Pokemon - Silver Version (X).gbc','gbc')[0]; screen(t,monkeypatch,size); import pygame; app=sys.modules['app']; w=app.App(pygame.display.set_mode(size),('mystery','gbc',a)); wait(w); w.draw(); assert w.pages[-1]['title']=="Player 2's Game"; names=[i[0] for i in w.pages[-1]['items']]; assert 'Pokemon - Silver Version (X)' in names or 'Pokemon - Silver Version' in names
    w.act('back'); assert not w.pages and not w.game_on; w.draw(); w.play_one(); w.pages[-1]['sel']=next(i for i,n in enumerate(names) if 'Silver' in n and 'X' in n or n=='Pokemon - Silver Version'); w.act('ok'); wait(w); assert w.game_on; w.end_game(); wait(w); w.draw(); assert not w.pages and not w.game_on
