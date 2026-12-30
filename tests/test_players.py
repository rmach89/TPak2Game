import json,os,re,subprocess,sys,importlib,shutil
from pathlib import Path
import pytest
from junk import junk
from test_pak import LOADERS,t,ST,RED,RS,BLUE,CORE,SRC,play,conf
from make_library_gb import gb
E2='roms/n64/Perfect Dark (USA) (Rev 1).zip'
def save(name,n):
    d=bytearray(junk()); d[0x2598:0x25A3]=bytes(0x80+ord(c)-65 for c in name).ljust(11,b'\x50'); d[0x2F2C]=n; d[0x3523]=~sum(d[0x2598:0x3523])&255; return bytes(d)
LAUNCHER='''#!/usr/bin/env python3
# as Batocera's: hooks around the game, settings written after gameStart, then the emulator
import sys,os,subprocess,configparser
a=sys.argv; g=lambda k:a[a.index(k)+1]; rom=g('-rom'); emu,core=g('-emulator'),g('-core'); H=[sys.executable,os.environ['T_APP'],'hook']
open(os.environ['T_LOG'],'a').write(repr(a[1:])+'\\n')
if not os.environ.get('T_NOHOOK'): subprocess.run([*H,'gameStart','n64',emu,core,rom],check=True)
r=0
if emu=='mupen64plus':
    d=os.environ['TPAK_USERDATA']+'/system/configs/mupen64'; os.makedirs(d,exist_ok=True); p=d+'/mupen64plus.cfg'
    c=configparser.ConfigParser(interpolation=None); c.optionxform=str; c.read(p)
    c.read_dict({'Core':{'SaveSRAMPath':'/real/saves','R4300Emulator':'2'},'Input-SDL-Control1':{'plugged':'True','plugin':'2','device':'0'},'Input-SDL-Control2':{'plugged':'False'}}); c.write(open(p,'w'))
    r=subprocess.run([os.environ['TPAK_BIN']+'/mupen64plus','--corelib','/usr/lib/c.so','--gfx','x','--configdir',d,'--datadir',d,rom]).returncode
if not os.environ.get('T_NOHOOK'): subprocess.run([*H,'gameStop','n64',emu,core,rom],check=True)
sys.exit(r)
'''
EMULATOR='''#!/usr/bin/env python3
# writes to every cartridge and to the N64 save the way Mupen64Plus does: whole file, own size
import sys,re,json,os
from pathlib import Path
a=sys.argv; d=Path(a[a.index('--configdir')+1]); t=(d/'mupen64plus.cfg').read_text(encoding='latin-1'); v=lambda k:re.search(r'(?m)^'+re.escape(k)+' = "?(.*?)"?$',t)[1].encode('latin-1').decode()
seen={'cfg':t,'dir':str(d),'args':a[1:]}
for i in '1234':
    if v('GB-rom-'+i) and v('GB-ram-'+i):
        p=Path(v('GB-ram-'+i)); s=bytearray(p.read_bytes()[:0x8000]); seen[i]=[v('GB-rom-'+i),str(p),len(s)]
        if os.environ.get('T_BREAK')==i: s[0x2600]^=1                 # closed halfway through a save
        else: s[0]=int(i)
        p.write_bytes(s)
if '/real/saves' not in v('SaveSRAMPath'):
    f=Path(v('SaveSRAMPath')+Path(a[-1]).name+'.fla'); seen['fla']=f.exists() and f.read_bytes()[:4].hex(); f.write_bytes((b'NEW!'+(f.read_bytes() if f.exists() else b''))[:0x20000].ljust(0x20000,b'z'))
Path(os.environ['T_SEEN']).write_text(json.dumps(seen)); sys.exit(7)
'''
@pytest.fixture
def m(t,tmp_path,monkeypatch):
    b=tmp_path/'bin'; b.mkdir(); plug=tmp_path/'plug'; plug.mkdir(); (plug/'mupen64plus-video-glide64mk2.so').touch()
    for name,text in (('mupen64plus',EMULATOR),('emulatorlauncher',LAUNCHER)): (b/name).write_text(text); (b/name).chmod(0o755)
    for k,v in dict(TPAK_BIN=b,TPAK_PLUGINS=plug,TPAK_RUN=tmp_path/'run',T_APP=t.HOME/'tpak.py',T_LOG=tmp_path/'log',T_SEEN=tmp_path/'seen',PATH=f"{b}:{os.environ['PATH']}").items(): monkeypatch.setenv(k,str(v))
    shutil.copytree(SRC,t.HOME,dirs_exist_ok=True); sys.path.insert(0,str(t.HOME)); sys.modules.pop('tpak'); 
    import tpak
    tpak.U=t.U; tpak.tmp=tmp_path; tpak.want=t.want
    if t.want=='copy': pass
    tpak.log=lambda m,f=tpak.log:(print(m),f(m))
    yield tpak
    sys.path.remove(str(t.HOME)); sys.modules.pop('tpak',None)
