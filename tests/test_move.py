import os,random,sys
from pathlib import Path
import pytest
from test_pak import t,play,ST,RED,RS  # noqa: F401
sys.path.insert(0,str(Path(__file__).parent.parent/'app'))
import pokesave as P
from pokedata import GEN1,GEN1_ORDER,NAMES
GOLD='roms/gbc/Pokemon - Gold Version (USA, Europe).gbc'; CRY='roms/gbc/Pokemon - Crystal Version (USA).gbc'
SAVE=lambda r:r.replace('roms','saves').rsplit('.',1)[0]+'.srm'
enc=lambda s:bytes(P.CODES[c] for c in s).ljust(11,b'\x50')
def mon(gen,species,level=20,nick=None,item=0,moves=(1,2),egg=False,hp=30):
    n=enc(nick or NAMES[species]); r=random.Random(species*1000+level).randbytes(27)
    if gen==1: d=bytes([GEN1_ORDER.index(species)+1,0,hp,level,0,*GEN1[species][5:8],*moves,0,0])+r[:17]+bytes([9]*4); d+=bytes([level])+bytes(10); m=P.Mon(1,d[0],d,enc('RED'),n,True)
    else: d=bytes([species,item,*moves,0,0])+r[:17]+bytes([9]*4+[200,0,0,0,level])+bytes([0,0,0,hp])+bytes(12); m=P.Mon(2,0xFD if egg else species,d,enc('GOLD'),n,True)
    return m
def save(w,party,box=(),current=0,opened=True):
    d=bytearray(0x8000); d[w['trainer']:w['trainer']+11]=enc('ASH'); g=w['gen']; d[w['current']]=current|(128 if g==1 and opened else 0)
    for at in (*w['boxes'],w['open_box'],w['party']): d[at+1]=255
    if g==2: d[0x2008]=99; d[w['sum'][2]+2]=127
    a,b,c=w['sum']; s=P.Save.__new__(P.Save); s.data,s.w,s.gen,s.current=d,w,g,current; s.places={'Party':list(party),f'Box {current+1}':list(box)}
    for p in s.places: s.store(p)
    return s.finish()
L=lambda d,w,p='Party':[(m.kind,m.level,m.egg) for m in P.Save(d,w).places[p]]
def test_there_and_back_again():
    a=save(P.RBY,[mon(1,25,30,'SPARKY'),mon(1,1)]); b=save(P.CRYSTAL,[mon(2,152)],[mon(2,16)],3)
    x,y,m=P.move(a,P.RBY,'Party',0,b,P.CRYSTAL,'Box 4'); assert L(x,P.RBY)==[('Bulbasaur',20,False)] and L(y,P.CRYSTAL,'Box 4')[1][0]=='Pikachu'
    assert m.name=='SPARKY' and P.decode(m.trainer)=='RED' and m.box[0x1B]==70
    y2,x2,n=P.move(y,P.CRYSTAL,'Box 4',1,x,P.RBY,'Party'); old=P.Save(a,P.RBY).places['Party'][0]; new=P.Save(x2,P.RBY).places['Party'][1]
    assert new.box[7:]==bytes([P.CATCH_RATE_ITEMS.get(old.box[7],old.box[7])])+old.box[8:] and new.nick==old.nick and L(y2,P.CRYSTAL,'Box 4')==L(b,P.CRYSTAL,'Box 4')
    for d,w in ((x,P.RBY),(y,P.CRYSTAL)): assert P.Save(d,w).sum_ok()
    s=P.Save(y,P.CRYSTAL); assert s.data[0x2A27+3]&1 and s.data[0x1209:0x1D83]==s.data[0x2009:0x2B83]    # Pokedex, second copy
@pytest.mark.parametrize('gen,sp,item,to',[(1,64,0,65),(2,64,0,65),(2,64,0x70,None),(2,95,0x8F,208),(2,95,0,None),(2,61,0x52,186)])
def test_trade_evolutions(gen,sp,item,to):
    w=P.RBY if gen==1 else P.GS; m=mon(gen,sp,item=item); assert m.evolves_to(2)==to
    if to:
        _,y,n=P.move(save(w,[m,mon(gen,1)]),w,'Party',0,save(P.CRYSTAL,[mon(2,1)]),P.CRYSTAL,'Party',True); assert n.species==to and n.name==NAMES[to] and (gen==1 or n.item==0)
