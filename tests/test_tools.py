import os,sys,time,zipfile
from pathlib import Path
import pytest
from test_pak import t,ST,RED,RS  # noqa: F401
from test_players import m,setup,link  # noqa: F401
from test_move import save,mon,SAVE,GOLD,CRY,P
import pokewhere
from pokedata import NAMES
def filled(w,party,badges,hours,minutes,caught=(),**k):
    d=bytearray(save(w,party,**k)); at,n=w['badges']; d[at:at+n]=bytes(badges).ljust(n,b'\0'); at,n=w['hours']; d[at:at+n]=hours.to_bytes(n,'big'); d[w['minutes']]=minutes
    s=P.Save.__new__(P.Save); s.data,s.w,s.gen=d,w,w['gen']
    for c in caught: s.register(c)
    return s.finish()
def test_what_is_in_a_save(t):
    U=t.U; (U/RS).write_bytes(filled(P.RBY,[mon(1,25,30,'SPARKY'),mon(1,1)],[0b10000111],14,5,[1,25,151]))
    a=t.about_save(U/RED,U/RS); assert (a['trainer'],a['badges'],a['played'],a['caught'],a['of'])==('ASH',4,'14:05',3,151) and a['team'][0]==('SPARKY','Pikachu',30)
    assert t.save_line(str(U/RED),'gb')=='ASH, 4 badges, 14:05'
    (U/SAVE(GOLD)).write_bytes(filled(P.GS,[mon(2,152),mon(2,5,egg=True)],[255,1],300,59,[251])); assert t.save_line(U/GOLD,'gbc')=='ASH, 9 badges, 300:59'
    (U/SAVE(CRY)).write_bytes(filled(P.CRYSTAL,[mon(2,152)],[1,0],1,0)); assert t.save_line(U/CRY,'gbc')=='ASH, 1 badge, 1:00'
    (U/RS).write_bytes(b'\0'*0x8000); assert t.save_line(U/RED,'gb')=='' and t.about_save(U/RED,U/'nothing') is None
@pytest.mark.parametrize('linked',[True,False])
def test_put_back_and_undo(t,linked):
    U=t.U; old=filled(P.RBY,[mon(1,25)],[1],2,0); new=filled(P.RBY,[mon(1,26)],[3],5,0); (U/RS).write_bytes(old)
    if linked: t.insert(U/ST,U/RED,'gb')
    t.backup(U/RS,'gb/'+Path(RS).stem); (U/RS).write_bytes(new); auto=U/(RS[:-4]+'.state.auto'); auto.write_bytes(b'x')
    (t.BACKUPS/'gb'/Path(RS).stem/'20200101-000000-0.srm').write_bytes(b'\xff'*0x8000)           # an empty one isn't offered
    got=t.older_saves(U/RED,'gb'); assert [a['played'] for _,_,a in got]==['2:00'] and abs(got[0][1]-time.time())<60
    t.put_back(U/RED,'gb',got[0][0]); assert (U/RS).read_bytes()==old and not auto.exists()
    if linked: assert Path(str(U/ST)+'.sav').read_bytes()==old
    got=t.older_saves(U/RED,'gb'); assert [a['played'] for _,_,a in got]==['5:00']; t.put_back(U/RED,'gb',got[0][0]); assert (U/RS).read_bytes()==new
def test_put_back_the_oldest_of_twenty(t):
    U=t.U; d=t.BACKUPS/'gb'/Path(RS).stem; d.mkdir(parents=True); (U/RS).write_bytes(b'now'*100)
    for i in range(20): (d/f'20250101-0000{i:02}-0.srm').write_bytes(bytes([i,99])*100)
    got=t.older_saves(U/RED,'gb'); assert len(got)==20; t.put_back(U/RED,'gb',got[-1][0]); assert (U/RS).read_bytes().startswith(b'\0c')
def test_not_while_playing(t,monkeypatch):
    U=t.U; (U/RS).write_bytes(b'a'*100+b'b'); monkeypatch.setattr(t,'game_running',lambda:True)
    for f in (lambda:t.put_back(U/RED,'gb',U/RS),lambda:t.new_copy(U/RED,'gb','Page')):
        with pytest.raises(t.PakError,match='still running'): f()