def setup(t,n=3):
    U=t.U; names=['Rick','Page','Zach','Ann'][:n]; carts=[]
    for i,w in enumerate(names):
        p=U/f'roms/gb/Pokemon Blue ({w}).gb'; p.write_bytes(gb('POKEMON BLUE',0x13,3)); (U/f'saves/gb/Pokemon Blue ({w}).srm').write_bytes(save(w.upper(),i)); carts.append(p)
    t.insert(U/ST,carts[0],'gb',[str(c) for c in carts])
    for i,c in enumerate(carts[1:],2): t.set_player(U/ST,i,c,'gb')
    return carts
def start(t,rom=ST,extra='',**env):
    cmd=(t.esmenu.SYSTEMS.exists() and next((c.get('command') for c in t.ET.parse(t.esmenu.SYSTEMS).getroot().iter('core') if c.text==t.esmenu.core_name(t.U/rom)),None))
    cmd=cmd.replace('%CONTROLLERSCONFIG%','').replace('%SYSTEM%','n64').replace('%GAMEINFOXML%','').replace('%SYSTEMNAME%','"N 64"').replace('%ROM%',re.sub(r'([^\w/.-])',r'\\\1',str(t.U/rom)))+extra
    (t.tmp/'log').unlink(missing_ok=True); (t.tmp/'seen').unlink(missing_ok=True)
    r=subprocess.run(['sh','-c',cmd],env={**os.environ,**env},capture_output=True,text=True); print(r.stdout,r.stderr)
    log=(t.tmp/'log').read_text().splitlines(); assert len(log)==1
    return r.returncode,eval(log[0]),json.loads((t.tmp/'seen').read_text()) if (t.tmp/'seen').exists() else None
S=lambda t,w:t.U/f'saves/gb/Pokemon Blue ({w}).srm'
def link(t): return t.load_state()['links'][str(t.U/ST)]
def test_names(t):
    L=t.label; assert [L(x) for x in ('Pokemon Blue (Rick).gb','Pokemon - Blue Version (USA, Europe) (SGB Enhanced) (Page).gb','Pokemon Blue (UE) [S][!].gb','X (Japan) (En,Fr) (Rev 1).gb','X (V1.0) (M3).gbc')]==['Pokemon Blue (Rick)','Pokemon - Blue Version (Page)','Pokemon Blue','X','X']
    p=t.U/'roms/gb/Pokemon - Red Version (USA, Europe) (Rick).gb'; assert t.find_art({('gb','Pokemon - Red Version (USA, Europe)'):'art'},p)=='art'
