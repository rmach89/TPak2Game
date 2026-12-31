import os,sys,subprocess,importlib,time,shutil
from pathlib import Path
import pytest
from junk import junk
SRC=Path(__file__).parent.parent/'app'
WORKER=os.environ.get('TPAK_WORKER','')   # relay/worker.js from github.com/rmach89/ps5bato
@pytest.fixture(params=['symlink','copy'])
def t(tmp_path,monkeypatch,request):
    U=tmp_path/'userdata'; subprocess.run([sys.executable,str(Path(__file__).parent/'make_library.py'),str(U),str(tmp_path/'es')],check=True)
    L=tmp_path/'lib';L.mkdir();(L/'mupen64plus-next_libretro.so').touch()
    monkeypatch.setenv('TPAK_USERDATA',str(U));monkeypatch.setenv('TPAK_LIBRETRO',str(L));sys.path.insert(0,str(SRC))
    monkeypatch.setenv('TPAK_ES_SHARE',str(tmp_path/'es'))
    import esmenu;importlib.reload(esmenu);import tpak;importlib.reload(tpak);tpak.ES=tmp_path/'es';tpak.U=U;tpak.want=request.param
    if request.param=='copy':
        def no(*a,**k): raise PermissionError(1,'no symlinks')
        monkeypatch.setattr(tpak.os,'symlink',no)
    return tpak
ST='roms/n64/Pokemon Stadium (USA).z64';RED='roms/gb/Pokemon - Red Version (USA, Europe).gb';RS='saves/gb/Pokemon - Red Version (USA, Europe).srm'
def play(t,sysname,rom,save,data,core=None):
    core=core or ('mupen64plus-next' if sysname=='n64' else 'gambatte')
    t.hook('gameStart',sysname,'libretro',core,str(rom))
    before=Path(save).read_bytes()
    if data:   # same calls as the emulators: truncate + write through the name
        time.sleep(.01)
        with open(save,'wb') as f:f.write(data)
    t.hook('gameStop',sysname,'libretro',core,str(rom)); return before
def test_scan(t):
    n={g['name']+('' if g['rule'] else '!'):g for g in t.scan_n64()}
    assert len(n)==10 and 'Pokemon Stadium!' in n and n['Perfect Dark']['archive'] and n['Mario Golf']['rule']=='golf'
    gb=t.scan_gb(); f=lambda r,reg:sorted(x['name'] for x in gb if t.fits(r,x) and t.same_region(reg,x))
    assert f('gen1','USA')==['Pokemon - Blue Version','Pokemon - Red Version'] and f('gen1','Japan')==['Pocket Monsters - Midori']
    assert len(f('gen12','Europe'))==3 and len(f('gen12','USA'))==4 and len(f('golf','USA'))==1 and f('golf','Japan')==[]
def test_regions(t):
    g=t.scan_n64(); show=lambda r,x=False:{a['name'] for a in g if t.in_region(a,r,x)}
    assert show('USA')=={'Mario Golf','Perfect Dark','Pokemon Stadium','Pokemon Stadium 2'}
    assert show('Europe')=={'Mario Tennis'}
    jp={'Nushi Tsuri 64','Puyo Puyo~n Party','Pocket Monsters Stadium'}
    assert show('USA',True)==show('USA')|jp and show('Europe',True)=={'Mario Tennis'}|jp     # not Mario Golf 64
    assert show('Japan')==jp|{'Mario Golf 64'} and t.guess_region(g)=='USA'
    for name,want in {'X (USA, Europe)':{'USA','Europe'},'X (E) [!]':{'Europe'},'X (World)':{'USA','Europe'},'X (Rev 1)':set(),'X (Japan) (En)':{'Japan'}}.items(): assert t.tagged_regions(name+'.gb')==want