def test_new_copy(t):
    U=t.U; (U/RS).write_bytes(b'mine'*100); folder=(U/RED).parent
    a=Path(t.new_copy(U/RED,'gb','Page')); assert a.name==f'{Path(RED).stem} (Page).gb' and a.read_bytes()==(U/RED).read_bytes() and t.copy_name(a)=='Page' and not t.save_file(a,'gb').exists()
    b=Path(t.new_copy(a,'gb',' Zach / 2 ',True)); assert b.name==f'{Path(RED).stem} (Zach 2).gb' and not t.save_file(b,'gb').exists()      # a copy of a copy, that has no save
    c=t.new_copy(U/RED,'gb','Rick',True); assert t.save_file(c,'gb').read_bytes()==b'mine'*100
    n=len(list(folder.iterdir()))
    for who,why in (('page','already is'),('USA','already means'),('Rev 1','already means'),('///','name first'),('','name first')):
        with pytest.raises(t.PakError,match=why): t.new_copy(U/RED,'gb',who)
    left=U/'saves/gb'/f'{Path(RED).stem} (Gone).srm'; left.write_bytes(b'x')
    with pytest.raises(t.PakError,match='already is a save'): t.new_copy(U/RED,'gb','Gone')
    assert len(list(folder.iterdir()))==n
    z=folder/'Zipped (USA).zip'
    with zipfile.ZipFile(z,'w') as f: f.write(U/RED,'Zipped (USA).gb')
    d=Path(t.new_copy(z,'gb','Page')); assert d.name=='Zipped (USA) (Page).gb' and d.read_bytes()==(U/RED).read_bytes()
def test_lineups(m):
    t=m; r=setup(t); U=t.U; n=str(U/ST); now=t.lineup_now(n); assert len(now)>=3
    t.save_lineup('Family',now); t.save_lineup('Two',{'1':now['2'],'2':now['1']}); t.save_lineup('Alone',{'3':now['1']})
    t.use_lineup(n,now2:={'1':now['2'],'2':now['1']}); assert t.lineup_now(n)==now2                                          # players 1 and 2 swap
    t.use_lineup(n,now); assert t.lineup_now(n)==now
    t.use_lineup(n,{'3':now['1']}); assert t.lineup_now(n)=={'3':now['1']}; t.use_lineup(n,now); assert t.lineup_now(n)==now
    t.eject(n); assert not t.lineup_now(n); t.use_lineup(n,now); assert t.lineup_now(n)==now                                    # also when nothing was in
    with pytest.raises(t.PakError,match='nothing was changed'): t.use_lineup(n,{'1':now['2'],'2':['/gone.gb','gb']})
    assert t.lineup_now(n)==now; t.delete_lineup('Two'); assert [x['name'] for x in t.load_state()['lineups']]==['Alone','Family']
def test_pokedex(t):
    U=t.U; gb=t.scan_gb(); (U/RS).write_bytes(filled(P.RBY,[mon(1,25)],[0],1,0,range(1,151))); (U/SAVE(GOLD)).write_bytes(filled(P.GS,[mon(2,152)],[0],1,0,[152,151],box=[mon(2,16),mon(2,3)]))
    dex=t.pokedex(gb); assert {s['version'] for s in dex['saves']}=={'Red','Gold'} and 'Crystal' in dex['versions']
    red,gold=[next(i for i,s in enumerate(dex['saves']) if s['version']==v) for v in ('Red','Gold')]
    rows=t.dex_rows(dex,red); assert len(rows)==151 and [r for r in rows if not r[2]]==[(151,'Mew',False,'Only from events')]
    rows={r[0]:r for r in t.dex_rows(dex,gold)}; assert len(rows)==251 and rows[25][3].endswith('party: use Move Pokémon') and rows[152][2] and not rows[16][2]     # in a box, but not registered
    assert rows[246][3]=='Mt. Silver' and rows[251][3]=='Only from events' and rows[144][3]=='Red: Seafoam Islands' and rows[227][3].startswith(('Crystal: Route 45','Silver: Route 45'))
    rows={r[0]:r for r in t.dex_rows(dex)}; assert sum(r[2] for r in rows.values())==152 and rows[246][3]=='Gold: Mt. Silver' or rows[246][3].endswith('Mt. Silver')
    assert t.dex_rows({'saves':[],'versions':[]})==[]
def test_where():
    lacking=lambda v:{NAMES[i+1] for i,w in enumerate(pokewhere.WHERE[v]) if not pokewhere.PLACES[w]}
    assert lacking('Red')=={'SANDSHREW','SANDSLASH','VULPIX','NINETALES','MEOWTH','PERSIAN','BELLSPROUT','WEEPINBELL','VICTREEBEL','MAGMAR','PINSIR','MEW'}
    assert lacking('Blue')=={'EKANS','ARBOK','ODDISH','GLOOM','VILEPLUME','MANKEY','PRIMEAPE','GROWLITHE','ARCANINE','SCYTHER','ELECTABUZZ','MEW'}
    assert lacking('Silver')-lacking('Gold')=={'MANKEY','PRIMEAPE','GROWLITHE','ARCANINE','SPINARAK','ARIADOS','GLIGAR','TEDDIURSA','URSARING','MANTINE'}