@pytest.mark.parametrize('hooks',[True,False])
def test_four_players(m,hooks):
    t=m; U=t.U; carts=setup(t,4); real=(t.BIN).read_text(); S(t,'Page').write_bytes(S(t,'Page').read_bytes()+b'CLOCK'); before={w:S(t,w).read_bytes() for w in ('Rick','Page','Zach','Ann')}
    srm=t.n64_save(U/ST); old=bytearray(os.urandom(0x48800)); old[0x28800:0x28804]=b'\1\2\3\4'; srm.write_bytes(old); auto=U/'saves/n64/Pokemon Stadium (USA).state.auto'; auto.write_bytes(b'x')
    code,args,seen=start(t,extra=f' -state_slot 0 -state_file "{auto}"',**({} if hooks else {'T_NOHOOK':'1'}))
    assert code==7 and args[-4:]==['-emulator','mupen64plus','-core','glide64mk2'] and args.count('-emulator')==1 and '-state_file' not in args and 'N 64' in args and str(U/ST) in args
    assert [seen[str(i)][:2] for i in range(1,5)]==[[str(c),str(S(t,w))] for c,w in zip(carts,before)]
    assert re.findall(r'plugin = (\d)',seen['cfg'])==['4']*4 and 'R4300Emulator = 1' in seen['cfg'] and seen['fla']=='01020304' and seen['args'][-1]==str(U/ST)
    for i,(w,b) in enumerate(before.items(),1): assert S(t,w).read_bytes()==bytes([i])+b[1:]                  # each one's own, clock kept
    new=srm.read_bytes(); assert new[:0x28800]==old[:0x28800] and new[0x28800:0x28804]==b'NEW!' and new[0x28804:]==old[0x28800:-4] and not auto.exists()
    c=(U/'system/configs/mupen64/mupen64plus.cfg').read_text(); assert 'player' not in c and 'GB-rom' not in c and 'plugin = 4' not in c and 'R4300Emulator = 2' in c
    assert t.BIN.read_text()==real and not t.REAL_BIN.exists() and 'playing' not in link(t) and t.status(str(U/ST),link(t))[1].startswith('Everyone')
    if hooks: assert not link(t)['wrong_core']
    t.menu_on(True); assert t.status(str(U/ST),link(t))==(True,t.status(str(U/ST),link(t))[1])
    if t.want=='symlink': assert Path(str(U/ST)+'.sav').read_bytes()==S(t,'Rick').read_bytes()
def test_one_player_as_before(m):
    t=m; setup(t,1); code,args,seen=start(t); assert args[-4:]==['-emulator','libretro','-core','mupen64plus-next'] and seen is None and code==0 and not t.N64_SAVES.exists()
    t.insert(t.U/'roms/n64/Mario Golf (USA).v64',t.U/'roms/gbc/Mario Golf (USA).gbc','gbc'); assert 'launch' in (t.esmenu.SYSTEMS).read_text()
def test_state_from_one_player(m):
    t=m; setup(t,2); code,args,seen=start(t,extra=' -state_file /x/y.state1'); assert '-state_file' in args and 'libretro' in args and seen is None
def test_menu_choices(m):
    t=m; U=t.U; c=setup(t,3); k=lambda n:t.cart_key(U/ST,n); I=t.esmenu.cart_id
    t.conf_edit({k(3):'none'}); _,a,seen=start(t); assert '2' in seen and '3' not in seen and 'mupen64plus' in a
    t.conf_edit({k(3):None,k(2):I(c[2]),k(1):I(c[1])}); _,a,seen=start(t); assert seen['1'][0]==str(c[1]) and seen['2'][0]==str(c[2]) and '3' not in seen
    t.conf_edit({k(2):I(c[1])}); _,a,seen=start(t); assert seen is None and 'libretro' in a and 'same one' in link(t)['players_note']  # twice the same: only player 1
    t.conf_edit({k(2):'none'}); _,a,seen=start(t); assert seen is None and 'players_note' not in link(t)
def test_own_copies_and_out(m):
    t=m; U=t.U; c=setup(t,2)
    with pytest.raises(t.PakError,match='Player 1 has'): t.set_player(U/ST,2,c[0],'gb')
    with pytest.raises(t.PakError,match='Player 2 has'): t.insert(U/ST,c[1],'gb')
    t.insert(U/ST,U/RED,'gb'); assert list(t.carts_in(link(t)))==[1,2]
    t.set_player(U/ST,2,None,None); assert list(t.carts_in(link(t)))==[1] and conf(t,'tpak_cartridge2') is None
    t.set_player(U/ST,4,c[1],'gb'); t.eject(str(U/ST)); assert b'tpak' not in t.CONF.read_bytes() and not t.load_state()['links']