def test_guide_covers_every_rule(t):
    import guide
    rules={r[0] for r in guide.WEST+guide.JAPAN+guide.EXCLUSIVE}
    assert rules|{'camera','densha'}==set(t.N64_CRC.values()) and rules<=set(t.GB_RULES) and len(t.N64_CRC)==85
    assert len(guide.entries('USA',False))==6 and len(guide.entries('Europe',True))==18 and len(guide.entries('Japan',False))==16
    t.set_options(region='Europe'); t.insert(t.U/ST,t.U/RED,'gb'); assert t.load_state()['region']=='Europe'
def test_roundtrip(t):
    U=t.U; t.insert(U/ST,U/RED,'gb'); side=str(U/ST)+'.sav'; A,B,C=[junk() for _ in range(3)]
    assert t.load_state()['links'][str(U/ST)]['mode']==t.want
    orig=(U/RS).read_bytes()
    assert Path(side).read_bytes()==orig and Path(str(U/ST)+'.gb').read_bytes()==(U/RED).read_bytes()
    assert play(t,'gb',U/RED,U/RS,A)==orig
    assert play(t,'n64',U/ST,side,B)==A       # N64 sees GB progress
    assert play(t,'gb',U/RED,U/RS,C)==B       # GB sees N64 progress
    assert play(t,'n64',U/ST,side,None)==C
    baks=[p.read_bytes() for p in (t.BACKUPS).rglob('*.srm')]; assert orig in baks and A in baks and B in baks
    assert Path(side).is_symlink()==(t.want=='symlink')
def test_conf_undo(t):
    U=t.U; before=t.CONF.read_bytes(); t.insert(U/ST,U/RED,'gb'); c=t.CONF.read_bytes()
    k=b'n64["Pokemon Stadium (USA).z64"].'
    assert c.count(k+b'emulator=')==1 and k+b'emulator=libretro' in c and k+b'mupen64plus-pak1=transfer' in c and 'café'.encode('latin1') in c
    t.insert(U/ST,U/'roms/gb/Pokemon - Blue Version (USA, Europe).zip','gb')
    save=(U/RS).read_bytes(); t.eject(str(U/ST))
    assert sorted(t.CONF.read_bytes().split(b'\n'))==sorted(before.split(b'\n'))
    assert (U/RS).read_bytes()==save and not os.path.lexists(str(U/ST)+'.sav') and not os.path.lexists(str(U/ST)+'.gb')
def test_two_n64_one_gb(t):
    U=t.U; S2=U/'roms/n64/Pokemon Stadium 2 (USA).n64'; t.insert(U/ST,U/RED,'gb'); t.insert(S2,U/RED,'gb'); X=junk()
    play(t,'n64',U/ST,str(U/ST)+'.sav',X); assert play(t,'n64',S2,str(S2)+'.sav',None)==X
def test_zips_and_blank(t):
    U=t.U; z=U/'roms/n64/Perfect Dark (USA) (Rev 1).zip'; r=t.insert(z,U/'roms/gbc/Perfect Dark (USA).gbc','gbc')
    assert r.endswith('.z64') and z.exists() and t.n64_header(r)['crc']=='41F2B98FB458B466'
    assert (U/'saves/gbc/Perfect Dark (USA).srm').read_bytes()==b'\xff'*0x8000
    b=U/'roms/gb/Pokemon - Blue Version (USA, Europe).zip'; t.insert(U/ST,b,'gb'); assert Path(str(U/ST)+'.gb').stat().st_size==0x8000
    X=junk(); play(t,'n64',U/ST,str(U/ST)+'.sav',X); assert (U/'saves/gb/Pokemon - Blue Version (USA, Europe).srm').read_bytes()==X
def test_auto_state(t):
    U=t.U; t.insert(U/ST,U/RED,'gb'); s=U/'saves/gb/Pokemon - Red Version (USA, Europe).state.auto'; s.write_bytes(b'old')
    play(t,'n64',U/ST,str(U/ST)+'.sav',None); assert s.exists()
    play(t,'n64',U/ST,str(U/ST)+'.sav',junk()); assert not s.exists() and list(t.BACKUPS.rglob('*state.auto'))