def screen(t,monkeypatch,size):
    monkeypatch.setenv('SDL_VIDEODRIVER','dummy'); sys.modules.pop('app',None); import pygame,app
    pygame.display.init(); pygame.font.init(); t.set_options(asked_pictures=True); a=app.App(pygame.display.set_mode(size)); wait(a); return a
def wait(a):
    while a.busy:
        while not a.result: time.sleep(.005)
        a.finish_job()
    a.draw()
def go(a,*acts):
    for x in acts: a.act(x); wait(a)
def label(a,text):
    p=a.pages[-1]; p['sel']=[i[0] for i in p['items']].index(text); go(a,'ok')
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_every_screen_with_a_pad(m,monkeypatch,size):
    t=m; r=setup(t); U=t.U; a=screen(t,monkeypatch,size); a.sel=next(i for i,g in enumerate(a.n64) if g['path']==str(U/ST))
    go(a,'alt'); titles=[i[0] for i in a.pages[-1]['items']]; assert {'Game Boy saves','Pokédex','Lineups','Move Pokémon','Report a problem'}<=set(titles)
    label(a,'Lineups'); go(a,'ok'); assert a.naming; go(a,'guide'); assert a.dialog; go(a,'ok')
    for x in 'fam': a.type_letter(x)
    go(a,'guide'); assert not a.naming and t.load_state()['lineups'][0]['name']=='Fam' and len(a.pages[-1]['items'])==2
    label(a,'Fam'); go(a,'ok'); assert not a.pages and not a.dialog
    go(a,'alt'); label(a,'Game Boy saves') if any(t.save_file(x['path'],x['system']).exists() for x in a.gb) else a.pages.clear()
    a.pages.clear(); go(a,'ok','right','right','right'); p=a.picker; assert p['player']==4; p['sel']=next(i for i,x in enumerate(p['items']) if x.get('path')==str(U/RED)); go(a,'guide'); label(a,'New copy')
    go(a,'down','up','right','left'); a.naming['text']='Page'; go(a,'guide'); assert a.dialog; go(a,'ok')
    assert t.copy_name(t.lineup_now(U/ST)['4'][0])=='Page' and a.picker and not a.pages; go(a,'back','back'); 
    a.running=True; go(a,'alt'); label(a,'Move Pokémon'); assert not a.pages; a.dialog=None; a.mover=None; go(a,'alt'); label(a,'Report a problem'); assert a.report and not a.pages
    go(a,'ok'); a.type_letter('x'); assert a.report['text']=='X'; go(a,'back','back'); assert not a.report
@pytest.mark.parametrize('size',[(1280,720),(640,480)])
def test_kid_mode(m,monkeypatch,size):
    t=m; r=setup(t); U=t.U; n=str(U/ST); cfg=U/'system/configs/emulationstation/es_settings.cfg'; cfg.parent.mkdir(parents=True,exist_ok=True)
    say=lambda mode:cfg.write_text(f'<?xml version="1.0"?>\n<config>\n\t<string name="UIMode" value="{mode}" />\n\t<string name="UIMode_passkey" value="aaaba" />\n</config>\n')
    assert not t.kid_mode()                                    # no such file
    for mode in ('Full','Kiosk','Basic'): say(mode); assert not t.kid_mode()
    say('Kid'); assert t.kid_mode(); now=t.lineup_now(n); t.save_lineup('Family',now); t.set_options(region='USA',japan_extras=False); keep=lambda:{k:v for k,v in t.load_state().items() if k not in ('links','restart')}
    monkeypatch.setattr(t,'needs_restart',lambda *x:True); a=screen(t,monkeypatch,size); a.sel=next(i for i,g in enumerate(a.n64) if g['path']==n); before=keep(); text=lambda:{b[0] for b in a.buttons}
    a.newer='99.0.0'; a.offer_update(); t.set_options(asked_pictures=False); a.refresh(); a.offer_pictures(); assert not a.dialog and not a.restart; t.set_options(asked_pictures=True); a.refresh()
    for x in ('guide','report','r1','restart','japan','left','right'): go(a,x); assert not (a.guide or a.report or a.dialog or a.pages or a.picker) and a.region=='USA'
    # swapping, for every player
    go(a,'ok'); p=a.picker; import app; assert app.REAL not in p['items']; loaded=list(t.load_state()['links'][n]['loaded']); go(a,'guide','japan'); assert not a.pages and t.load_state()['links'][n]['loaded']==loaded
    go(a,'right'); assert p['player']==2; p['sel']=next(i for i,x in enumerate(p['items']) if x.get('path')==str(U/RED)); go(a,'ok'); assert t.lineup_now(n)['2'][0]==str(U/RED); go(a,'eject'); assert '2' not in t.lineup_now(n); go(a,'back')
    # three tools and nothing else
    go(a,'alt'); assert [i[0] for i in a.pages[-1]['items']]==['Pokédex','Move Pokémon','Lineups']
    label(a,'Lineups'); label(a,'Family'); assert [o[0] for o in a.dialog['options']]==['Plug them in','Cancel']; go(a,'ok'); assert t.lineup_now(n)==now and not a.pages
    go(a,'alt'); label(a,'Lineups'); go(a,'ok'); a.naming['text']='Family'; go(a,'guide'); assert a.dialog['title']=='Pick another name'; go(a,'ok'); a.pages.clear(); a.naming=None
    (t.save_file(now['1'][0],now['1'][1])).write_bytes(save(P.RBY,[mon(1,25)])); go(a,'move'); assert not a.report; a.dialog=a.mover=None
    zipped=next(g for g in a.library if g['archive'] and g['rule']); a.picker={'game':zipped,'note':'','right':a.gb,'items':[a.gb[0]],'sel':0,'top':0,'all':False,'several':False,'player':1}; a.pick(); assert a.dialog['title']=='Ask a grown-up'; a.draw(); go(a,'ok'); a.picker=None
    assert keep()==before                                      # every setting is as it was
    say('Full'); a.refresh(); assert not a.kid and a.restart; go(a,'guide'); assert a.guide; go(a,'back','alt'); assert len(a.pages[-1]['items'])>6