def test_eject_each_player(m):
    t=m; U=t.U; c=setup(t,4); g=str(U/ST); P=lambda:list(t.carts_in(link(t))); saves={w:S(t,w).read_bytes() for w in ('Rick','Page','Zach','Ann')}
    t.eject_player(g,4); assert P()==[1,2,3] and conf(t,'tpak_cartridge4') is None
    t.eject_player(g,1); assert P()==[2,3]; _,a,seen=start(t); assert 'mupen64plus' in a and '1' not in seen and seen['2'][0]==str(c[1]) and S(t,'Rick').read_bytes()==saves['Rick']
    assert re.findall(r'plugin = (\d)',seen['cfg'])[:2]==['2','4']
    t.eject_player(g,3); assert P()==[2]; _,a,seen=start(t); assert 'mupen64plus' in a and '2' in seen and '1' not in seen                # player 2 alone
    t.insert(g,c[0],'gb'); assert P()==[1,2]; t.eject_player(g,1); t.insert(g,c[3],'gb'); assert P()==[1,2] and link(t)['gb']==str(c[3])
    t.eject_player(g,1); t.eject_player(g,1); assert P()==[2]; t.eject_player(g,2); assert not t.load_state()['links'] and b'tpak' not in t.CONF.read_bytes()
    assert S(t,'Ann').read_bytes()==saves['Ann']
def test_player_one_out_and_menu(m):
    t=m; c=setup(t,2); t.eject_player(str(t.U/ST),1); t.conf_edit({t.cart_key(t.U/ST,2):'none'}); _,a,seen=start(t); assert 'libretro' in a and list(t.carts_in(link(t)))==[1]
def test_half_written_and_missing(m):
    t=m; c=setup(t,3); good=S(t,'Page').read_bytes(); start(t,T_BREAK='2'); assert S(t,'Page').read_bytes()==good and S(t,'Zach').read_bytes()[0]==3
    c[1].unlink(); _,a,seen=start(t); assert '2' not in seen and '3' in seen and 'Player 2' in link(t)['players_note']
def test_power_cut(m,monkeypatch):
    t=m; U=t.U; setup(t,2); srm=t.n64_save(U/ST); srm.write_bytes(bytes(0x48800)); s=t.load_state(); l=s['links'][str(U/ST)]; t.get_ready(l); l['playing']={'n64':t.hand_over_save(U/ST),'players':[1,2]}; t.save_state(s)
    (t.save_folder(U/ST)/(Path(ST).name+'.fla')).write_bytes(b'q'*0x20000); t.helper_on(); t.helper_on(); t.sync_all()
    assert srm.read_bytes()[0x28800:]==b'q'*0x20000 and not t.REAL_BIN.exists() and 'playing' not in link(t)
    s=t.load_state(); l=s['links'][str(U/ST)]; t.get_ready(l); l['playing']={'n64':t.hand_over_save(U/ST),'players':[1,2]}; t.save_state(s)
    (t.save_folder(U/ST)/(Path(ST).name+'.fla')).write_bytes(b'r'*0x20000); srm.write_bytes(b'n'*0x48800); t.sync_all(); assert srm.read_bytes()==b'n'*0x48800   # played since: kept
def test_odd_n64_save_and_no_save(m):
    t=m; U=t.U; setup(t,2); srm=t.n64_save(U/ST); srm.write_bytes(b'#RZIPv'); _,a,seen=start(t); assert seen is None and 'libretro' in a and srm.read_bytes()==b'#RZIPv' and 'Only player 1' in link(t)['players_note']
    srm.unlink(); start(t); assert srm.stat().st_size==0x48800 and srm.read_bytes()[0x28800:0x28804]==b'NEW!'
def test_app_gone_or_broken(m):
    t=m; setup(t,2); (t.STATE).write_text('{'); _,a,seen=start(t); assert 'libretro' in a
    (t.HOME/'tpak.py').rename(t.HOME/'x'); r=subprocess.run(['sh','-c',"$(ls '%s' >/dev/null 2>&1 && echo python3 '%s' launch) echo hi"%((t.HOME/'tpak.py',)*2)],capture_output=True,text=True); assert r.stdout=='hi\n'