def test_existing_manual_and_short_and_wrongcore(t):
    U=t.U; m=Path(str(U/ST)+'.sav'); m.write_bytes(b'mine'); t.insert(U/ST,U/RED,'gb')
    assert any(p.read_bytes()==b'mine' for p in t.BACKUPS.rglob('*.sav'))
    (U/RS).write_bytes(b'x'*100); os.utime(U/RS); play(t,'gb',U/RED,U/RS,None); assert (U/RS).stat().st_size==0x8000
    play(t,'n64',U/ST,m,None,core='glide64mk2'); l=t.load_state()['links'][str(U/ST)]; assert not t.status(str(U/ST),l)[0]
    play(t,'n64',U/ST,m,None); l=t.load_state()['links'][str(U/ST)]; assert t.status(str(U/ST),l)[0]
def test_conflict_keeps_both(t):
    if t.want!='copy': pytest.skip()
    U=t.U; t.insert(U/ST,U/RED,'gb'); side=Path(str(U/ST)+'.sav'); A,B=junk(),junk()
    (U/RS).write_bytes(A); time.sleep(.02); side.write_bytes(B); t.sync_all()
    assert (U/RS).read_bytes()==B==side.read_bytes() and A in [p.read_bytes() for p in t.BACKUPS.rglob('*.srm')]
def test_missing_never_raises(t):
    U=t.U; t.insert(U/ST,U/RED,'gb'); (U/RED).unlink(); t.hook('gameStart','n64','libretro','mupen64plus-next',str(U/ST)); t.sync_all()
    assert not t.status(str(U/ST),t.load_state()['links'][str(U/ST)])[0]
    t.eject(str(U/ST)); assert (U/RS).exists()

def gen1():
    d=bytearray(os.urandom(0x8000)); d[0x3523]=~sum(d[0x2598:0x3523])&255; return bytes(d)
def gen2(end,at):
    d=bytearray(os.urandom(0x8000)); d[at:at+2]=(sum(d[0x2009:end])&0xFFFF).to_bytes(2,'little'); return bytes(d)
GOLD=('roms/gbc/Pokemon - Gold Version (USA, Europe).gbc','gbc'); CRY=('roms/gbc/Pokemon - Crystal Version (USA).gbc','gbc')
@pytest.mark.parametrize('rom,sysn,make',[(RED,'gb',gen1),(*GOLD,lambda:gen2(0x2D69,0x2D69)),(*CRY,lambda:gen2(0x2B83,0x2D0D))])
def test_guard(t,rom,sysn,make):
    U=t.U; rom=U/rom; S=U/'saves'/sysn/(rom.stem+'.srm'); S.write_bytes(good:=make()); assert t.pokemon_save_ok(rom,good) is True
    t.insert(U/ST,rom,sysn); side=str(U/ST)+'.sav'
    bad=bytearray(good); bad[0x2600]^=0x55; bad=bytes(bad); assert t.pokemon_save_ok(rom,bad) is False
    play(t,'n64',U/ST,side,bad)
    assert S.read_bytes()==good==Path(side).read_bytes() and bad in [p.read_bytes() for p in (t.BACKUPS/'damaged').rglob('*.srm')]
    assert 'put back' in t.status(str(U/ST),t.load_state()['links'][str(U/ST)])[1]
    new=make(); play(t,'n64',U/ST,side,new); assert S.read_bytes()==new
    play(t,sysn,rom,S,b'\xff'*0x8000); assert S.read_bytes()==b'\xff'*0x8000   # erasing on Game Boy is allowed