def test_what_the_games_refuse():
    g1,g2=save(P.RBY,[mon(1,1)]*6,[mon(1,2)]*20),save(P.GS,[mon(2,1),mon(2,152),mon(2,4,moves=(1,200)),mon(2,5,egg=True)])
    def no(words,*a):
        with pytest.raises(P.CantMove,match=words): P.move(*a)
    one=save(P.RBY,[mon(1,1)]); empty='Box 2'
    no('no room',g2,P.GS,'Party',0,g1,P.RBY,'Party'); no('no room',g2,P.GS,'Party',0,g1,P.RBY,'Box 1')
    no("doesn't exist",g2,P.GS,'Party',1,one,P.RBY,'Party'); no('knows a move',g2,P.GS,'Party',2,one,P.RBY,'Party'); no('Eggs',g2,P.GS,'Party',3,one,P.RBY,'Party')
    no('at least one',one,P.RBY,'Party',0,g2,P.GS,'Party'); no('at least one',save(P.GS,[mon(2,1),mon(2,2,egg=True),mon(2,3,hp=0)]),P.GS,'Party',0,one,P.RBY,'Party')
    mail=save(P.GS,[mon(2,1),mon(2,2,item=0x9E)]); no('mail',mail,P.GS,'Party',0,one,P.RBY,'Party'); no('other party',g2,P.GS,'Party',0,mail,P.GS,'Party')
    assert 'Box 2' not in P.Save(save(P.RBY,[mon(1,1)],opened=False),P.RBY).places
    for bad in (bytes(0x8000),b'\xff'*0x8000,g1[:-0x5000],bytes([*g1[:0x2F2C],9,*g1[0x2F2D:]])):
        with pytest.raises(P.CantMove): P.Save(bad,P.RBY)
    x,y,m=P.move(g2,P.GS,'Party',3,save(P.CRYSTAL,[mon(2,1)]),P.CRYSTAL,'Party'); assert L(y,P.CRYSTAL)[1]==('Charmeleon',20,True)
def test_which_games():
    assert P.layout('POKEMON RED',False) is P.RBY and P.layout('POKEMON YELAPSF',False) is P.RBY and P.layout('POKEMON_GLDAAUE',False) is P.GS and P.layout('PM_CRYSTAL',False) is P.CRYSTAL
    assert not P.layout('POKEMON RED',True) and not P.layout('POKEMON_GLDAAUK',False) and not P.layout('TETRIS',False)
def put(t):
    U=t.U; a=save(P.RBY,[mon(1,25,30,'SPARKY'),mon(1,1)]); b=save(P.GS,[mon(2,152)])+b'theclock'; (U/RS).write_bytes(a); (U/SAVE(GOLD)).write_bytes(b)
    (U/SAVE(CRY)).write_bytes(b'\xff'*0x8000); g=t.pokemon_games(t.scan_gb()); assert [x['name'] for x in g]==['Pokemon - Gold Version','Pokemon - Red Version']; return U,a,b,g[1],g[0]
def test_files(t):
    U,a,b,red,gold=put(t); t.insert(U/ST,U/RED,'gb'); auto=U/(RS[:-4]+'.state.auto'); auto.write_bytes(b'x')
    r2,g2=t.move_pokemon(red,'Party',0,gold,'Party'); assert [m.name for m in g2['save'].places['Party']]==['CHIKORITA','SPARKY']
    assert (U/RS).read_bytes()==r2['data']==Path(str(U/ST)+'.sav').read_bytes() and (U/SAVE(GOLD)).read_bytes().endswith(b'theclock') and not auto.exists()
    kept=[p.read_bytes() for p in t.BACKUPS.rglob('*.srm')]; assert a in kept and b in kept
    with pytest.raises(t.PakError,match='changed in the meantime'): t.move_pokemon(red,'Party',0,gold,'Party')
def test_nothing_half_done(t,monkeypatch):
    U,a,b,red,gold=put(t); real=t.write_atomic; n=[0]
    def full(path,data):
        if str(path).endswith('.srm'):
            n[0]+=1
            if n[0]==2: raise OSError(28,'No space left on device')
        return real(path,data)
    monkeypatch.setattr(t,'write_atomic',full)
    with pytest.raises(OSError): t.move_pokemon(red,'Party',0,gold,'Party')
    assert (U/RS).read_bytes()==a and (U/SAVE(GOLD)).read_bytes()==b
def test_not_while_playing(t,monkeypatch):
    U,a,b,red,gold=put(t); monkeypatch.setattr(t,'game_running',lambda:True)
    with pytest.raises(t.PakError,match='still running'): t.move_pokemon(red,'Party',0,gold,'Party')
    assert (U/RS).read_bytes()==a