def test_helper_passes_other_games_on(m):
    t=m; setup(t,2); t.helper_on(); other=t.U/'x.z64'; d=t.tmp/'c'; d.mkdir(); (d/'mupen64plus.cfg').write_text('SaveSRAMPath = "/real/saves"\n'+''.join(f'GB-rom-{i} = ""\n' for i in range(1,5)))
    subprocess.run([str(t.BIN),'--configdir',str(d),str(other)]); assert json.loads((t.tmp/'seen').read_text())['dir']==str(d); t.helper_off()
def test_only_games_that_can(m):
    t=m; U=t.U; assert t.several_players(U/ST) and not t.several_players(U/'roms/n64/Super Something 64 (USA).z64'); t.VIDEO.unlink(); assert not t.several_players(U/ST)
@pytest.mark.skipif(not LOADERS,reason='set TPAK_ES_LOADERS to run this')
@pytest.mark.parametrize('loader',LOADERS)
def test_emulationstation_reads_it(m,loader):
    t=m; setup(t,2); out=subprocess.run([loader,str(t.esmenu.USER),os.environ['TPAK_ES_SHARE']],capture_output=True,text=True).stdout.splitlines()
    f=[l.split('|') for l in out if l.startswith('FEATURE') and l.split('|')[2]==CORE]
    assert [x[3] for x in f][:4]==['tpak_cartridge','tpak_cartridge2','tpak_cartridge3','tpak_cartridge4']
    assert f[1][7:]==['NONE=none']+[f'Pokemon Blue ({w})='+t.esmenu.cart_id(t.U/f'roms/gb/Pokemon Blue ({w}).gb') for w in ('Page','Rick')]
    cmd=next(l for l in out if l.startswith('CORE') and CORE in l); assert f"$(ls '{t.HOME}/tpak.py' >/dev/null 2>&1 && echo python3 '{t.HOME}/tpak.py' launch) emulatorlauncher" in cmd
def test_pad_buttons_from_batocera(t,tmp_path,monkeypatch):
    monkeypatch.setenv('SDL_VIDEODRIVER','dummy'); import app,pygame
    from types import SimpleNamespace as O
    f=tmp_path/'es_input.cfg'; f.write_text('<inputList><inputConfig type="keyboard" deviceName="Keyboard" deviceGUID="-1"/><inputConfig type="joystick" deviceName="X" deviceGUID="050000005e0400008e02000000000000">'+''.join(f'<input name="{n}" type="button" id="{i}" value="1"/>' for n,i in dict(b=0,a=1,x=4,y=3,select=10,start=11,pageup=6).items())+'<input name="up" type="hat" id="0" value="1"/><input name="left" type="hat" id="0" value="8"/><input name="l2" type="axis" id="5" value="1"/></inputConfig></inputList>')
    monkeypatch.setattr(app.Pads,'FILES',(str(tmp_path/'none'),str(f))); m=app.Pads.batocera_map('0500abcd5e0400008e02000000000000')
    assert m[('button',4)]=='eject' and m[('button',3)]=='alt' and m[('hat',8)]=='left' and app.Pads.batocera_map('0300'+'0'*28) is None
    p=app.Pads.__new__(app.Pads); p.open={7:(None,False)}; p.maps={7:m}; p.held=None; p.axes={}; J=pygame
    assert p.handle(O(type=J.JOYBUTTONDOWN,button=4,instance_id=7))=='eject' and p.handle(O(type=J.JOYBUTTONDOWN,button=0,instance_id=7))=='back' and p.handle(O(type=J.JOYBUTTONDOWN,button=2,instance_id=7)) is None
    assert p.handle(O(type=J.JOYHATMOTION,value=(0,1),instance_id=7))=='up' and p.held=='up' and p.handle(O(type=J.JOYHATMOTION,value=(0,0),instance_id=7)) is None and not p.held
    p.maps={}; assert p.handle(O(type=J.JOYBUTTONDOWN,button=3,instance_id=7))=='eject'