def test_other_games_never_guarded(t):
    U=t.U; g=U/'roms/gbc/Mario Golf (USA).gbc'; N=U/'roms/n64/Mario Golf (USA).v64'; t.insert(N,g,'gbc'); S=U/'saves/gbc/Mario Golf (USA).srm'
    S.write_bytes(gen1()); X=junk(); play(t,'n64',N,str(N)+'.sav',X); assert S.read_bytes()==X
    assert t.pokemon_save_ok(U/'roms/gb/Pocket Monsters - Midori (Japan).gb',gen1()) is None
def test_damaged_rom(t):
    U=t.U; d=bytearray((U/RED).read_bytes()); d[0x140]^=1; (U/RED).write_bytes(d)
    with pytest.raises(t.PakError): t.insert(U/ST,U/RED,'gb')
    assert not t.load_state()['links'] and not os.path.lexists(str(U/ST)+'.gb')

def test_art_read_only(t):
    U=t.U; r=U/'roms/n64'; g=U/'roms/gb'
    for p in ('images/x.png','images/y-thumb.png','images/Pokemon Stadium 2 (USA)-cartridge.png','media/cartridges/Mario Golf (USA).jpg'): (r/p).parent.mkdir(parents=True,exist_ok=True); (r/p).write_bytes(b'x')
    (r/'gamelist.xml').write_text('<gameList><game><path>./Pokemon Stadium (USA).z64</path><cartridge>./images/x.png</cartridge></game><game><path>./Mario Tennis (Europe).z64</path><thumbnail>./images/y-thumb.png</thumbnail></game><game><path>./Perfect Dark (USA) (Rev 1).zip</path><cartridge>./images/gone.png</cartridge></game></gameList>')
    (g/'gamelist.xml').write_text('<broken')
    snap=lambda:{p:(p.read_bytes(),p.stat().st_mtime_ns) for p in U.rglob('*') if p.is_file() and (p.name=='gamelist.xml' or 'images' in p.parts or 'media' in p.parts)}
    before=snap(); art=t.scan_art(); f=lambda p:Path(t.find_art(art,U/p) or 'none').name
    assert f(ST)=='x.png' and f('roms/n64/Pokemon Stadium 2 (USA).n64').endswith('-cartridge.png') and f('roms/n64/Mario Golf (USA).v64')=='Mario Golf (USA).jpg'
    assert f('roms/n64/Mario Tennis (Europe).z64')==f('roms/n64/Perfect Dark (USA) (Rev 1).z64')==f(RED)=='none'
    t.insert(U/ST,U/RED,'gb'); play(t,'n64',U/ST,str(U/ST)+'.sav',junk()); t.sync_all(); t.eject(str(U/ST)); assert snap()==before
    (t.PICTURES/'n64').mkdir(parents=True); (t.PICTURES/'n64/Mario Tennis.png').write_bytes(b'x'); assert f('roms/n64/Mario Tennis (Europe).z64')=='Mario Tennis.png'

import json,urllib.request
def serve(worker):
    p=subprocess.Popen(['node',str(Path(__file__).parent/'relay_server.mjs'),str(worker)],stdout=subprocess.PIPE,text=True); return p,'http://127.0.0.1:'+p.stdout.readline().strip()
@pytest.fixture
def relay(t):
    if not WORKER: pytest.skip('set TPAK_WORKER to the relay code to run this')
    p,b=serve(WORKER); t.RELAY=b+'/transferpak/screenscraper/'; yield b; p.kill()
