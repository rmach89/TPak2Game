import io,json,os,re,shutil,subprocess,sys,tarfile
from pathlib import Path
import pytest
from test_pak import t  # noqa: F401
ROOT=Path(__file__).parent.parent; sys.path.insert(0,str(ROOT)); import release
def test_the_release_has_everything():
    out=release.build(); names={n.split('/',1)[1] for n in tarfile.open(out/'tpak2game.tar.gz').getnames()}
    assert names=={'install.sh','uninstall.sh','LICENSE'}|{'app/'+p.name for p in (ROOT/'app').iterdir() if p.is_file()} and (out/'tpak2game.tar.gz').stat().st_size<30_000_000
    assert re.fullmatch(r'\d+\.\d+\.\d+\n',(out/'version.txt').read_text())
@pytest.fixture
def here(t,tmp_path,monkeypatch):
    h=tmp_path/'installed'; h.mkdir(); (h/'version.txt').write_text('1.2.0\n'); (h/'installed-from').write_text('github\n'); monkeypatch.setattr(t,'HERE',h); return h
def test_when_it_offers(t,here,monkeypatch):
    latest=[b'1.10.0\n']; monkeypatch.setattr(t,'download',lambda *a:latest[0]); assert t.newer_version()=='1.10.0'
    for same in (b'1.2.0\n',b'1.1.9\n',b'<html>',b'',b'\xff'): latest[0]=same; assert t.newer_version() is None
    latest[0]=b'9.0.0'; (here/'installed-from').write_text('bua\n'); assert t.newer_version() is None      # their Updater's job
    (here/'installed-from').unlink(); assert t.newer_version() is None
    (here/'installed-from').write_text('github'); monkeypatch.setattr(t,'download',lambda *a:(_ for _ in ()).throw(OSError())); assert t.newer_version() is None
def pack(*files):
    raw=io.BytesIO(); tar=tarfile.open(fileobj=raw,mode='w:gz')
    for n,d in files: i=tarfile.TarInfo(n); i.size=len(d); tar.addfile(i,io.BytesIO(d))
    tar.close(); return raw.getvalue()
def test_update(t,here,monkeypatch,tmp_path):
    mark=tmp_path/'ran'; good=[('tpak2game/install.sh',f'[ -f "$(dirname "$0")/app/a.py" ] && [ ! -e {tmp_path}/evil ] && touch {mark}'.encode()),('tpak2game/app/a.py',b'x'),('../evil',b'x'),('tpak2game/../../evil',b'x')]
    monkeypatch.setattr(t,'download',lambda *a:pack(*good)); t.update(); assert mark.exists() and not list(tmp_path.glob('**/evil'))
    for bad in (b'junk',pack(('tpak2game/app/a.py',b'x'))):
        monkeypatch.setattr(t,'download',lambda *a,b=bad:b)
        with pytest.raises(t.PakError,match='damaged'): t.update()
    monkeypatch.setattr(t,'download',lambda *a:pack(('tpak2game/install.sh',b'exit 3')))
    with pytest.raises(t.PakError,match="couldn't be installed"): t.update()
def test_scripts_parse():
    for f in (*ROOT.glob('*.sh'),*ROOT.glob('bua/*.sh'),*ROOT.glob('app/*.sh')): assert subprocess.run(['bash','-n',str(f)]).returncode==0 and b'\r' not in f.read_bytes()
def test_install_puts_it_in_ports(tmp_path):
    data=tmp_path/'userdata'; ports=data/'roms/ports'; ports.mkdir(parents=True); (data/'system').mkdir(); copy=tmp_path/'copy'; shutil.copytree(ROOT/'app',copy/'app',ignore=shutil.ignore_patterns('__pycache__'))
    for n in ('install.sh','uninstall.sh'): (copy/n).write_text((ROOT/n).read_text().replace('/userdata',str(data)).replace('/usr/lib/hippos',str(tmp_path/'no')))
    for p in (copy/'app').glob('*.sh'): p.write_text(p.read_text().replace('/userdata',str(data)))
    tools=tmp_path/'bin'; tools.mkdir()
    for n in ('batocera-services','curl'): (tools/n).write_text('#!/bin/sh\n'); (tools/n).chmod(0o755)
    env={**os.environ,'PATH':f'{tools}:{os.environ["PATH"]}'}
    run=lambda n:subprocess.run(['bash',str(copy/n)],env=env,capture_output=True,text=True)
    lists=ports/'gamelist.xml'; lists.write_text('<gameList/>'); (ports/'Other.sh').write_text('x')
    for _ in range(2):
        r=run('install.sh'); assert r.returncode==0 and 'from Ports' in r.stdout,r.stdout+r.stderr
        assert {p.name for p in ports.iterdir()}=={'gamelist.xml','Other.sh','TPak2Game.sh','TPak2Game.sh.keys'} and lists.read_text()=='<gameList/>'
    port=ports/'TPak2Game.sh'; assert os.access(port,os.X_OK) and f'{data}/system/add-ons/tpak2game/run.sh' in port.read_text()
    assert json.loads((ports/'TPak2Game.sh.keys').read_text())==json.loads((ROOT/'bua/extra/TPak2Game.sh.keys').read_text().replace('/userdata',str(data)))
    (data/'system/add-ons/tpak2game/tpak.py').unlink()      # nothing to eject here
    r=run('uninstall.sh'); assert r.returncode==0 and {p.name for p in ports.iterdir()}=={'gamelist.xml','Other.sh'},r.stdout+r.stderr