def test_menu_names_fit(t,tmp_path):
    S=t.short_name; assert S('Pokemon - Yellow Version - Special Pikachu Edition (USA, Europe) (CGB+SGB Enhanced).gb')=='Pokemon Yellow'
    assert S('Pokemon - Yellow Version - Special Pikachu Edition (USA) (Rick).gb')=='Pokemon Yellow (Rick)' and S('Pokemon Blue (Zach).gb')=='Pokemon Blue (Zach)' and S('Mario Golf (USA).gbc')=='Mario Golf'
    assert S('Pokemon Trading Card Game 2 - The Invasion of Team GR (Japan).gbc')=='Pokemon Trading Card Game 2'
    for x in ('Some Extremely Long Game Name Without Any Subtitle At All (USA) (Rick).gb','A'*90+'.gb'): assert len(S(x))<=32
    c=[tmp_path/x for x in ('Pokemon - Yellow Version - Special Pikachu Edition (USA).gb','Pokemon - Yellow Version - Special Pikachu Edition (Europe).gb','Pokemon - Red Version (USA).gb','Pokemon Red (Page).gb')]
    for x in c: x.touch()
    n=[a for a,_ in t.loaded_carts({'loaded':[str(x) for x in c],'gb':''})]; assert len(set(n))==4 and 'Pokemon Red' in n and 'Pokemon Red (Page)' in n
@pytest.fixture
def e(m,monkeypatch):
    monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); m.engine_loads.cache_clear(); m.ENGINE_VIDEO.touch(); return m
def test_stadium_alone_uses_the_engine(e):
    t=e; U=t.U; setup(t,1); t.menu_on(True); assert t.tower(U/ST)=='on'; b=S(t,'Rick').read_bytes(); srm=t.n64_save(U/ST); srm.write_bytes(bytes(0x48800))
    (U/'system/configs/mupen64').mkdir(parents=True,exist_ok=True); (U/'system/configs/mupen64/InputAutoCfg.ini').write_text('pads')
    code,a,seen=start(t); A=seen['args']; g=lambda k:A[A.index(k)+1]
    assert a[-4:]==['-emulator','mupen64plus','-core','gliden64'] and list(k for k in seen if k in '1234')==['1'] and code==7
    assert g('--rsp')==str(t.ENGINE_RSP) and g('--corelib')==str(t.ENGINE) and g('--gfx')==str(t.ENGINE_VIDEO) and g('--configdir')==g('--datadir')==str(t.RUN)
    assert (t.RUN/'InputAutoCfg.ini').read_text()=='pads' and (t.RUN/'mupen64plus.ini').read_bytes()==t.ENGINE_GAMES.read_bytes() and 'DisplayListToGraphicsPlugin = True' in seen['cfg']
    assert re.findall(r'plugin = (\d)',seen['cfg'])[0]=='4' and S(t,'Rick').read_bytes()==b'\1'+b[1:] and srm.read_bytes()[0x28800:0x28804]==b'NEW!' and not t.REAL_BIN.exists() and not link(t)['wrong_core']
    assert t.status(str(U/ST),link(t))==(True,'One save, shared by both games.' if t.want=='symlink' else t.status(str(U/ST),link(t))[1])
def test_four_on_the_engine(e):
    t=e; setup(t,4); _,a,seen=start(t); assert all(k in seen for k in '1234') and 'gliden64' in a and '--rsp' in seen['args']
def test_tower_off(e):
    t=e; U=t.U; setup(t,1); t.menu_on(True); f=t.esmenu.FEATURES.read_text(); assert 'GB TOWER' in f and 'value="tpak_tower"' in f
    t.conf_edit({t.tower_key(U/ST):'off'}); assert t.tower(U/ST)=='off'; _,a,seen=start(t); assert 'libretro' in a and seen is None
    c=t.U/'roms/gb/Pokemon Blue (Zoe).gb'; c.write_bytes(gb('POKEMON BLUE',0x13,3)); t.set_player(U/ST,2,c,'gb'); _,a,seen=start(t); assert 'glide64mk2' in a and '--rsp' not in seen['args'] and '2' in seen
    t.eject(str(U/ST)); assert b'tpak' not in t.CONF.read_bytes()