get=lambda u,h={}:urllib.request.urlopen(urllib.request.Request(u,headers=h)).read()
def test_pictures(t,relay):
    U=t.U; t.insert(U/ST,U/RED,'gb'); todo=t.missing_pictures(t.scan_n64(),t.scan_gb(),{}); names=[Path(p).name for p,_ in todo]
    assert 'Tetris (World).gb' not in names and 'Pokemon Stadium (Hack = #1).z64' not in names and 'Pokemon - Red Version (USA, Europe).gb' in names
    before={p:p.read_bytes() for p in (U/'roms').rglob('*') if p.is_file()}
    res={Path(p).name:t.fetch_picture(p,r) for p,r in todo}
    assert not any(v for k,v in res.items() if 'Tennis' in k or 'Blue' in k or 'Crystal' in k) and res['Mario Golf (USA).v64'] and res['Perfect Dark (USA) (Rev 1).zip'] and res['Pokemon - Red Version (USA, Europe).gb']
    calls=json.loads(get(relay+'/calls')); info=[c for c in calls if 'romnom' in c]; pics=[c for c in calls if 'media' in c]
    assert all(c['softname']=='transferpak' for c in calls) and {c['systemeid'] for c in info}=={'14','9','10'}
    # .v64 and .n64 are fingerprinted like the .z64 in the databases
    import zlib; ns={}; exec(compile((Path(__file__).parent/'make_library.py').read_text().split('for p in (')[0].replace('U=Path(sys.argv[1])',''),'mk','exec'),ns)
    by={c['romnom']:c for c in info}; assert by['Mario Golf (USA).v64']['crc']=='%08X'%zlib.crc32(ns['n64']('664BA3D4678A80B7','E')) and by['Pokemon Stadium 2 (USA).n64']['crc']=='%08X'%zlib.crc32(ns['n64']('03571182892FD06D','E'))
    assert by['Perfect Dark (USA) (Rev 1).zip']['romtaille']=='4096'
    assert any(c['media']=='support-2D(us)' for c in pics) and any(c['media']=='support-2D(jp)' for c in pics) and all(c['media'].startswith('support-2D') for c in pics)
    assert t.find_art({},U/'roms/n64/Mario Golf (USA).v64')==str(t.PICTURES/'n64/Mario Golf (USA).png')
    assert before=={p:p.read_bytes() for p in (U/'roms').rglob('*') if p.is_file()} and len(t.missing_pictures(t.scan_n64(),t.scan_gb(),{}))==sum(not v for v in res.values())
def test_own_artwork(t,relay):
    U=t.U; q=lambda *f:get(relay+'/set?'+'&'.join('art='+urllib.parse.quote(x) for x in f)); calls=lambda:[c for c in json.loads(get(relay+'/calls')) if 'romnom' in c]
    ten=U/'roms/n64/Mario Tennis (Europe).z64'; assert t.own_artwork()=={}      # an empty repository
    q('n64/Mario Tennis/cartridge-eu.png','gbc/Pokemon - Red Version/cartridge.png','n64/Perfect Dark/cartridge-jp.png','README.md','n64/Mario Golf/box.png','n64/../cartridge.png')
    own=t.own_artwork(); assert set(own)=={('n64','mario tennis','eu'),('gbc','pokemon red version',''),('n64','perfect dark','jp')}
    calls(); assert t.fetch_picture(ten,'Europe',own) and t.fetch_picture(U/RED,'USA',own) and calls()==[]      # ScreenScraper isn't asked; gb and gbc are one
    assert t.find_art({},ten)==str(t.PICTURES/'n64/Mario Tennis (Europe).png')
    (t.PICTURES/'n64/Mario Tennis (Europe).png').unlink(); assert not t.fetch_picture(ten,'USA',own) and len(calls())==1     # another region's is not used
    assert t.fetch_picture(U/'roms/n64/Perfect Dark (USA) (Rev 1).zip','USA',own)      # ScreenScraper's instead
    q('x'); assert not t.fetch_picture(ten,'Europe',own)       # gone since the list was read
    for h in ({},{'X-Transfer-Pak':'screenscraper-1'},{'X-Switch2-Batocera':'artwork-1'}):
        with pytest.raises(urllib.error.HTTPError) as e: get(relay+'/transferpak/artwork/list',h)
        assert e.value.code==403
    t.RELAY='http://127.0.0.1:9/transferpak/screenscraper/'; assert t.own_artwork()=={}      # no relay, or one without this yet
