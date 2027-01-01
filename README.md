<p align="center"><img src="images/icon.png" width="220" alt="TPak2Game icon: an N64-style and a Game Boy-style cartridge with arrows going both ways"></p>

# TPak2Game

Plug your Game Boy games into your N64 games on [Batocera](https://batocera.org) or [HippOS](https://hippos-linux.org), the way the Transfer Pak did, and
keep one save between them. Play Pokémon Red on the Game Boy, open Pokémon Stadium with the same team, then go
straight back.

It has grown a little beyond that. It also handles **N64 accessories**, such as Memory Paks, the GB Tower and the Hey You, Pikachu! microphone,
and **Game Boy accessories**, such as the Printer, infrared and the 4-player adapter.

![The main screen](images/main.png)

> **New, and tried on one real Batocera 44 machine so far.** There, both Pokémon Stadiums, GB Tower, Mario Golf, Mario Tennis, Perfect Dark, a link
> cable trade and the Game Boy Printer worked, with virtual controllers. The rest is covered by automated tests only. Copy your `saves` folder somewhere safe before you
> start, and please [help test it](#help-test-it).
>
> **Using something marked *not tested yet*?** Please tell the developer how it went, also when it worked. In the app, press **R1** (or B), tick
> **I'm testing something nobody has confirmed yet**, pick what you tested, and press Send. Once someone confirms it, the mark goes.

> **Use your own games.** TPak2Game is for hardware and games that you own. We don't condone piracy. The app comes with no games, doesn't
> download any, and doesn't link to any. Please don't ask for them here.

## Install

Needs Batocera 42 or later, or [HippOS](#hippos).

Connect with [SSH](https://wiki.batocera.org/access_the_batocera_via_ssh) and run:

```
curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh | bash
```

No SSH? Copy [`install.sh`](https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh) to `roms/ports`, update the
game list and start **install** from Ports.

It installs to `/userdata/system/add-ons/tpak2game`. After that TPak2Game is in **Ports**, and in the F1 menu under Applications.
On HippOS it's on the desktop, and in the menu under Desktop Shortcuts.
(The Ports entry is new and not tried on a real machine yet.)

**Updates:** when you open the app and a newer version is out, it offers to update itself. Running the install command again
does the same. Your links, saves and backups are kept.

### HippOS

Run the same install command, then restart HippOS once. Nearly everything below works there too, with these differences:

- **GB Tower doesn't work on HippOS**, because it doesn't come with the graphics plugin (GLideN64) that GB Tower needs. Pokémon Stadium
  itself opens and gets its cartridges.
- Games for two or more players, the Bio Sensor and real controllers need a PC (x86_64).

> **New in 1.6, and not tried on a real HippOS machine yet.** It was tested with HippOS's own launcher and stand-in games. Please
> [say how it goes](https://github.com/rmach89/TPak2Game/issues).

## Which games work

Every N64 game below can use a Transfer Pak, and the app pairs each with its Game Boy games.

| N64 game | Game Boy games | What it does |
|---|---|---|
| Pokémon Stadium | Pokémon Red, Pokémon Blue, Pokémon Yellow | Battle with your own team, store and trade Pokémon, and win prize Pokémon to send back. |
| Pokémon Stadium 2 | Pokémon Red, Pokémon Blue, Pokémon Yellow, Pokémon Gold, Pokémon Silver, Pokémon Crystal | Battle and play minigames with your own team, move items, and get Mystery Gifts in Gold, Silver and Crystal. |
| Mario Golf | Mario Golf | Play as your Game Boy story characters. The experience they earn goes back with them. |
| Mario Tennis | Mario Tennis | Play as your Game Boy characters and take the experience back. Also unlocks characters and courts. |
| Perfect Dark | Perfect Dark | Unlocks four cheats straight away. |
| Mickey's Speedway USA | Mickey's Speedway USA | Unlocks Huey as a playable racer. |

<details>
<summary>Japanese games</summary>

| N64 game | Game Boy games | What it does |
|---|---|---|
| Pocket Monsters Stadium 2 | Pocket Monsters Red, Pocket Monsters Green, Pocket Monsters Blue, Pocket Monsters Yellow | Battle with your own team, and store and trade Pokémon. |
| Pocket Monsters Stadium Kin Gin | Pocket Monsters Red, Pocket Monsters Green, Pocket Monsters Blue, Pocket Monsters Yellow, Pocket Monsters Gold, Pocket Monsters Silver, Pocket Monsters Crystal | Battle and play minigames with your own team, and move items. |
| Mario Golf 64 | Mario Golf GB | Play as your Game Boy story characters. The experience they earn goes back with them. |
| Mario Tennis 64 | Mario Tennis GB | Play as your Game Boy characters and take the experience back. Also unlocks characters and courts. |
| Pocket Monsters Stadium | Pocket Monsters Red, Pocket Monsters Green, Pocket Monsters Blue, Pocket Monsters Yellow | The first Stadium, never released outside Japan. Battle with your own team. |
| Powerful Pro Yakyuu 6 | Power Pro Kun Pocket | Brings your Game Boy baseball players over. |
| Powerful Pro Yakyuu 2000 | Power Pro Kun Pocket 2 | Brings your Game Boy baseball players over. |
| Choro Q 64 2 | Choro Q Hyper Customable GB | Raises your car's top speed. |
| Nushi Tsuri 64 | Umi no Nushi Tsuri 2 | Brings your fishing notebook over and adds sea fish. |
| Nushi Tsuri 64: Shiokaze ni Notte | Kawa no Nushi Tsuri 4 | Brings your fishing notebook over. |
| Puyo Puyo~n Party | Pocket Puyo Puyo Sun | Unlocks gallery pictures. |
| Robot Ponkottsu 64 | Robot Ponkottsu, any version | Trade and battle with your Robopon, and get food items. |
| Super B-Daman: Battle Phoenix 64 | Super B-Daman: Fighting Phoenix | Brings items over. |
| Super Robot Taisen 64 | Super Robot Taisen: Link Battler | Shares character experience and unlocks units in both games. |
| Beast Wars Metals 64 | Kettou Transformers Beast Wars | Changes your starting health and energy, and can unlock Megatron X. |
| PD Ultraman Battle Collection 64 | Any Game Boy game | Each cartridge unlocks different characters. |

</details>

This list is the app's own Game Guide. It has not been checked by playing every pair.

## Accessories

What this app adds to Batocera, and what works there without it. "Real" means the actual accessory, through a
[raphnet adapter](#real-cartridges) with **Real controllers** turned on. Things marked *not tested yet* passed the app's own tests, but nobody has
reported using them for real.

### For the N64

| Accessory | Batocera by itself | With TPak2Game |
|---|---|---|
| **Transfer Pak**, player 1 | Only by renaming files and changing settings by hand | Pick a cartridge from a list, with one shared save |
| **Transfer Paks**, players 2 to 4 | No | Yes, on the N64 games with several cartridges. Tested in both Pokémon Stadiums |
| **GB Tower** in Pokémon Stadium | No | Yes, on a PC with Batocera |
| **Transfer Pak**, real | No | Copy, write back and play live *(not tested yet)* |
| **Controller Pak** (Memory Pak), emulated | Yes, one per game | Also move saves between games and files *(not tested yet)* |
| **Controller Pak**, real | No | Copy, write, and use in games *(not tested yet)* |
| **Rumble Pak**, emulated | Yes, with a gamepad that vibrates | The same |
| **Rumble Pak**, real | No | Yes *(not tested yet)* |
| **Bio Sensor** (Tetris 64) | No | Yes, with a steady pretend pulse *(not tested yet)* |
| **Voice Recognition Unit** (Hey You, Pikachu!) | No | Yes, with a microphone, on a PC *(not tested yet)* |
| **64DD disk with a cartridge** (F-Zero X Expansion Kit) | Only by renaming files by hand | Pick the disk from a list *(not tested yet)* |

**Other controllers.** Many unusual ones talk to the N64 exactly as a normal controller does, so they should work wherever a real N64
controller does. That goes for the ASCIIWHEEL 64, Hori Mini Pad 64, Tsuricon 64, The Glove by Reality Quest and the Dance Dance Revolution
dance pad. The **Densha de Go! 64** train controller does too, but its game only looks for it in port 3. With Real controllers on, plug
it in the second port of a dual adapter: the app puts it in port 3 for that game. Nobody has tried any of these with this app yet.

**Not possible:** the Capture Cassette and the SmartMedia cartridge of Mario no Photopi. No part of the emulators here knows them.

### For the Game Boy and Game Boy Color

These are under **Tools**, **Accessories**, **Game Boy accessories**, and need a PC (x86_64). [How to use them](#game-boy-accessories).

| Accessory | Batocera by itself | With TPak2Game |
|---|---|---|
| **Link cable** | Yes, but two different games need a text file made by hand | Pick two games, with their normal saves |
| **Game Boy Printer** | No | Printouts are saved as pictures |
| **Game Boy Camera** | The game runs | Takes photos with a webcam or a picture, prints them, and saves them as pictures *(not tested yet)* |
| **4-player adapter** | No | One game on up to four Game Boys *(not tested yet)* |
| **Infrared**, two players | No | Mystery Gift and other games, for Game Boy Color and the Hudson cartridges with infrared *(not tested yet)* |
| **Pokémon Pikachu 2** | No | Pick the gift you get in Pokémon Crystal *(not tested yet)* |
| **Tilt** cartridges (Kirby Tilt 'n' Tumble) | Depends on the emulator | With the left stick *(not tested yet)* |
| **Dance pad** (Dance Dance Revolution GB) | No | The four round buttons are arrows too *(not tested yet)* |
| **Barcode Boy** and the **Barcode Taisen** reader | No | Pick a card or type a barcode's numbers *(not tested yet)* |
| **Turbo File GB** (RPG Tsukuru) | No | Keeps its memory between games *(not tested yet)* |
| **Full Changer**, **Pocket Sakura**, **TV remotes**, **bright light** | No | Press a button to send the signal *(not tested yet)* |
| **Pocket Sonar** | No | It looks at a picture instead of a lake *(not tested yet)* |
| **Sewing machines** and the **WorkBoy** keyboard | No | Shows the stitches; type on a normal keyboard *(not tested yet)* |

**Not possible:** the Mobile Adapter GB, because Nintendo's servers for it closed long ago. The GB Kiss Link and a few toys for a single game aren't
included. Super Game Boy borders and colors already work in Batocera's own emulators.

## Use

1. Choose an N64 game, then the Game Boy game to put in it. Only games that work together are listed.
2. Play either game from its usual menu. For Pokémon Stadium, save in a Pokémon Center first, or it shows a warning.
3. To swap cartridges later without the app, restart the menu once. The app offers it. From then on, the N64 game has
   **Game Boy Cartridge** in its Advanced Game Options.

![Swapping the Game Boy cartridge in Pokémon Stadium's Advanced Game Options](images/menu.png)

*The cartridge option in Batocera's own menu, on a real machine.*

### Up to 4 players

![A cartridge for each player](images/players.png)

In both Pokémon Stadiums, Mario Golf and Mario Tennis, every player can have a cartridge. Plug in player 1's first, then open
**Change cartridge** and press left or right to go to the next player. Players 2 to 4 are in Advanced Game Options too.
**Eject** asks whose cartridge comes out. In a player's list, **No cartridge** does the same.

![Players 1 to 4 in Pokémon Stadium's Advanced Game Options](images/menu-players.png)

*All four players in Batocera's own menu, on a real machine.*

![Pokémon Stadium's Game Pak Check showing four cartridges](images/stadium-players.png)

*Pokémon Stadium reading four cartridges on that machine. Players 2 to 4 are renamed copies of one save, made for a test.*

**Everyone needs a copy of their own**, because two players can't share a save. The app makes them: in a player's list, go to the
game, press **Start** (or G) for **More**, choose **New copy** and type a name. `Pokemon Blue (Page).gb` is made and goes straight
into that player's pak, with a new game or a copy of your save. You can also copy and rename the file yourself.

Each copy is a game of its own with its own save. If it isn't in the Game Boy list, choose **Update Gamelists** in Batocera's
Game Settings.

**Lineups** remember who has which cartridge. Keep one as "Family Night", and next time it plugs them all in at once. They're under
**Tools**, and under **More** in the cartridge list.

**Is a ROM hack missing from the cartridge list?** Choose **More**, then **My game isn't listed**, to pick from all your Game Boy games.

![Lineups](images/lineups.png)

Mario Golf and Mario Tennis with two or more cartridges open in Batocera's standalone Mupen64Plus instead of RetroArch,
because RetroArch's version has room for only one. With one cartridge nothing changes for them.

> **Tested so far:** on one real machine, both Pokémon Stadiums played a full two-player battle, each side with its own team, and showed
> four trainers from four cartridges. Battles with three or four players, and Mario Golf and Mario Tennis with several players, haven't been tried.

### GB Tower

![Pokémon Yellow playing inside Pokémon Stadium's GB Tower](images/gb-tower.gif)

*Pokémon Yellow inside Pokémon Stadium, on a real machine.*

**GB Tower works in Pokémon Stadium**: play your Game Boy game inside Stadium, with the same save. On a PC (x86_64), both Pokémon
Stadiums open in a newer Mupen64Plus that comes with this app, because the ones in Batocera can't run GB Tower yet. One player,
four players and GB Tower all use it. Batocera's own emulators aren't changed, and other N64 games don't use it.

- Stadium's own save goes along by itself, both ways. Save states from RetroArch don't, but they still open there.
- **If Stadium is slow**, set **GB Tower** to **Off** in its Advanced Game Options. One player then uses RetroArch, as before.
- On other devices, such as a Raspberry Pi, everything stays as it was and GB Tower doesn't work.

**Playing faster.** Stadium has faster Game Boys to unlock:

| | Doduo Tower (2× speed) | Dodrio Tower (3×, or 4× for the older games in Stadium 2) |
|---|---|---|
| Pokémon Stadium | Win the Poké Cup or the Prime Cup in Round 1 | Win both |
| Pokémon Stadium 2, with Red, Blue or Yellow | Finish the Gym Leader Castle or all the cups in Round 1 | Finish both |
| Pokémon Stadium 2, with Gold, Silver or Crystal | The same, in Round 2 | Finish both |

You can also hold **F** on a keyboard to run the whole N64 faster.

> **New in 1.3.** Tested on one real machine with both Pokémon Stadiums (USA), Pokémon Red and Pokémon Yellow.

### Link cable

Trade and battle between two of your Game Boy games on one screen, with a controller each. Choose **Link cable** in Tools, pick two games, then
start the pair from **Game Boy (2 Players)** in the main menu.

![Pairs of games for the link cable](images/link.png)

- Both games use your normal saves, and both saves are backed up each time.
- Everyone needs a game with a save of its own. **New copy** makes one. Games that have a save come first in the list.
- Save in both games before you quit.

> **New in 1.7.** It uses TGB Dual, which comes with Batocera. On one real machine, two copies of Pokémon Yellow traded and both saves kept it. Battles
> and Gold, Silver or Crystal haven't been tried.

### Game Boy accessories

![The list of Game Boy accessories](images/gameboy-accessories.png)

Choose **Accessories** in Tools, then **Game Boy accessories**. Pick an accessory and a game, and it opens right there. It uses the game's normal
save, which is backed up first, and what you do is there when you play it from the usual menu.

**Or start it from the game list.** Open a Game Boy or Game Boy Color game's Advanced Game Options and set **Accessory** to the Printer, for example. From then
on that game starts with it. Set it back to Auto to play as usual. **New in 1.8.1.** Leave the options with Back, not Start, or Batocera may not keep the choice.

- The list has the accessories that at least one of your games is known to use, so not every one suits every game.
- If something else is needed, such as player 2's game or a barcode, you're asked when the game starts.
- Set for a whole system instead of one game, it only goes to games that are known to use it.
- The option appears once you've opened the app and closed it again. If it doesn't, restart the menu once.

![A Game Boy game with its printout coming up at the side](images/printer.png)

*The Printer: each printout goes to your Screenshots. This is a test cartridge made for the app.*

| Pad | Key | |
|---|---|---|
| Right / bottom button | X / Z | A / B |
| Start / Select | Enter / Right Shift | Start / Select |
| L1 or R1 | Tab | The accessory's button: swipe the card, send the gift |
| Select + Start | Esc | Menu: keep playing, another card or gift, quit |

- **Infrared** needs two games with saves of their own. **New copy** makes a second one.
- **The 4-player adapter** needs a controller for everyone. All four play the same game, and only player 1's progress is saved.
- **The Camera** uses a webcam, or any picture in your Screenshots folder. **Camera photos** then saves the album as pictures.
- **Gold, Silver and Crystal** keep the right time, also when you go back and forth.

![Four linked Game Boys on one screen](images/four-game-boys.png)

*Four linked Game Boys, with the same test cartridge.*

Your other Game Boy games keep using Batocera's own emulators. The accessories run in a copy of [GBE+](https://github.com/shonumi/gbe-plus) that comes with
this app. GitHub checks every week whether there's a newer one, but you only get it with an update of this app.

> **New in 1.8.** The Printer was tested with Pokémon Yellow on one real machine. Infrared, 4 players and the Camera were only tested with small cartridges made for that.
> The rest follows GBE+'s research on the real accessories. Please [say how it goes](#report-a-problem-or-a-test).

### Hey You, Pikachu!

This game needs its own microphone. With the American version in your library, **Accessories** in Tools has a page that lets it use your computer's microphone.
**Try the microphone** checks yours first. Then start the game as usual, and hold the talk button while you speak.

- It understands the words the game asks for at that moment, up to 256 at a time, spoken in English.
- What you say is understood on your computer. Nothing is stored or sent.
- It needs a PC (x86_64), and Hey You, Pikachu! mustn't be zipped.

> **New in 1.7 and experimental.** It was tested with recorded computer voices through the emulator's own voice unit, not with the game itself.

### Kid mode

When the game menu is in its **Kid** mode (System Settings, User Interface Mode), the app keeps to what's safe for a child. It follows the
menu by itself, so there's nothing to turn on here.

![The main screen in Kid mode](images/kid-mode.png)

- **They can** plug in, swap and take out cartridges, for players 1 to 4, switch to a real cartridge with **Play live**, and use three tools: the **Pokédex**, **Move Pokémon** and **Lineups**.
- **They can't** change the region, open the guide, unpack zipped games, load or unload cartridges for the menu's own list, copy a real
  cartridge's game or save, copy or put back saves, delete or replace a lineup, update the app or restart the menu. The other tools are hidden.
- **Play live writes to the real cartridge** when the N64 game closes, and that's still [experimental](#real-cartridges). Its game must be on this computer first,
  so copy it in Full mode.
- **Everything you set up before stays on**, such as real controllers, loaded cartridges and lineups. Set up new games in the Full mode first.
- In Kid mode, the menu only lists games marked for kids. To show TPak2Game there, open its options in Ports while in Full mode, edit its
  information and turn on **Kidgame**. Do the same for the N64 and Game Boy games they may play.

> **New in 1.10 and not tried on a real machine yet.** How Kid mode is recognised was checked against Batocera's source code. It should be the
> same on HippOS, but nobody has checked.

### Tools

![The Tools page](images/tools.png)

Press the **left button** (or A) on the main screen. Everything that plugs in is together under **Accessories**.

- **Help** shows how to do things, step by step. **New in 1.8.**

- **Game Boy saves** shows what's in a Pokémon save: trainer, badges, play time, Pokémon caught and the team. Works with Red, Blue,
  Yellow, Gold, Silver and Crystal, but not the Japanese versions. You can also make a copy for someone here.
- **Put back an older save.** Pick a game under Game Boy saves. The app keeps up to 20 older copies of each linked save, and shows the
  date and what's in them. The save from now is kept too, so you can undo it.
- **Pokédex** lists what you're still missing and where to get it, for one save or all of them together. If another save has it, it says
  which box it's in, so you can bring it over with Move Pokémon.
- **Set the clock** is on the page of a Gold, Silver or Crystal save, for when the game thinks it's another day or time. The game asks for the
  day and time itself the next time you choose Continue.
- **Celebi event** is on the page of a Pokémon Crystal save. It switches on the GS Ball event, which only Japan got at the time, the same way
  Nintendo's 3DS version did. **New in 1.7.**
- **64DD disks**, under Accessories, puts a disk with a cartridge that takes one. It shows up when there's a `.ndd` file in `roms/n64dd`. You need your own copy of
  the 64DD's ROM, as `bios/64DD_IPL.bin`. **New in 1.7.**
- **Camera photos**, under Accessories, saves the photos of a Game Boy Camera save as pictures, in your Screenshots. **New in 1.6.**
- **Cartridge pictures** also puts the pictures that this app got in the game menu's own list (`gamelist.xml`), so themes can show them. It's off until you
  turn it on, only fills in games without a cartridge picture, and changes nothing else. **New in 1.8** *(not tested yet)*.
- **Memory Paks**, **Real controllers** and the **Bio Sensor**: see below.
- **Lineups**, **Move Pokémon** and **Report a problem** are here as well.

![The Help page](images/help.png)

![Older saves with what's in them](images/older.png)

![The Pokédex, with where to find each Pokémon](images/pokedex.png)

> **New in 1.4**, and covered by automated tests only. The Pokédex names one good place for each Pokémon, not every place.

### Memory Paks

Batocera gives every N64 game a Memory Pak (or Controller Pak) of its own, and saving to it just works. This is for moving those saves:

- **Copy a real Memory Pak** to a file, or **write** a file on a real one. That needs one of the adapters under
  [Real cartridges](#real-cartridges), with the Memory Pak in the N64 controller.
- **Put it in a game**, for any of the four players. The old one is kept as a file if it had saves.
- **Move or copy one save** from any Memory Pak to any other: a file, a game's or a real one. **New in 1.6.**
- **Take one out of a game**, to keep it or to put it on a real pak.

Files are in `/userdata/system/add-ons/tpak2game/memory-paks`. You can add your own there: `.mpk`, or `.n64` from a DexDrive.

![Memory Paks, with the saves on one](images/memory-paks.png)

Many N64 games save on their own cartridge instead. Those saves aren't on a Memory Pak, and the app can't copy them from a real cartridge.

> **New in 1.5.** Reading and writing real Memory Paks is **experimental**: it has only been tested against a simulated one.

### Real controllers

With a [raphnet adapter](#real-cartridges), N64 games in Mupen64Plus can read real N64 controllers directly, with their exact stick range and
whatever pak is in them. Turn it on under Tools, **Accessories**, **Real controllers**. The same page has a test for each controller and the adapter's lag setting.

![Checking four real controllers](images/controllers.png)

- **All four players** work, with two dual adapters.
- **To quit a game**, hold **L + Z + Start** on any controller for 3 seconds.
- Games with a cartridge plugged in through the app keep using Batocera's controllers.

> **New in 1.6 and experimental:** tested against pretend adapters only, because the developer doesn't own one yet.

### RetroAchievements

RetroArch does achievements itself. Games that the app opens in Mupen64Plus instead (GB Tower, several players, the Bio Sensor and real
controllers) now get them too. It uses the login and the switch in Game Settings.

- You hear a sound when you earn one. What you earned is shown when you're back in the menu, not during the game.
- **Hardcore works with one player.** When hardcore is on in Batocera, Pokémon Stadium opens in RetroArch by itself, because RetroAchievements only
  counts hardcore from emulators it has checked. GB Tower doesn't work there. To use it anyway, set **GB Tower** to **On** in the game's Advanced
  Game Options.
- **In Mupen64Plus they count as casual**, also when hardcore is on: GB Tower, several players, the Bio Sensor and real controllers.

> **New in 1.6.** Tested with a stand-in for the RetroAchievements site, not with a real account yet.

### Bio Sensor

Tetris 64 came out only in Japan, with a clip that felt your pulse. With Tetris 64 in your library, **Accessories** in Tools has a switch for the
emulator's pretend one, so you can play Bio Tetris. The pulse is always 64. It uses Mupen64Plus, and Tetris 64 has no Memory Pak
while it's on.

> **New in 1.5.** The emulator plugs the sensor in, but nobody has tried it with Tetris 64 itself yet.

### Controls

Works with a gamepad, a keyboard or a mouse. On a keyboard, move around with the **arrow keys** (not WASD).

| Pad | Key | |
|---|---|---|
| Up / down | ↑ ↓ | Move through the list |
| Left / right | ← → | Change region (main screen and guide), change player (cartridge list), change save (Pokédex), switch sides (Move Pokémon), pick a button (pop-ups) |
| Right button | Enter or Space | Choose |
| Bottom button | Esc or Backspace | Go back |
| Top button | Del | Eject; in the cartridge list, take out the selected player's cartridge |
| Top button | P | Get pictures (guide); switch to another game (Move Pokémon) |
| Left button | A | Tools (main screen); show all Pokémon or only the missing ones (Pokédex) |
| | R | Restart the game menu, when the app offers it. It's in Tools too |
| L1 / R1 | Page Up / Page Down | Jump through a long list; change box (Move Pokémon) |
| L1 | M | Move Pokémon (from the main screen) |
| Select | J | Show Japan-only games too; load or unload a cartridge in the list |
| R1 | B | Report a problem (from the main screen) |
| Start | G | Game Guide (main screen); More, for the selected cartridge (cartridge list) |

## What it does

- **One save, shared.** The N64 game's cartridge is a symlink to the save the Game Boy emulator uses. On drives without
  symlinks (exFAT, NTFS) it copies the save both ways around every game instead.
- **Several cartridges per game.** Every matching game you own is loaded for swapping, and you can untick any. Pick one in
  the N64 game's Advanced Game Options and it's plugged in when the game starts. Only Transfer Pak games get the option.
- **Backups.** Up to 20 older copies of each linked save. If Pokémon Stadium closes halfway through saving, the last good
  save is put back by itself. You can put any of them back under [Tools](#tools).
- **Regions.** Shows games for the USA, Europe or Japan.
- **Game guide.** Every pairing, what it unlocks, and which ones you own.
- **Cartridge pictures.** Uses the cartridge pictures in your library, and can get missing ones from the app's
  own artwork and [ScreenScraper](https://www.screenscraper.fr). Games without one get a plain drawn cartridge. The app's
  own artwork is new and not tried on a real machine yet.

![The game guide](images/guide.png)

![Choosing and loading cartridges](images/choose.png)

It only reads your `gamelist.xml` files. If you turn on **Cartridge pictures** under [Tools](#tools), it hands its pictures to the game menu, and the menu
adds them to those files itself. In your ROM folders it adds two links beside each linked N64 game, an
unpacked copy if that game was zipped (it asks first), and the copies you make with New copy. Eject removes the links and puts the game's settings back.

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

> **Experimental: not tried with real hardware yet.** The developer doesn't own one of these adapters, so it has only been
> tested against simulated cartridges. Start with a cartridge whose save you can afford to lose. If you have an adapter,
> please [say how it went](https://github.com/rmach89/TPak2Game/issues).

- **Copy save to computer** only reads the cartridge. The save that was on the computer goes to backups.
- **Put save on cartridge** first copies the cartridge's own save to backups, then writes and checks the new one. It
  asks again if the cartridge changed since this computer last saw it, for example on a real Game Boy.
- **Play live** reads the cartridge when that N64 game starts and writes your progress back when you quit. It isn't written
  while you play, so leave everything plugged in until you're back in the menu. Without the cartridge, the game uses the
  save on the computer, and the cartridge catches up next time.
- **Copy game to computer** makes a `.gb` or `.gbc` file from your own cartridge, because the emulator needs the game itself.
  It's only offered when you don't have the game yet. The file goes in your Game Boy folder with "(cartridge)" in its name.

**The game and its save are separate files, and are copied separately.** Copying the game doesn't bring your save along. Copy the
game first, then use **Copy save to computer**, which attaches the save to it. A save copied before the game is only stored, so
copy it once more afterwards.

**Only copy games you own, for your own use, and don't share the files.** The rules differ between countries.

The controller doesn't respond while a cartridge is being read or written. The clock in games like Pokémon Gold isn't
copied. Cartridges with ordinary Game Boy chips (MBC1, MBC2, MBC3, MBC5) and the Game Boy Camera are covered, but the
Camera can't be played live. On Batocera, live play needs a drive that can run scripts, so not exFAT or NTFS.

Adapter firmware is updated on a PC, with raphnet's
[adapter manager](https://www.raphnet.net/programmation/gcn64tools/index_en.php).

## Move Pokémon

![Moving Pokémon between two saves](images/move.png)

Press **L1** (or M) on the main screen to move Pokémon between your Game Boy saves, with no link cable. Two games are shown
side by side: pick a Pokémon and it goes to the party or box that's open on the other side. The next time you start either
Game Boy game and choose Continue, it's there. Pokémon Stadium uses the same saves. If you have several copies of a game, each shows its own name,
such as "Pokemon - Red Version (Page)".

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

- **Batocera 42, 43 and 44** are supported. It has run on a real machine with 44. For 42 and 43 it was checked against their
  source code, and with 42's own Mupen64Plus.
- It uses **Mupen64Plus-Next**, which comes with Batocera on nearly every device. The app switches only the
  games you link, because Batocera's default N64 emulator setup has no Transfer Pak.
- N64 ROMs must be unmodified: the emulator turns the pak on only for versions it knows.
- Use the games' own saves. Loading an old save state can overwrite newer progress.
- Real cartridges work in player 1's pak only, and without GB Tower.
- If Stadium says a cartridge "wasn't saved at a Pokémon Center", save inside one with the game's own menu, not a save state.
  You can battle without that.
- **GB Tower works on PCs with Batocera only** (see above). Elsewhere it says "The Transfer Pak is not set properly", even though the rest of
  Stadium reads the cartridge fine. Play from the Game Boy menu there. It uses the same save.

## How the menu option works

EmulationStation ties options to an emulator core, not to a game. So each N64 game with a cartridge gets its own entry in
the emulator list, such as `libretro: tpak pokemon stadium usa`. It starts the same Mupen64Plus-Next with the same options,
plus the cartridge choice. The entries are in two add-on files in `/userdata/system/configs/emulationstation`,
`es_systems_tpak2game.cfg` and `es_features_tpak2game.cfg`, and go away when you eject. The same files add **Accessory** to your Game Boy games. Without an
accessory, Batocera starts those exactly as before. If you have an add-on file of your own that
replaces the N64 emulator list, the option is left out and you can still swap in the app.

## Help test it

The developer has one Batocera machine and only some of the hardware, so much of this app has never been tried for real. If you have any of
these, your report helps, also when everything works:

- [x] Pokémon Stadium and Stadium 2 with Pokémon Red and Yellow, GB Tower included *(Batocera 44)*
- [x] Saving in Pokémon Stadium's GB Tower: the normal Game Boy game goes on from there *(Batocera 44)*
- [x] Swapping to the Rumble Pak in Mario Golf *(Batocera 44)*
- [x] Mario Golf and Mickey's Speedway USA see their cartridge: Mario Golf opens its Game Boy menu, and Huey joins the race *(Batocera 44)*
- [ ] Battles in either Stadium, which need six Pokémon
- [ ] Pokémon Stadium 2 with several players
- [ ] Mario Golf with characters from a Game Boy save, and sending their experience back, Mario Tennis, Perfect Dark and the Japanese games
- [ ] A trade over the link cable
- [ ] Game Boy accessories: the Printer, the Camera with a webcam, Mystery Gift, the 4-player adapter, and any of the others
- [ ] A raphnet adapter: copying a cartridge or Memory Pak, and Real controllers
- [ ] Unusual controllers, such as the Densha de Go! 64 train controller or The Glove
- [ ] Hey You, Pikachu! with a microphone, and Bio Tetris
- [ ] RetroAchievements in GB Tower
- [ ] F-Zero X with its Expansion Kit
- [ ] HippOS, and Batocera 42 or 43

Try things with saves you can afford to lose. Then press **R1** (or B) in the app, tick **I'm testing something nobody has confirmed yet**, pick what
you tested and say whether it works. You can also [open an issue](https://github.com/rmach89/TPak2Game/issues). Say what you tried, on which system,
and what happened.

## Use the Rumble Pak in Mario Golf

Mario Golf reads your Game Boy characters when it starts, and then says to put the Rumble Pak in. An N64 controller has one slot, so on a real N64 you'd
swap the two by hand. You can press on without it: only the shaking is missing. To swap them:

1. Do your Game Boy transfers first.
2. Press **Hotkey + the bottom button** for RetroArch's menu.
3. Go to **Core Options**, **Pak/Controller Options**.
4. Set **Player 1 Pak** to **rumble**. Press Hotkey + the bottom button to go back to the game.
5. To switch back, finish your round, then close the game and start it again. The Transfer Pak is back in by itself.

Setting it back to **transfer** during the game isn't enough: Mario Golf only shows its Game Boy screen (Transmit) when it starts. A restart loses an
unfinished round. A transfer you already finished should be kept, but nobody has tried a real one yet.

This isn't possible with several cartridges, which use another emulator. *Swapping was tested on Batocera 44, the shaking itself wasn't.*

## Report a problem or a test

![Report a test](images/report.png)

Press **R1** (or B) on the main screen. Did you try something that's marked *not tested yet*? Tick the box at the top (**Select**, or J), pick what it
was, and say whether it works. Otherwise pick what's wrong. Then write a few words if you like, and look through what will be sent.
Then it becomes an issue on [this project's page](https://github.com/rmach89/TPak2Game/issues), with the app's log and the log
of the last N64 game. You don't need a GitHub account, and can send 5 a day.

**Issues are public.** Logins, email addresses, network names and IP addresses are blanked out first. File names aren't, so a
name such as `Pokemon Blue (Rick).gb` can be read by anyone. Nothing is sent until you press Send.

## Privacy

When it opens, the app asks GitHub for the number of the latest version. GitHub sees your IP address and your version, like
any download, and nothing else is sent. (A copy installed by BUA or SBUA doesn't ask; their Updater does that.)

Two other things go online, only when you choose them. **Send** in Report a Problem sends what it showed you, through the relay
described below. **Get them** for cartridge pictures sends the file name, size and
checksums of the Transfer Pak games without a picture to ScreenScraper, through a small relay that holds the
ScreenScraper login. The relay also hands out the app's own pictures, for games that ScreenScraper has none of; it's asked for
those by the game's name ([its code](https://github.com/rmach89/ps5bato/blob/main/relay/worker.js)).

## If something goes wrong

The log is `/userdata/system/logs/tpak2game.log`, and backups are in `/userdata/system/add-ons/tpak2game/backups`.
Please attach the log when you [open an issue](https://github.com/rmach89/TPak2Game/issues).

## Remove

```
curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/uninstall.sh | bash
```

This takes every cartridge out, puts the N64 games' settings back and removes the app. Your game saves aren't touched, and the
app's backups are kept. To delete those too, end the command with `| bash -s -- --all`.

## For developers

Run `./install.sh` from a copy of this project on Batocera or HippOS to install that copy. Tests: `python3 -m pytest tests`. The
picture tests also need Node and `TPAK_WORKER=/path/to/relay/worker.js`.

To publish a new version, raise the number in `app/version.txt` and push to `main`. GitHub then runs the tests and makes the
release that `install.sh`, the app's update check, BUA and SBUA all download. If the app changed and the number didn't, the
check fails to remind you.

`.github/workflows/gbe-check.yml` looks for a newer GBE+ every week, builds and tests it, and opens an issue. Nothing changes by itself. When someone
confirms a feature, take it off `UNTESTED` in `app/report.py` and take its mark off this page.

`tools/make_where.py` makes the Pokédex's list of places from pret's projects.

`bua/` holds the add-on for [BUA](https://github.com/batocera-unofficial-addons/batocera-unofficial-addons) and
[SBUA](https://github.com/KevoBato/sbua). `python3 bua/make.py /path/to/their/repo` puts it into a local copy. It isn't in
either of them yet.

`TPAK_ES_LOADERS` can name programs that load the menu files with EmulationStation's own code.

## License and credits

GPL-2.0-or-later, see [LICENSE](LICENSE). Written with Claude.

- Pokémon Stadium runs in [Mupen64Plus](https://github.com/mupen64plus/mupen64plus-core) (GPL-2.0-or-later) with the
  [cxd4 plugin](https://github.com/mupen64plus/mupen64plus-rsp-cxd4) (CC0). The fixes that made GB Tower work are by LiveManQuestion
  and the Mupen64Plus team. `engine/build.sh` builds the files in `app/engine-*` from their source.
- The list of N64 versions comes from the `mupen64plus.ini` in
  [Mupen64Plus-Next](https://github.com/libretro/mupen64plus-libretro-nx).
- Lettering: Titan One by Rodrigo Fuenzalida, under the SIL Open Font License
  ([license](app/title-font-license.txt)).
- Real controllers use raphnet's [Mupen64Plus plugin](https://github.com/raphnet/mupen64plus-input-raphnetraw) (GPL-2.0-or-later) with changes for
  this app. `engine/direct/build.sh` builds `app/direct.so`.
- Achievements use RetroAchievements' own library, [rcheevos](https://github.com/RetroAchievements/rcheevos) (MIT).
  `engine/achieve/build.sh` builds `app/achieve.so`.
- Hey You, Pikachu! is heard by [PocketSphinx](https://github.com/cmusphinx/pocketsphinx) and its American English sounds, by Carnegie Mellon
  University (BSD). `engine/listen/build.sh` builds `app/listen.so` and `app/speech.zip`. What the game's sound codes mean was worked out with
  the help of the word list in [gopher64](https://github.com/gopher64/gopher64); the list itself isn't included.
- Game Boy accessories run in [GBE+](https://github.com/shonumi/gbe-plus) by Daniel Baxter (Shonumi) (GPL-2.0), with changes for this app. He worked out how
  nearly all of them talk to the Game Boy, and wrote down the numbers on the cards. `engine/gameboy/build.sh` builds `app/gameboy.so` and `app/gameboy.zip`.
- How the raphnet adapters and the Transfer Pak are spoken to was learned from the published source of
  [raphnet's tools](https://github.com/raphnet/gcn64tools) and [Mupen64Plus](https://github.com/mupen64plus/mupen64plus-core).
  This app has its own code for it. Please don't send questions about this app to raphnet.
- Where Pokémon saves keep things, the numbers in `pokedata.py`, and where each Pokémon is found, come from the research of
  [pret](https://github.com/pret). The results were checked with [PKHeX](https://github.com/kwsch/PKHeX), which isn't included.
- Cartridge pictures: ScreenScraper and its contributors.

Not affiliated with or endorsed by Nintendo, raphnet technologies or RetroAchievements. Game and console names are used only to say what works with what. No games,
saves or cartridge pictures are included.
