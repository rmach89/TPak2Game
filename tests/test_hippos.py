import importlib,os,subprocess,sys,time
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest
from test_pak import t,SRC,junk   # noqa: F401
CMD='emulatorlauncher %CONTROLLERSCONFIG% -system %SYSTEM% -rom %ROM% -gameinfoxml %GAMEINFOXML% -systemname %SYSTEMNAME%'
@pytest.fixture
def h(tmp_path,monkeypatch):
    """The app on a stand-in HippOS"""
    U=tmp_path/'userdata'; subprocess.run([sys.executable,str(Path(__file__).parent/'make_library.py'),str(U)],check=True)
    (U/'system/batocera.conf').rename(U/'system/hippos.conf'); (U/'system/services/tpak2game').touch()
    L=tmp_path/'lib'; L.mkdir(); (L/'emulatorlauncher_impl.py').touch()
    E=tmp_path/'emulators'; (E/'retroarch/cores').mkdir(parents=True); (E/'retroarch/cores/mupen64plus_next_libretro.so').touch()
    (E/'mupen64plus/bin').mkdir(parents=True); (E/'mupen64plus/lib/mupen64plus').mkdir(parents=True); (E/'mupen64plus/bin/mupen64plus').touch()
    (E/'mupen64plus/lib/mupen64plus/mupen64plus-video-glide64mk2.so').touch()
    S=tmp_path/'es'; S.mkdir()
    one=lambda name,emus:f'<system><name>{name}</name><command>{CMD}</command><emulators>{emus}</emulators></system>'
    core=lambda e,c,d='':f'<emulator name="{e}"><cores><core{d}>{c}</core></cores></emulator>'
    (S/'es_systems.cfg').write_text('<systemList>'+one('gb',core('retroarch','gambatte'))+one('gbc',core('retroarch','gambatte'))+one('n64',core('mupen64plus','mupen64plus')+core('retroarch','mupen64plus_next',' default="true"'))+'</systemList>')
    for k,v in {'TPAK_USERDATA':U,'TPAK_HIPPOS':L,'TPAK_EMULATORS':E,'TPAK_ES_SHARE':S,'TPAK_RUN':tmp_path/'run','TPAK_ENGINE_LOADS':'yes'}.items(): monkeypatch.setenv(k,str(v))
    sys.path.insert(0,str(SRC)); import hippos,esmenu,tpak
    for m in (hippos,esmenu,tpak): importlib.reload(m)
    tpak.U=U; yield tpak
    monkeypatch.undo()
    for m in (hippos,esmenu,tpak): importlib.reload(m)
def linked(t):
    n=t.U/'roms/n64/Mario Golf (USA).v64'; t.insert(n,t.U/'roms/gbc/Mario Golf (USA).gbc','gbc'); return n
def test_link(h):
    assert h.OS=='HippOS' and h.CONF.name=='hippos.conf' and h.core_available() and h.esmenu.available()
    n=linked(h); k='n64["Mario Golf (USA).v64"].'; assert h.conf_get(k+'emulator')=='retroarch' and h.conf_get(k+'core')=='mupen64plus_next'
    root=ET.parse(h.esmenu.SYSTEMS).getroot(); c={s.findtext('name'):s.findtext('command') for s in root.iter('system')}
    assert set(c)=={'n64','gb','gbc'} and all('tpak.py' in x and x.endswith(CMD) for x in c.values())
    own=next(x for x in root.iter('core') if x.text=='tpak_mario_golf_usa_v64'); assert 'launch' in own.get('command') and own.get('command').endswith('-emulator retroarch -core mupen64plus_next')
    h.eject(n); assert h.conf_get(k+'core') is None and h.esmenu.SYSTEMS.exists()      # the menu still starts games through the app
def test_menu_without_games(h):
    h.menu_on(); assert h.esmenu.SYSTEMS.exists()
    h.SERVICE.unlink(); h.menu_on(); assert not h.esmenu.SYSTEMS.exists()
