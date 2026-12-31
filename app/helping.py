# SPDX-License-Identifier: GPL-2.0-or-later
"""The Help page: (what to do, a line about it, the steps). A last step that starts with "Tip:" gets no number."""

TOPICS = (
    ("Use your team in Pokémon Stadium", "Plug a Game Boy game into an N64 game", (
        "On the main screen, choose the N64 game.",
        "Choose the Game Boy game to put in it. Only ones that work together are listed.",
        "In the Game Boy game, save in a Pokémon Center first, or Stadium shows a warning.",
        "Close the app and start the N64 game as usual.",
        "Tip: both games use the same save, so what you do in one shows up in the other.")),
    ("Swap cartridges from the game menu", "Without opening this app", (
        "Choose the N64 game here, then load the cartridges you want with Select (J).",
        "Restart the menu when the app offers it.",
        "In the game list, open the N64 game's Advanced Game Options and pick a Game Boy Cartridge.")),
    ("Play Stadium with 2 to 4 players", "A cartridge for everyone", (
        "Choose the N64 game and plug in player 1's cartridge.",
        "Choose it again, then press left or right to go to player 2, 3 or 4.",
        "Everyone needs a copy of their own. Press Start (G) on a game for More, then New copy.",
        "Tip: a Lineup, under Tools, remembers who has which cartridge.")),
    ("Play Pokémon inside Stadium", "GB Tower", (
        "Plug your Pokémon game into Pokémon Stadium.",
        "Start Stadium and go to the GB Tower.",
        "If Stadium is slow, set GB Tower to Off in its Advanced Game Options.",
        "Tip: this needs a PC with Batocera. It doesn't work on HippOS yet.")),
    ("Print from a Game Boy game", "The Game Boy Printer", (
        "Go to Tools, Accessories, Game Boy accessories, Game Boy Printer.",
        "Pick the game. It opens here, with your normal save.",
        "Choose Print in the game, such as in the Pokédex of Pokémon Yellow.",
        "The printout is saved in your Screenshots.",
        "Tip: Select + Start (Esc) opens the menu to quit.")),
    ("Start a game with its accessory", "From the normal game list", (
        "In the game list, open the Game Boy game's Advanced Game Options.",
        "Set Accessory to the one you want, such as Game Boy Printer.",
        "Start the game as usual. It asks if it needs anything else.",
        "Tip: set Accessory back to Auto to play the normal way.")),
    ("Take Game Boy Camera photos", "With a webcam or a picture", (
        "Plug in a webcam, or put a picture in the screenshots folder.",
        "Go to Tools, Accessories, Game Boy accessories, Game Boy Camera.",
        "Pick the camera game, then the webcam or the picture.",
        "Take a photo in the game and save it there.",
        "Tip: Camera photos, under Accessories, turns the saved ones into pictures.")),
    ("Get a Mystery Gift", "Infrared between two games", (
        "You need two games with saves of their own. New copy makes a second one.",
        "Go to Tools, Accessories, Game Boy accessories, Infrared, two players.",
        "Pick both games. Each player uses their own controller.",
        "Both choose Mystery Gift in the game and press A at the same time.",
        "Tip: alone with Pokémon Crystal? Pick Pokémon Pikachu 2 instead and choose the gift.")),
    ("Play a Game Boy game with 4 players", "The 4-player adapter", (
        "Plug in a controller for everyone.",
        "Go to Tools, Accessories, Game Boy accessories, 4-player adapter.",
        "Pick a game that has it, such as F-1 Race, and how many play.",
        "Choose the mode for more players in the game.")),
    ("Use the Rumble Pak in Mario Golf", "Swap it with the Transfer Pak", (
        "Do your Game Boy transfers first.",
        "Press Hotkey + the bottom button for RetroArch's menu.",
        "Go to Core Options, Pak/Controller Options.",
        "Set Player 1 Pak to rumble. Press Hotkey + the bottom button to go back to the game.",
        "To switch back, finish your round, then close the game and start it again. The Transfer Pak is back in.",
        "Tip: a restart loses an unfinished round. A transfer you already finished should be kept.")),
    ("Trade over the link cable", "Two Game Boys side by side", (
        "Go to Tools, Link cable, New pair, and pick two games.",
        "Close the app and open Game Boy (2 Players) in the main menu.",
        "Start the pair and trade as on two real Game Boys.",
        "Save in both games before you quit.")),
    ("Get cartridge pictures", "From this app and ScreenScraper", (
        "On the main screen, press Start (G) for the Game Guide.",
        "Press the top button (P) and choose Get them.",
        "Afterwards you see which games have no cartridge picture anywhere.",
        "Tip: Cartridge pictures, under Tools, puts them in the menu's own game list too.")),
    ("Move Pokémon without a cable", "Between two saves", (
        "Save in both games and close them.",
        "Press L1 (M) on the main screen and pick the two games.",
        "Pick a Pokémon and choose Move.",
        "Tip: don't load an old save state afterwards. It brings the old save back.")),
    ("Get an older save back", "When something went wrong", (
        "Go to Tools, Game Boy saves, and pick the game.",
        "Choose Put back an older save.",
        "Pick one by its date and what's in it.",
        "Tip: the save from now is kept too, so you can undo it.")),
    ("Swipe a barcode", "For Japanese games with a card reader", (
        "Go to Tools, Accessories, Game Boy accessories, and pick the reader and your game.",
        "Pick a card, or type the 13 numbers under a barcode.",
        "When the game waits for a card, press L1 or R1 (Tab).",
        "For another card, press Select + Start (Esc) and choose Next card.")),
    ("Use a real cartridge", "Needs a raphnet adapter", (
        "Put the cartridge in a Transfer Pak, in an N64 controller on the adapter.",
        "Choose an N64 game here, then Real cartridge.",
        "Copy the save to the computer, put it back, or play live.",
        "Tip: this is experimental. Start with a cartridge whose save you can afford to lose.")),
    ("Talk to Pikachu", "Hey You, Pikachu! with a microphone", (
        "Go to Tools, Accessories, Hey You, Pikachu! and turn the microphone on.",
        "Try the microphone there first.",
        "Start the game as usual, and hold the talk button while you speak.")),
    ("Tell the developer how it went", "Problems and tests", (
        "Press R1 (B) on the main screen.",
        "Pick what's wrong. If you tried something new, tick the box at the top with Select (J) and pick what you tested.",
        "Write a few words, look through what will be sent, and press Send.",
        "Tip: hearing that something works helps as much as hearing that it doesn't.")),
)