def test_relay_keeps_the_login(t,relay):
    H={'X-Transfer-Pak':'screenscraper-1'}; body=get(t.RELAY+'jeuInfos.php?romnom=x&systemeid=14&devid=evil',H).decode()
    assert 'SECRETPW' not in body and 'DEVNAME' not in body and '/transferpak/screenscraper/mediaJeu.php' in body.replace('\\/','/')
    for h in ({},{'X-PS5-Batocera':'screenscraper-1'}):
        with pytest.raises(urllib.error.HTTPError) as e: get(t.RELAY+'jeuInfos.php',h)
        assert e.value.code==403
    assert b'medias' in get(relay+'/ps5/screenscraper/jeuInfos.php?romnom=y',{'X-PS5-Batocera':'screenscraper-1'}) and b'medias' in get(relay+'/switch2/screenscraper/jeuInfos.php?romnom=y',{'X-Switch2-Batocera':'screenscraper-1'})
def test_relay_problems(t,relay):
    n=[0]
    def f(): n[0]+=1; p=t.U/ST; q=p.with_name(f'Pokemon Stadium {n[0]}.z64'); q.write_bytes(p.read_bytes()+bytes(n[0])); return t.fetch_picture(q,'USA')
    os.environ['TPAK_WAIT']='0'
    for i,(code,say) in enumerate([(430,'limit'),(431,'limit'),(429,'limit'),(426,'refused'),(423,'closed')]):
        get(relay+f'/set?quota={code}')
        with pytest.raises(t.PakError,match=say): f()
    get(relay+'/set?quota=429.5'); assert f() is True     # slowed down once, then fine
    get(relay+'/set?quota=0')
    get(relay+'/set?login=0')
    with pytest.raises(t.PakError,match='set up'): f()
    t.RELAY='http://127.0.0.1:9/transferpak/screenscraper/'
    with pytest.raises(t.PakError,match='online'): f()
BLUE='roms/gb/Pokemon - Blue Version (USA, Europe).zip'; CORE='tpak_pokemon_stadium_usa'
LOADERS=[p for p in os.environ.get('TPAK_ES_LOADERS','').split(':') if p]   # EmulationStation's own loader, compiled
def conf(t,opt,rom=ST): return t.conf_get(f'n64["{Path(rom).name}"].{opt}')
def choose(t,gb,rom=ST): t.conf_edit({t.cart_key(t.U/rom):t.esmenu.cart_id(t.U/gb)})   # what the menu writes
def test_swap_from_menu(t):
    U=t.U; t.insert(U/ST,U/RED,'gb',[str(U/RED),str(U/BLUE)]); side=str(U/ST)+'.sav'; BS=U/'saves/gb/Pokemon - Blue Version (USA, Europe).srm'
    assert [n for n,_ in t.loaded_carts(t.load_state()['links'][str(U/ST)])]==['Pokemon Blue','Pokemon Red']
    red=(U/RS).read_bytes(); B=junk(); BS.write_bytes(B)
    choose(t,BLUE); assert play(t,'n64',U/ST,side,None)==B                      # Blue is in the pak
    X=junk(); play(t,'n64',U/ST,side,X); assert BS.read_bytes()==X and (U/RS).read_bytes()==red
    assert b'POKEMON BLUE' in Path(str(U/ST)+'.gb').read_bytes()
    choose(t,RED); assert play(t,'n64',U/ST,side,None)==red and BS.read_bytes()==X
    t.conf_edit({t.cart_key(U/ST):None}); assert play(t,'n64',U/ST,side,None)==red   # Auto keeps the last one
    l=t.load_state()['links'][str(U/ST)]; assert l['previous']['emulator']=='mupen64plus' and len(l['loaded'])==2
