import json,os,shutil,subprocess,sys,time
from pathlib import Path
import pytest
from test_pak import t,junk,play,ST,RED,RS   # noqa: F401
from test_tools import screen,go,wait,label
from test_mempak import n64,g,bio   # noqa: F401
from test_move import save as made,mon
from test_hippos import h   # noqa: F401
import pokesave as P
CRY='roms/gbc/Pokemon - Crystal Version (USA).gbc'; YES='symlink'
@pytest.fixture
def l(t): (t.LIBRETRO/'tgbdual_libretro.so').touch(); return t
def test_celebi(t):
    rom=t.U/CRY; s=t.save_file(rom,'gbc'); old=made(P.CRYSTAL,[mon(2,152)])+b'theclock'; s.write_bytes(old); assert not t.celebi_event(rom,'gbc')
    t.give_celebi(rom,'gbc'); new=s.read_bytes(); assert t.celebi_event(rom,'gbc') and [i for i in range(len(old)) if old[i]!=new[i]]==[0x3E3C,0x3E44] and new[0x3E44]==0x0B and t.about_save(rom,s)
    assert any(f.read_bytes()==old for f in t.BACKUPS.rglob('*.srm')); s.write_bytes(b'\0'*0x8000)
    with pytest.raises(t.PakError): t.give_celebi(rom,'gbc')
def test_link(l):
    t=l; a,b=(str(t.U/RED),'gb'),(str(t.U/CRY),'gbc'); (t.U/RS).write_bytes(b'r'*0x8000); p=t.link_up(a,b); assert Path(p).parent.name=='gb2players' and Path(p).suffix=='.gb2'
    assert Path(p).read_text().splitlines()==['gb:'+Path(RED).name,'gbc:'+Path(CRY).name] and t.link_games(p)==[a,b] and [x['path'] for x in t.linked_pairs()]==[p]
    side=t.SAVES/'gb2players'/f'{Path(RED).stem}.srm'; k=t.link_keys(p); assert t.conf_get(k['autosave'])=='0'
    if t.want==YES: assert side.is_symlink() and side.read_bytes()==b'r'*0x8000 and t.conf_get(k['sync_saves']) is None
    else: assert not side.exists() and t.conf_get(k['sync_saves'])=='1'
    with pytest.raises(t.PakError,match='of their own'): t.link_up(a,a)
    t.unlink_pair(p); assert not Path(p).exists() and t.conf_get(k['autosave']) is None and (t.U/RS).exists()
def test_link_play(l):
    t=l; a,b=(str(t.U/RED),'gb'),(str(t.U/CRY),'gbc'); t.insert(t.U/ST,t.U/RED,'gb'); p=t.link_up(a,b); states=[t.SAVES/'gb'/f'{Path(RED).stem}.state.auto',t.SAVES/'n64'/f'{Path(ST).stem}.state.auto',t.SAVES/'gbc'/f'{Path(CRY).stem}.state.auto']
    for s in states: s.parent.mkdir(parents=True,exist_ok=True); s.write_text('old')
    before=(t.U/RS).read_bytes(); t.hook('gameStart','gb2players','libretro','tgbdual',p); (t.U/RS).write_bytes(junk()); t.hook('gameStop','gb2players','libretro','tgbdual',p)
    assert [s.exists() for s in states]==[False,False,True] and any(f.read_bytes()==before for f in t.BACKUPS.rglob('*.srm')) and not t.load_state()['link_start']
def test_old_link_save_is_kept(l):
    t=l; side=t.SAVES/'gb2players'/f'{Path(RED).stem}.srm'; side.parent.mkdir(parents=True); side.write_bytes(b'mine'*8); t.link_up((str(t.U/RED),'gb'),(str(t.U/CRY),'gbc')); assert any(f.read_bytes()==b'mine'*8 for f in t.BACKUPS.rglob('*'  ) if f.is_file())
def cart(t,name,code):
    p=t.U/'roms/n64'/name; p.write_bytes(n64(code,'B30ED9783003C9F9')); return p
def test_disks(t):
    dd=t.U/'roms/n64dd'; dd.mkdir(); disk=dd/'F-Zero X - Expansion Kit (Japan).ndd'; disk.write_bytes(b'disk'*99); c=cart(t,'F-Zero X (Japan).z64','CFZJ'); cart(t,'Other (USA).z64','NOTE')
    assert [x['name'] for x in t.dd_carts()]==['F-Zero X'] and len(t.dd_disks())==1 and t.dd_disk_of(c) is None
    with pytest.raises(t.PakError,match='own ROM'): t.dd_join(c,disk)
    rom=t.U/'bios/64DD_IPL.bin'; rom.parent.mkdir(exist_ok=True); rom.write_bytes(b'ipl'); t.DD_BIOS=(__import__('hashlib').md5(b'ipl').hexdigest(),); t.dd_join(c,disk)
    assert (dd/c.name).read_bytes()==c.read_bytes() and (dd/(c.name+'.ndd')).read_bytes()==disk.read_bytes() and (t.U/'bios/Mupen64plus/IPL.n64').read_bytes()==b'ipl' and t.conf_get(f'n64dd["{c.name}"].emulator')=='libretro' and t.dd_disk_of(c) and len(t.dd_disks())==1
    if t.want==YES: t.dd_join(c,None); assert sorted(x.name for x in dd.iterdir())==[disk.name] and c.exists() and t.conf_get(f'n64dd["{c.name}"].emulator') is None
    else:
        with pytest.raises(t.PakError,match='copy'): t.dd_join(c,None)