def test_launch(h,monkeypatch):
    n=linked(h); seen=[]; opts=h.U/'system/configs/retroarch/cores/retroarch-core-options.cfg'; opts.parent.mkdir(parents=True); opts.write_text('a = "1"\nmupen64plus-pak1 = "memory"\n')
    save=h.U/'saves/gbc/Mario Golf (USA).srm'
    def run(cmd,**k): seen.append((cmd,opts.read_text(),Path(str(n)+'.gb').exists())); save.write_bytes(junk()); return subprocess.CompletedProcess(cmd,0)
    monkeypatch.setattr(h.subprocess,'run',run)
    with pytest.raises(SystemExit) as e: h.launch(['emulatorlauncher','-system','n64','-rom',str(n),'-emulator','retroarch','-core','mupen64plus_next'])
    assert e.value.code==0 and seen[0][1]=='a = "1"\nmupen64plus-pak1 = "transfer"\n' and seen[0][2] and opts.read_text()=='a = "1"\nmupen64plus-pak1 = "memory"\n'
    link=h.load_state()['links'][str(n)]; assert not link['wrong_core'] and 'at_start' not in link
def test_own_emulator(h,monkeypatch):
    rom=h.U/'roms/n64/Super Something 64 (USA).z64'; seen=[]; code=[0]
    monkeypatch.setattr(h,'has_direct',lambda s,r:True); monkeypatch.setattr(h.realpak,'wake',lambda:None)
    def run(cmd,**k): seen.append(cmd); return subprocess.CompletedProcess(cmd,code[0] if 'hippos.py' in str(cmd) else 5)
    monkeypatch.setattr(h.subprocess,'run',run); c=['emulatorlauncher','-system','n64','-rom',str(rom)]
    assert h.launch_on_hippos(c,False)==0 and seen[0][1].endswith('hippos.py') and seen[0][-4:]==['-emulator','tpak2game','-core','tpak2game']
    code[0]=h.hippos.NOT_POSSIBLE; assert h.launch_on_hippos(c,False)==5 and seen[-1]==c       # HippOS changed: the game still starts
def test_arguments(h):
    pads=[(1,3,'guid,Pad,platform:Linux,a:b0,b:b1,x:b2,y:b3,start:b7,leftshoulder:b4,rightshoulder:b5,lefttrigger:a2,leftx:a0,lefty:a1,rightx:a3,righty:a4~,dpup:h0.1,dpleft:-a6,'),(2,1,'')]
    a=h.hippos.arguments(h,h.U/'roms/n64/Pokemon Stadium (USA).z64',(1280,720),pads); cfg=h.read_settings(Path(a[a.index('--configdir')+1])); p=cfg['Input-SDL-Control1']
    assert p['device']=='3' and p['A Button']=='"button(0)"' and p['Z Trig']=='"axis(2+)"' and p['X Axis']=='"axis(0-,0+)"' and p['DPad U']=='"hat(0 Up)"' and p['DPad L']=='"axis(6-)"'
    assert p['C Button R']=='"axis(3+)"' and p['C Button D']=='"axis(4-)"' and p['C Button U']=='"axis(4+)"' and p['DPad R']=='""'
    assert cfg['Input-SDL-Control2']['mode']=='2' and cfg['Input-SDL-Control3']['plugged']=='False' and cfg['Core']['R4300Emulator']=='1' and a[a.index('--corelib')+1]==str(h.ENGINE)
def test_real_place(h,tmp_path):
    for d in 'ab': (tmp_path/d/'n64').mkdir(parents=True)
    (tmp_path/'b/n64/x y.z64').touch(); m=tmp_path/'mounts'; m.write_text(f"{str(tmp_path/'a')[1:]}=RW:{tmp_path/'b'} /userdata/roms fuse.mergerfs rw 0 0\n")
    assert h.hippos.real_place('/userdata/roms/n64/x y.z64',m)==tmp_path/'b/n64/x y.z64' and h.hippos.real_place('/other/x.z64',m)==Path('/other/x.z64')