def test_engine_only_where_it_can(e,monkeypatch):
    t=e; U=t.U; setup(t,1); assert t.has_tower(U/ST) and t.has_tower(U/'roms/n64/Pokemon Stadium 2 (USA).n64') and not t.has_tower(U/'roms/n64/Mario Golf (USA).v64')
    _,a,seen=start(t,TPAK_ENGINE_LOADS='no'); assert 'libretro' in a and seen is None                                  # too old a Batocera: as before
    t.n64_save(U/ST).write_bytes(b'#RZIPv'); _,a,seen=start(t); assert seen is None and 'RetroArch, without GB Tower' in link(t)['players_note']
    monkeypatch.delenv('TPAK_ENGINE_LOADS'); t.engine_loads.cache_clear(); (t.HOME/'engine-core.so').write_bytes(b'broken'); assert not t.engine_loads(); t.engine_loads.cache_clear()
def test_engine_with_state_from_retroarch(e):
    t=e; setup(t,1); _,a,seen=start(t,extra=' -state_file /x/y.state1'); assert 'libretro' in a and '-state_file' in a and seen is None
def test_hardcore_goes_to_retroarch(e):
    t=e; U=t.U; setup(t,1); t.menu_on(True); assert t.tower(U/ST)=='on' and 'value="on"' in t.esmenu.FEATURES.read_text()
    t.conf_edit({'global.retroachievements':'1','global.retroachievements.username':'r','global.retroachievements.token':'t'}); assert t.tower(U/ST)=='on'
    t.conf_edit({'global.retroachievements.hardcore':'1'}); assert t.tower(U/ST)=='hardcore'; _,a,seen=start(t); assert 'libretro' in a and seen is None
    t.conf_edit({t.tower_key(U/ST):'on'}); assert t.tower(U/ST)=='on'; t.conf_edit({t.tower_key(U/ST):None,'global.retroachievements':'0'}); assert t.tower(U/ST)=='on'
def test_any_menu_restart_will_do(m,monkeypatch):
    """Reported with Pokemon Stadium 2: the menu had been restarted, but not by the app, and GB Tower didn't work."""
    t=m; t.insert(t.U/ST,t.U/RED,'gb'); core=t.conf_keys(t.U/ST)['core']; assert t.conf_get(core)==t.esmenu.BASE; import xml.etree.ElementTree as E
    s=next(s for s in E.parse(t.esmenu.SYSTEMS).iter('system') if s.findtext('name')=='n64'); assert "tpak.py' launch) emulatorlauncher" in s.findtext('command') and '-core' not in s.findtext('command')
    start=['emulatorlauncher','-system','n64','-rom',str(t.U/ST)]; got,ours=t.own_entry(start); assert ours and got==[*start,'-emulator','libretro','-core',t.esmenu.BASE] and t.conf_get(core)==CORE and t.load_state()['restart']
    assert t.own_entry(start)[0]==got and t.own_entry(got)==(got,True)                     # until the menu starts again, and with the entry's own command
    other=['emulatorlauncher','-system','n64','-rom',str(t.U/'roms/n64/Super Something 64 (USA).z64')]; assert t.own_entry(other)==(other,True) and t.own_entry(['x','-system','gb','-rom','a'])[1]
    t.conf_edit({core:'parallel_n64'}); assert t.own_entry(start)==(start,False) and t.conf_get(core)=='parallel_n64'; t.conf_edit({core:None}); assert t.own_entry(start)==(start,False)
@pytest.mark.parametrize('n',[1,4])
def test_gb_tower_without_the_apps_restart(e,n):
    t=e; setup(t,n); core=t.conf_keys(t.U/ST)['core']; assert t.conf_get(core)==t.esmenu.BASE and t.status(str(t.U/ST),link(t))[0]
    plain=next(s.findtext('command') for s in t.ET.parse(t.esmenu.SYSTEMS).getroot().iter('system') if s.findtext('name')=='n64'); doc=t.ET.parse(t.esmenu.SYSTEMS)
    for c in doc.getroot().iter('core'):
        if c.text==CORE: c.set('command',plain)                  # what the menu uses while the game still has the normal entry
    keep=t.esmenu.SYSTEMS.read_bytes(); doc.write(t.esmenu.SYSTEMS); code,a,seen=start(t); assert a[-4:]==['-emulator','mupen64plus','-core','gliden64'] and '--rsp' in seen['args'] and sorted(k for k in seen if k in '1234')==[str(i) for i in range(1,n+1)] and code==7 and t.conf_get(core)==CORE and t.esmenu.SYSTEMS.read_bytes()==keep