def test_bad_choice_keeps_playing(t):
    U=t.U; t.insert(U/ST,U/RED,'gb',[str(U/RED),str(U/BLUE)]); red=(U/RS).read_bytes(); side=str(U/ST)+'.sav'
    t.conf_edit({t.cart_key(U/ST):'nonsense'}); assert play(t,'n64',U/ST,side,None)==red
    choose(t,BLUE); (U/BLUE).write_bytes(b'not a zip'); assert play(t,'n64',U/ST,side,None)==red
    ok,why=t.status(str(U/ST),t.load_state()['links'][str(U/ST)]); assert not ok and 'Blue' in why
def test_menu_entry_only_when_safe(t):
    U=t.U; t.insert(U/ST,U/RED,'gb',[str(U/BLUE)])
    assert conf(t,'core')=='mupen64plus-next'                      # plays at once, before any restart
    t.es_started=lambda:123.; t.menu_on(); assert conf(t,'core')=='mupen64plus-next' and t.needs_restart(t.load_state())
    t.es_started=lambda:None; t.menu_on(); assert conf(t,'core')==CORE and not t.needs_restart(t.load_state())
    t.insert(U/ST,U/BLUE,'gb'); assert conf(t,'core')==CORE and conf(t,'mupen64plus-pak1')=='transfer'
    t.eject(str(U/ST)); assert conf(t,'core') is None and conf(t,'emulator')=='mupen64plus' and conf(t,'tpak_cartridge') is None and not t.esmenu.SYSTEMS.exists() and not t.esmenu.FEATURES.exists()
def test_loading(t):
    U=t.U; t.insert(U/ST,U/RED,'gb',[str(U/RED),str(U/BLUE)]); L=lambda:t.load_state()['links'][str(U/ST)]['loaded']
    assert t.toggle_loaded(U/ST,U/BLUE) is False and L()==[str(U/RED)]; t.load_new({str(U/ST):[str(U/BLUE)]}); assert L()==[str(U/RED)]   # stays unloaded
    with pytest.raises(t.PakError): t.toggle_loaded(U/ST,U/RED)
    assert t.toggle_loaded(U/ST,U/BLUE) and len(L())==2
    s=t.load_state(); l=s['links'][str(U/ST)]; [l.pop(k) for k in ('loaded','known')]; t.save_state(s)      # a link from an older version
    t.load_new({str(U/ST):[str(U/BLUE)]}); assert sorted(L())==sorted([str(U/RED),str(U/BLUE)])
def test_someone_elses_n64_list(t):
    U=t.U; t.insert(U/ST,U/RED,'gb'); t.menu_on(True); assert conf(t,'core')==CORE
    (t.esmenu.USER/'es_systems_mine.cfg').write_text('<systemList><system><name>n64</name><emulators/></system></systemList>')
    t.menu_on(True); assert conf(t,'core')=='mupen64plus-next' and not t.esmenu.SYSTEMS.exists() and not t.needs_restart(t.load_state())
@pytest.mark.skipif(not LOADERS,reason='set TPAK_ES_LOADERS to run this')
@pytest.mark.parametrize('loader',LOADERS)
def test_emulationstation_reads_it(t,loader):
    U=t.U; S2='roms/n64/Pokemon Stadium 2 (USA).n64'; GOLD_='roms/gbc/Pokemon - Gold Version (USA, Europe).gbc'
    t.insert(U/ST,U/RED,'gb',[str(U/BLUE)]); t.insert(U/S2,U/GOLD_,'gbc',[str(U/RED)])
    out=subprocess.run([loader,str(t.esmenu.USER),str(t.ES)],capture_output=True,text=True).stdout.splitlines()
    feat=[l.split('|') for l in out if l.startswith('FEATURE')]; carts={f[2]:f[7:] for f in feat if f[3]=='tpak_cartridge'}
    I=lambda p:t.esmenu.cart_id(U/p)
    assert carts=={CORE:['Pokemon Blue='+I(BLUE),'Pokemon Red='+I(RED)],'tpak_pokemon_stadium_2_usa_n64':['Pokemon Gold='+I(GOLD_),'Pokemon Red='+I(RED)]}
    mine=[f[3] for f in feat if f[2]==CORE]; assert mine==['tpak_cartridge','mupen64plus-rdpPlugin']   # same options, minus the pak
    assert [f[3] for f in feat if f[2]=='mupen64plus-next']==['mupen64plus-pak1','mupen64plus-rdpPlugin']   # other games: unchanged
    cores=[l.split('|')[1:] for l in out if l.startswith('CORE')]
    assert [c[:3] for c in cores if not c[2].startswith('tpak_')]==[['gb','libretro','gambatte'],['n64','mupen64plus','glide64mk2'],['n64','mupen64plus','gliden64'],['n64','libretro','mupen64plus-next'],['n64','libretro','parallel_n64']]
    cmd=next(c[3] for c in cores if c[2]==CORE); assert cmd.endswith('-emulator libretro -core mupen64plus-next') and '%ROM%' in cmd and [c[4] for c in cores if c[2]=='glide64mk2']==['true']
