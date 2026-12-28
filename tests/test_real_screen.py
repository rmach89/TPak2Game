import os,sys,time
from pathlib import Path
import pytest
from fake_pak import Bench,Cart,Pak,plug_in
from test_pak import gen1,t  # noqa: F401
from test_real import rom
@pytest.fixture
def screen(t,monkeypatch):
    monkeypatch.setenv('SDL_VIDEODRIVER','dummy'); import pygame,app; monkeypatch.setattr(app,'tpak',t); pygame.display.init(); pygame.font.init(); t.set_options(asked_pictures=True)
    a=app.App(pygame.display.set_mode((1280,720)))
    def wait():
        while a.busy:
            while not a.result: time.sleep(.005)
            a.finish_job()
        a.draw()
    a.wait=wait; wait(); a.sel=[g['name'] for g in a.n64].index('Pokemon Stadium'); return a
def begin(a,b,monkeypatch,t):
    plug_in(t.realpak,b,monkeypatch); a.open_real(a.game()); a.wait(); names=[i[0] for i in a.real['items']]; a.real['sel']=names.index('Copy game to computer'); a.act('ok'); assert 'games you own' in a.dialog['text']; a.draw(); a.act('ok'); a.wait()
def test_offers_the_save_after_the_game(t,screen,monkeypatch):
    a=screen; s=gen1(); begin(a,Bench(('n64',Pak(Cart(rom(0x13,3,8,b'HOMEBREW'),s)))),monkeypatch,t)
    new=Path(a.real['info']['rom'][0]); assert new.exists() and 'save too' in a.dialog['title'] and not t.save_file(new,'gb').exists()
    a.act('ok'); a.wait(); assert t.save_file(new,'gb').read_bytes()==s and a.dialog is None
def test_not_now(t,screen,monkeypatch):
    a=screen; begin(a,Bench(('n64',Pak(Cart(rom(0x13,3,8,b'HOMEBREW'),gen1())))),monkeypatch,t); a.act('back'); assert a.dialog is None and not a.busy and not t.save_file(a.real['info']['rom'][0],'gb').exists()
def test_game_without_a_save(t,screen,monkeypatch):
    a=screen; begin(a,Bench(('n64',Pak(Cart(rom(0x01,0,8,b'NOSAVE'),b'')))),monkeypatch,t); assert a.dialog is None and a.real['info']['rom']