def voice(t): p=t.U/'roms/n64/Hey You, Pikachu! (USA).z64'; p.write_bytes(n64('NHPE',t.VOICE_CRC)); return str(p)
def test_voice(bio,tmp_path,monkeypatch):
    t=bio; monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); t.engine_loads.cache_clear(); t.listen_loads.cache_clear(); v=voice(t); t.RUN=tmp_path/'run'; t.HEARD=tmp_path/'heard.txt'; assert t.voice_game()==v
    t.set_voice(v,True); assert t.has_voice(t.load_state(),v); t.hook('gameStart','n64','mupen64plus','glide64mk2',v); assert 'tpak.py' in t.BIN.read_text()
    c=tmp_path/'cfg'; c.mkdir(); (c/'mupen64plus.cfg').write_text('[Core]\nVersion = 1.01\n'); a=t.several_args(['--corelib','c','--gfx','g','--configdir',str(c),'--datadir',str(c),v],v)
    assert a[:2]==['--input',str(t.LISTEN)] and a.count('--input')==1 and str(t.ENGINE) in a and a[-1]==v and a[a.index('--gfx')+1]=='g'; s=Path(os.environ.pop('TPAK_LISTEN')).read_text(); assert 'input='+str(t.PLUGINS/'mupen64plus-input-sdl.so') in s and (t.RUN/'speech/mdef').exists()
    t.HEARD.write_text('READY\nHEARD P IY K AH CH UW\n'); t.hook('gameStop','n64','mupen64plus','glide64mk2',v); assert 'tpak.py' not in t.BIN.read_text() and not t.HEARD.exists() and 'P IY K AH' in t.LOG.read_text()
    t.set_voice(v,False); assert not t.has_voice(t.load_state(),v); t.set_voice(v,True); t.eject_all(); assert not t.load_state()['voice']; t.engine_loads.cache_clear(); t.listen_loads.cache_clear()
def test_train_port(bio,monkeypatch):
    t=bio; monkeypatch.delenv('TPAK_PORTS',raising=False); p=t.U/'roms/n64/Densha de Go! 64 (Japan).z64'; p.write_bytes(n64('NDDJ','17C54A614A83F2E7'))
    for ports,rom,want in ((2,p,'13'),(4,p,None),(2,t.U/'roms/n64/Super Something 64 (USA).z64',None)):
        monkeypatch.setattr(t.realpak,'adapters',lambda ports=ports:([('d','n',63,ports)],False)); t.with_direct(['--configdir','x'],str(rom)); assert os.environ.pop('TPAK_PORTS',None)==want
def test_hippos_link(h,monkeypatch):
    t=h; (Path(os.environ['TPAK_EMULATORS'])/'retroarch/cores/tgbdual_libretro.so').touch(); p=t.link_up((str(t.U/RED),'gb'),(str(t.U/CRY),'gbc')); seen=[]
    monkeypatch.setattr(t.subprocess,'run',lambda c,**k:seen.append((c,k,(t.U/'system/configs/retroarch/cores/retroarch-core-options.cfg').read_text())) or subprocess.CompletedProcess(c,0)); assert t.launch_on_hippos(['emulatorlauncher','-system','gb2players','-rom',p],False)==0
    c,k,o=seen[0]; assert c[1].endswith('hippos.py') and k['env']['TPAK_LINK'].splitlines()==[str(t.U/RED),str(t.U/CRY)] and 'tgbdual_gblink_enable = "enabled"' in o
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_screens(bio,monkeypatch,size):
    t=bio; monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); t.listen_loads.cache_clear(); (t.LIBRETRO/'tgbdual_libretro.so').touch(); v=voice(t); dd=t.U/'roms/n64dd'; dd.mkdir(); (dd/'Kit.ndd').write_bytes(b'd'); c=cart(t,'F-Zero X (Japan).z64','CFZJ'); t.save_file(t.U/CRY,'gbc').write_bytes(made(P.CRYSTAL,[mon(2,152)])+b'x')
    monkeypatch.setattr(t,'reload_menu',lambda:None); monkeypatch.setattr(t,'try_microphone',lambda:('Pikachu',900)); a=screen(t,monkeypatch,size); names=lambda:[i[0] for i in a.pages[-1]['items']]
    go(a,'alt'); label(a,'Link cable'); assert names()==['New pair']; go(a,'ok'); go(a,'ok'); wait(a); go(a,'ok'); wait(a); wait(a); assert a.dialog['title']=='The pair is ready',a.dialog; a.dialog=None; a.draw(); assert len(names())==2; go(a,'down','ok'); label_=a.dialog['options'][0]; a.dialog=None; label_[1](); wait(a); wait(a); assert not t.linked_pairs(); go(a,'back')
    label(a,'Accessories'); label(a,'Hey You, Pikachu!'); go(a,'ok'); wait(a); assert t.has_voice(t.load_state(),v); a.draw(); assert names()[0]=='The microphone: on'; go(a,'down','ok'); wait(a); assert 'Pikachu' in a.dialog['text']; a.dialog=None; go(a,'back')
    label(a,'64DD disks'); assert names()==['F-Zero X'] and 'missing' in a.pages[-1]['note']; go(a,'ok','ok'); wait(a); assert 'own ROM' in a.dialog['text']; a.dialog=None; go(a,'back','back','back')
    label(a,'Game Boy saves'); label(a,next(n for n in names() if 'Crystal' in n)); label(a,'Celebi event'); go(a,'ok'); wait(a); assert 'Kurt' in a.dialog['text'] and t.celebi_event(t.U/CRY,'gbc'); a.dialog=None; t.listen_loads.cache_clear()