def test_lists_only_what_fits(t,monkeypatch):
    os.environ['SDL_VIDEODRIVER']='dummy'; import pygame,app; importlib.reload(app); pygame.display.init(); pygame.font.init()
    N=t.U/'roms/n64'; (N/'Pokemon Stadium 2 (Europe).7z').write_bytes(b'7z'); (N/"Mickey's Speedway USA (USA).z64").write_bytes((N/'Pokemon Stadium (USA).z64').read_bytes().replace(bytes.fromhex('90F5D9B39D0EDCF0'),bytes.fromhex('FA8C4571BBE7F9C0')))
    monkeypatch.setattr(app.tpak,'newer_version',lambda:None); a=app.App(pygame.display.set_mode((640,480)))
    def wait():
        while not a.result: time.sleep(.01)
        a.finish_job()
    wait(); a.dialog=None
    def names(want,region='USA'):
        a.region=region; a.apply_region(); a.sel=[g['name'] for g in a.n64].index(want); a.choose(); a.draw(); return [x['name'] for x in a.picker['items']]
    assert names('Pokemon Stadium')==['Real cartridge','Pokemon - Red Version','Pokemon - Blue Version']
    assert names("Mickey's Speedway USA")==['Real cartridge'] and 'None of your' in a.picker['note'] and a.works_with(a.picker['game'])==["Mickey's Speedway USA"]
    a.act('guide'); a.draw(); assert [i[0] for i in a.pages[-1]['items']]==["My game isn't listed"]; a.act('ok'); a.draw(); assert not a.pages and len(a.picker['items'])==len(a.gb)+1; a.act('guide'); a.draw(); assert "My game isn't listed" not in [i[0] for i in a.pages[-1]['items']] if a.pages else True; a.pages=[]; a.act('back'); assert len(a.picker['items'])==1; a.act('alt'); assert len(a.picker['items'])==1 and not a.pages
    assert names('Pokemon Stadium 2','Europe')==['Real cartridge','Pokemon - Red Version','Pokemon - Blue Version','Pokemon - Gold Version']   # a .7z, by its name
def test_every_supported_name_is_guessed(t):
    import guide
    for rows,region in ((guide.WEST,'USA'),(guide.JAPAN+guide.EXCLUSIVE,'Japan')):
        for rule,name,_,_ in rows:
            if rule not in ('pawa1','pawa2'): assert {'stadium0':'gen1'}.get(rule,rule)==t.guess_rule(name+'.7z',region),name
def test_unpacked_but_unsupported(t):
    import zipfile; z=t.U/'roms/n64/Pokemon Stadium (Hacked).zip'
    with zipfile.ZipFile(z,'w') as f: f.writestr('x.z64',(t.U/'roms/n64/Pokemon Stadium (Hack = #1).z64').read_bytes())
    with pytest.raises(t.PakError,match="doesn't know this version"): t.insert(z,t.U/RED,'gb')
    assert z.exists() and not z.with_suffix('.z64').exists()
