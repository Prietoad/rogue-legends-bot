# Changelog (phone app)

## 0.11.1 (2026-12-25)
- Same change as the desktop bot 1.16.1: bags and chests given as a reward are handled wherever they show up, and other rewards that cover a screen are tapped away. Not tried on a phone yet.

## 0.11.0 (2026-12-25)
- Same changes as the desktop bot 1.16.0: the new Pet Battles part, guild voyages that send your ships and read the new rival ship panel, the Portal del Caos fixes, every cursed vendor term rated, and popups over the lobby no longer taken for the lobby. If the lobby stops reacting to taps, the app brings the game to the front and plays the lost parts again. Not tried on a phone yet.

## 0.10.1 (2026-12-15)
- Same fixes as the desktop bot 1.15.1 for the Portal del Caos: purple and boss nodes recognized, waits for the map to stop zooming, boss card and fight recognized. Not tried on a phone yet.

## 0.10.0 (2026-12-14)
- Same changes as the desktop bot 1.15.0: new world choice "Portal del Caos", the guild voyages part (collect ships, plunder weaker rival ships), and the patrol reward claimed again when its counter can't be read. Not tried on a phone yet.

## 0.9.1 (2026-12-11)
- Same fixes as the desktop bot 1.14.1: the renamed "Torre Carmesí" tower is recognized again, and the daily loyalty free revive is taken on death. Not tried on a phone yet.
## 0.9.0 (2026-11-17)
- Same change as the desktop bot 1.14.0: "Last unlocked" moves on to the newly unlocked level after each win, instead of replaying the level it beat. Not tried on a phone yet.

## 0.8.1 (2026-11-16)
- Same fixes as the desktop bot 1.13.2: the tower no longer stops after 40 floors, and the beaten tower's chest screen is opened when the bot has to leave it. Not tried on a phone yet.

## 0.8.0 (2026-11-15)
- Same change as the desktop bot 1.13.0: new mode choice "Alternar" (one level in normal, the next in elite, and so on). Not tried on a phone yet.

## 0.7.0 (2026-11-14)
- Same change as the desktop bot 1.12.0: the Heliora blacksmith's anvil (upgrade the item while the success chance is 40% or more, then take it). Not tried on a phone yet.

## 0.6.0 (2026-11-14)
- Same changes as the desktop bot 1.11.0: the "World" option (Everdale / Heliora, through the game's World Map) and the Heliora level screens (forks, shop stat boosts, Black Market, campfire rest/train by HP, free event options, treasure miner, cursed vendor, "NEXT" after training a skill), skill picks that wait for every card, the Spanish "Recompensas x2" button. Also the patrol fix of 1.11.1 (the tap landed between Patrulla and Desafío de Estrellas). Not tried on a phone yet.

## 0.5.0 (2026-11-08)
- Same change as the desktop bot 1.10.0: in the arena the bot fights the opponent highest in the list that is not stronger (higher rows give more arena points).

## 0.4.0 (2026-10-21)
- Same change as the desktop bot 1.7.0: at the Fortune Teller the bot tries the 40% ball once, then the 70% ball up to 3 times, while the orbs allow.

## 0.3.0 (2026-10-18)
- Same changes as the desktop bot 1.6.0: two options ("Keep running" and "Full routine"; levels always run until out of energy), and the patrol reward is claimed from 2 hours, checked before each level and before the modes.

## 0.2.2 (2026-10-16)
- Same fix as the desktop bot 1.5.2: a missed press-and-hold on the dice is retried, so auto-play keeps running instead of switching to taps for the rest of the level.

## 0.2.1 (2026-10-16)
- Same fixes as the desktop bot 1.5.1: the Spanish "¿Continuar la aventura?" dialog resumes the interrupted level, a level still running is played out instead of failing, and the guild castle is found even when its name reads badly.

## 0.2.0 (2026-10-15)
- Same fixes as the desktop bot 1.5.0: tower "Próximo piso", Dojo/raid skill picks by your build, the Dungeon Dive end screen, re-tapped challenge buttons, free energy videos no longer skipped after a claim, and a routine that continues at the part it was doing after a recovery.

## 0.1.1 (2026-10-13)
- Finds its way back to the lobby from the Mascotas and Tienda tabs too (same fix as the desktop bot 1.4.2).

## 0.1.0 (2026-10-13)
- First version of the Android app: the desktop bot (1.4.1) running on the phone where Rogue Legend is installed.
- Same options as the desktop window: mode, level, repeat, full routine, loop, watch ads, build. They are saved for next time.
- Same text recognition as the desktop bot (its own OCR models), so it reads the game the same way.
- Plays through an accessibility service (taps) and screen capture (allowed on each Start); keeps the screen on while it plays and shows a notification with Stop.
- If a level was left running, it is played out first.
- Tested on MuMu Player (1440x2560): full routine and levels. Not tried yet on a phone with a taller screen.
