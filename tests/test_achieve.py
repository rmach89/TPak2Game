import http.server,threading
from pathlib import Path
import pytest
from test_pak import t,junk   # noqa: F401
@pytest.fixture
def on(t,tmp_path,monkeypatch):
    t.RUN=tmp_path/'run'; t.EARNED=tmp_path/'earned.txt'; monkeypatch.setenv('TPAK_ENGINE_LOADS','yes'); t.engine_loads.cache_clear()
    monkeypatch.setattr(t,'ACHIEVE',tmp_path/'achieve.so'); t.ACHIEVE.touch(); monkeypatch.delenv('TPAK_ACHIEVE',raising=False)
    t.conf_edit({'global.retroachievements':'1','global.retroachievements.username':'rick','global.retroachievements.token':'s3cret'})
    c=tmp_path/'cfg'; c.mkdir(); (c/'mupen64plus.cfg').write_text('[Core]\nVersion = 1.01\n')
    yield t,['--corelib','/usr/lib/core','--gfx','g.so','--configdir',str(c),'--datadir',str(c),'game.z64']
    monkeypatch.delenv('TPAK_ACHIEVE',raising=False); t.engine_loads.cache_clear()
def test_added(on):
    import os
    t,a=on; b=t.with_achievements(list(a),'game.z64'); assert b[:2]==['--input',str(t.ACHIEVE)] and str(t.ENGINE) in b and b[b.index('--gfx')+1]=='g.so' and b[-1]=='game.z64'
    f=Path(os.environ.pop('TPAK_ACHIEVE')); s=f.read_text(); assert f.stat().st_mode&0o777==0o600 and 'token=s3cret' in s and 'input='+str(t.PLUGINS/'mupen64plus-input-sdl.so') in s and 'agent=TPak2Game/' in s
    b=t.with_achievements(['--input','direct.so',*a],'game.z64'); assert b.count('--input')==1 and 'input=direct.so' in Path(os.environ.pop('TPAK_ACHIEVE')).read_text()
    assert 's3cret' not in (t.LOG.read_text() if t.LOG.exists() else '')
@pytest.mark.parametrize('change',[{'global.retroachievements':'0'},{'global.retroachievements.token':None},{'n64["game.z64"].retroachievements':'0'}])
def test_not_wanted(on,change):
    t,a=on; t.conf_edit(change); assert t.with_achievements(list(a),'game.z64')==a
def test_told(on,monkeypatch):
    t,_=on; sent=[]
    monkeypatch.setattr(t.urllib.request,'urlopen',lambda r,**k:sent.append(r.data.decode()) or __import__('io').BytesIO())
    t.tell_achievements(); assert not sent
    for text,want in (('READY 0 2\n',[]),('READY 0 2\nEARNED 5 First Light\nEARNED 3 Two Words\n',['Achievements earned: First Light, Two Words']),('PROBLEM No.\n',["Achievements didn't work this time. No."])):
        sent.clear(); t.EARNED.write_text(text); t.tell_achievements(); assert sent==want and not t.EARNED.exists()
def test_clock(t):
    import pokesave
    rom=t.U/'roms/gbc/Pokemon - Crystal Version (USA).gbc'; save=t.save_file(rom,'gbc'); assert t.has_clock({'title':'PM_CRYSTAL','japan':False}) and not t.has_clock({'title':'POKEMON RED','japan':False})
    save.write_bytes(b'\0'*0x8000)
    with pytest.raises(t.PakError): t.reset_clock(rom,'gbc')
    assert save.read_bytes()==b'\0'*0x8000
def test_clock_asked_again(t):
    import pokesave as P
    from test_move import save as made,mon
    rom=t.U/'roms/gbc/Pokemon - Crystal Version (USA).gbc'; s=t.save_file(rom,'gbc'); old=made(P.CRYSTAL,[mon(2,152)])+b'theclock'; s.write_bytes(old)
    t.reset_clock(rom,'gbc'); new=s.read_bytes(); assert new[0xC60]==0xFF and new[:0xC60]+new[0xC61:]==old[:0xC60]+old[0xC61:] and t.about_save(rom,s)
    assert any(f.read_bytes()==old for f in t.BACKUPS.rglob('*.srm'))
