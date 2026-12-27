<p align="center"><img src="images/icon.png" width="220" alt="TPak2Game icon: an N64-style and a Game Boy-style cartridge with arrows going both ways"></p>

# TPak2Game

Plug your Game Boy games into your N64 games on [Batocera](https://batocera.org), the way the Transfer Pak did, and
keep one save between them. Play Pokémon Red on the Game Boy, open Pokémon Stadium with the same team, then go
straight back.

![The main screen](images/main.png)

> **New and lightly tested.** The syncing has automated tests, but only on a simulated Batocera drive so far. Copy your
> `saves` folder somewhere safe before you start.

## Install

Connect to Batocera with [SSH](https://wiki.batocera.org/access_the_batocera_via_ssh) and run:

```
curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh | bash
```

No SSH? Copy [`install.sh`](https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh) to `roms/ports`, update the
game list and start **install** from Ports.

It installs to `/userdata/system/add-ons/tpak2game`. After that TPak2Game is in the F1 menu, under Applications. Run it
again to update: your links, saves and backups are kept.

## Use

1. Choose an N64 game, then the Game Boy game to put in it. Only games that work together are listed.
2. Play either game from its usual menu.
3. To swap cartridges later without the app, restart the menu once when the app offers to. From then on, the N64 game has
   **Game Boy Cartridge** in its Advanced Game Options.

Works with a gamepad, a keyboard or a mouse.

| Pad | Key | |
|---|---|---|
| Right / bottom button | Enter / Esc | Choose / go back |
| Top button | Del | Eject; load or unload a cartridge in the list; get pictures in the guide (P) |
| Left / right | ← → | Change region |
| Select | J | Show Japan-only games too |
| Start | G | Game guide |
| L1 | M | Move Pokémon |

## What it does

- **One save, shared.** The N64 game's cartridge is a symlink to the save the Game Boy emulator uses. On drives without
  symlinks (exFAT, NTFS) it copies the save both ways around every game instead.
- **Several cartridges per game.** Every matching game you own is loaded for swapping, and you can untick any. Pick one in
  the N64 game's Advanced Game Options and it's plugged in when the game starts. Only Transfer Pak games get the option.
- **Backups.** Up to 20 older copies of each linked save. If Pokémon Stadium closes halfway through saving, the last good
  save is put back.
- **Regions.** Shows games for the USA, Europe or Japan.
- **Game guide.** Every pairing, what it unlocks, and which ones you own.
- **Cartridge pictures.** Uses the cartridge pictures in your library, and can get missing ones from
  [ScreenScraper](https://www.screenscraper.fr). Games without one get a plain drawn cartridge.

![The game guide](images/guide.png)

![Choosing and loading cartridges](images/choose.png)

It only reads your `gamelist.xml` files. In your ROM folders it adds two links beside each linked N64 game, and an
unpacked copy if that game was zipped (it asks first). Eject removes the links and puts the game's settings back.

## Real cartridges

![The real cartridge screen](images/real.png)

With a real Transfer Pak you can copy a cartridge's save to Batocera, put it back, and play live from it. In the
cartridge list of any N64 game, choose **Real cartridge**.

**You need one of these adapters from [raphnet-tech.com](https://www.raphnet-tech.com)**, plus an N64 controller and a
Transfer Pak:

- [Dual N64 controller to USB adapter](https://www.raphnet-tech.com/products/dual_n64_to_usb_adapter/index.php)
- [N64 to USB adapter V3](https://www.raphnet-tech.com/products/n64_usb_adapter_gen3/index.php)
- [N64/GameCube to USB adapter V3](https://www.raphnet-tech.com/products/gcn64_usb_adapter_gen3/index.php)

Older raphnet models and other brands can't reach the pak.

> **Not tried with real hardware yet.** It has only been tested against simulated cartridges. Start with a cartridge whose
> save you can afford to lose.

- **Copy save to computer** only reads the cartridge. The save that was on the computer goes to backups.
- **Put save on cartridge** first copies the cartridge's own save to backups, then writes and checks the new one. It
  asks again if the cartridge changed since this computer last saw it, for example on a real Game Boy.
- **Play live** reads the cartridge when that N64 game starts and writes your progress back when you quit. It isn't written
  while you play, so leave everything plugged in until you're back in the menu. Without the cartridge, the game uses the
  save on the computer, and the cartridge catches up next time.
- **Copy game to computer** is offered when you don't have the game yet, because the emulator needs it.

The controller doesn't respond while a cartridge is being read or written. The clock in games like Pokémon Gold isn't
copied. Cartridges with ordinary Game Boy chips (MBC1, MBC2, MBC3, MBC5) and the Game Boy Camera are covered, but the
Camera can't be played live. Live play needs a drive that can run scripts, so not exFAT or NTFS.

Adapter firmware is updated on a PC, with raphnet's
[adapter manager](https://www.raphnet.net/programmation/gcn64tools/index_en.php).

## Move Pokémon

![Moving Pokémon between two saves](images/move.png)

Press **L1** (or M) on the main screen to move Pokémon between your Game Boy saves, with no link cable. Two games are shown
side by side: pick a Pokémon and it goes to the party or box that's open on the other side. The next time you start either
Game Boy game and choose Continue, it's there. Pokémon Stadium uses the same saves.

> Save inside both games and close them first, and **don't load an old save state afterwards**. It brings back the old save,
> and the moved Pokémon can be lost or doubled.

- Works between Red, Blue, Yellow, Gold, Silver and Crystal, but not with Japanese or Korean versions.
- From Gold, Silver or Crystal to the older games, only the first 151 Pokémon can go, with moves those games know. A held
  item can't go along.
- Pokémon that evolve by trading can evolve, if you want.
- Level, moves, nickname and original trainer stay as they are. As with any trade, the games treat it as someone else's
  Pokémon: it earns more experience, and may not obey without the right badges.
- Both saves are backed up first. If your games are on real cartridges, copy both saves here, move the Pokémon, then put both
  saves back.

## Good to know

- It uses **Mupen64Plus-Next**, which comes with Batocera 41 and later on nearly every device. The app switches only the
  games you link, because Batocera's default N64 emulator setup has no Transfer Pak.
- N64 ROMs must be unmodified: the emulator turns the pak on only for versions it knows.
- Use the games' own saves. Loading an old save state can overwrite newer progress.
- One cartridge at a time, in player 1's controller.
- GB Tower in Pokémon Stadium reportedly doesn't work in this emulator. Play from the Game Boy menu instead.
- GameCube isn't supported: Batocera's Dolphin is built without its Game Boy Advance link.

## How the menu option works

EmulationStation ties options to an emulator core, not to a game. So each N64 game with a cartridge gets its own entry in
the emulator list, such as `libretro: tpak pokemon stadium usa`. It starts the same Mupen64Plus-Next with the same options,
plus the cartridge choice. The entries are in two add-on files in `/userdata/system/configs/emulationstation`,
`es_systems_tpak2game.cfg` and `es_features_tpak2game.cfg`, and go away when you eject. If you have an add-on file of your own that
replaces the N64 emulator list, the option is left out and you can still swap in the app.

## Privacy

The app goes online only when you choose **Get them** for cartridge pictures. It then sends the file name, size and
checksums of the Transfer Pak games without a picture to ScreenScraper, through a small relay that holds the
ScreenScraper login ([its code](https://github.com/rmach89/ps5bato/blob/main/relay/worker.js)).

## If something goes wrong

The log is `/userdata/system/add-ons/tpak2game/tpak2game.log`, and backups are in `/userdata/system/add-ons/tpak2game/backups`.
Please attach the log when you [open an issue](https://github.com/rmach89/TPak2Game/issues).

To remove the app, eject every cartridge, turn off the `transfer_pak` service in Batocera's settings, and delete
`/userdata/system/add-ons/tpak2game`. Your saves stay where they are.

## For developers

Run `./install.sh` from a copy of this project on Batocera to install that copy. Tests: `python3 -m pytest tests`. The
picture tests also need Node and `TPAK_WORKER=/path/to/relay/worker.js`.
`TPAK_ES_LOADERS` can name programs that load the menu files with EmulationStation's own code.

## License and credits

GPL-2.0-or-later, see [LICENSE](LICENSE). Written with Claude.

- The list of N64 versions comes from the `mupen64plus.ini` in
  [Mupen64Plus-Next](https://github.com/libretro/mupen64plus-libretro-nx).
- Lettering: Titan One by Rodrigo Fuenzalida, under the SIL Open Font License
  ([license](app/title-font-license.txt)).
- How the raphnet adapters and the Transfer Pak are spoken to was learned from the published source of
  [raphnet's tools](https://github.com/raphnet/gcn64tools) and [Mupen64Plus](https://github.com/mupen64plus/mupen64plus-core).
  This app has its own code for it. Please don't send questions about this app to raphnet.
- Where Pokémon saves keep things, and the numbers in `pokedata.py`, come from the research of
  [pret](https://github.com/pret). The results were checked with [PKHeX](https://github.com/kwsch/PKHeX), which isn't included.
- Cartridge pictures: ScreenScraper and its contributors.

Not affiliated with or endorsed by Nintendo or raphnet technologies. Game and console names are used only to say what works with what. No games,
saves or cartridge pictures are included.