def test_older_and_dex_screens(t,monkeypatch):
    U=t.U; old=filled(P.RBY,[mon(1,25,30,'SPARKY')],[1],2,0,[25]); (U/RS).write_bytes(old); t.backup(U/RS,'gb/'+Path(RS).stem); (U/RS).write_bytes(filled(P.RBY,[mon(1,26)],[3],5,0,[26]))
    a=screen(t,monkeypatch,(960,600)); go(a,'alt'); label(a,'Game Boy saves'); a.pages[-1]['sel']=next(i for i,x in enumerate(a.pages[-1]['items']) if 'badge' in x[1]()); go(a,'ok'); label(a,'Put back an older save')
    assert a.pages[-1]['items'][0][0].startswith(('Today','Yesterday')) and '2:00' in a.pages[-1]['items'][0][1]; go(a,'ok'); assert a.dialog['sel']==1; go(a,'left','ok'); assert (U/RS).read_bytes()==old and len(a.pages)==3
    label(a,'Pokédex'); p=a.pages[-1]; assert p['count']==(1,151) and len(p['items'])==150; go(a,'alt'); assert len(p['items'])==151; go(a,'right','pgdn','down','back','back','back','back'); assert not a.pages and a.running
def test_copies_are_told_apart(t,monkeypatch):
    U=t.U; (U/RS).write_bytes(save(P.RBY,[mon(1,25),mon(1,1)])); rom=t.new_copy(U/RED,'gb','Page',True)
    assert {'Pokemon - Red Version','Pokemon - Red Version (Page)'}<={g['name'] for g in t.pokemon_games(t.scan_gb())}
    a=screen(t,monkeypatch,(1280,720)); long='Pokemon - Yellow Version - Special Pikachu Edition (Page)'
    for w in (160,200,300): x=a.fit(long,17,w,True); assert x.endswith('… (Page)') and x.startswith('Pok') and a.width(x,17,True)<=w
    assert a.fit(long,17,2000,True)==long and a.fit(long,17,60,True).endswith('…') and a.fit('Short (Page)',17,300,True)=='Short (Page)' and a.fit('Long ('+'x'*80+')',17,200).endswith('…')
    a.pick_link(None); rows=lambda:[i[0] for i in a.pages[-1]['items']]; names=rows(); have={x['name'] for x in a.gb if t.save_file(x['path'],x['system']).exists()}
    assert {'Pokemon - Red Version','Pokemon - Red Version (Page)'}<=have and set(names[:len(have)])==have and len(names)==len(a.gb)>len(have)
    a.pages[-1]['sel']=0; go(a,'ok'); assert rows()==names[1:]
@pytest.mark.parametrize('every',[False,True])
def test_new_copy_shows_at_once(t,monkeypatch,every):
    U=t.U; a=screen(t,monkeypatch,(1280,720)); a.sel=next(i for i,g in enumerate(a.n64) if g['path']==str(U/ST)); go(a,'ok'); p=a.picker; assert not t.load_state()['links'] and not p['several']
    if every: a.show_all(); p=a.picker
    p['sel']=next(i for i,x in enumerate(p['items']) if x.get('path')==str(U/RED)); go(a,'guide'); label(a,'New copy'); a.naming['text']='Page'; go(a,'guide','ok')
    p=a.picker; assert p['items'][p['sel']]['name'].endswith('(Page)') and p['all']==every and not a.pages and not t.load_state()['links']
