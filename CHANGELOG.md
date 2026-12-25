# Changelog

## 1.16.1 (2026-12-25)
- **Bags given as a reward are handled everywhere.** 1.16.0 tapped away the tower's "Bolsa de adepto", but only at certain steps. Now the bot gets past that screen wherever it reads the game: tower, modes, guild, mail, lobby, starting a level, in a fight. It knows every bag (Aprendiz, Adepto, Maestro) and chest rewards.
- The "Toca para continuar" text on that screen blinks, and the bot could miss it. It now waits until the text shows. It taps only that text, because chest rewards have a gem button right above it.
- Other rewards that covered a screen no longer make a routine part fail, for example the cards received in the mail, or a reward shown before the daily rewards.

## 1.16.0 (2026-12-25)
- **New routine part: Pet Battles ("Batallas de Mascotas").** It runs after the patrol. The bot opens the stadium icon in the lobby's right column, optimizes the team with "Optimización Auto", then fights while there are tickets: the highest opponent in the list that is not stronger than your team. If all are stronger it scrolls the list, uses the free refresh, and only then fights the weakest. Accounts without the mode skip it. Tried live: 3 tickets played.
- **Guild voyages:**
  - The bot now **sends your ships** from the free docks, with the strongest allied guard on the list. It never taps "Nueva tirada" (50 gems) or the paid third dock.
  - Today's game update changed the rival ship panel and the bot could no longer read it. It reads the new one, including which ships can still be plundered. Tried live: 2 ships sent, 2 plunders won.
  - "Paga del Guardia Aliado" covered the harbour and made the part fail. The bot now collects it.
  - An account without a guild opens "Lista de Gremios": raid, donation and voyages are now skipped instead of failing.
- **Portal del Caos:**
  - At the start of a depth, two lit paths meeting could pass for a third node, and the bot failed on it. It now ignores that spot, and any spot that opens no card.
  - It waits longer for the map to settle, and reads it a second time before giving up on the portal.
  - The gold glow is included, but has not been seen live yet.
  - Tried live: 2 nodes of depth 3 played from start to finish without errors, both lost with a ~400m-power account (the first one to a boss with 19,6b HP).
- **Cursed vendor contracts** (portal and Heliora): 11 of the 20 terms seen so far were unknown to the bot and counted as nothing, even "50% chance to trip" or "-5% max HP after every battle". All of them are now rated. The weights are estimates.
- **Popups over the lobby** (daily login, news, "¿Te estás divirtiendo?", season end) no longer pass for the lobby. The bot tapped "through" them and whole routines failed with "Expected the guild map" or "Expected the modes list". They also no longer pass for a level, and neither does the star list.
- The bag shown after a tower ("Bolsa de adepto") is tapped away. It used to end in MuMu restarts.
- "Servidor desconectado" is resynced, in the lobby and in the middle of a level.
- If the lobby stops reacting to taps, the bot restarts MuMu once and plays the lost routine parts again. Before, every remaining part failed.
- A popup with only a ✕ over the energy window no longer stops the free energy claim.

## 1.15.1 (2026-12-15)
- **Portal del Caos: the bot no longer gets stuck after the first nodes.** The node to play glows in the colour of its ring, and the bot only knew the blue glow of the first ones. On the purple "Caótico" node it found nothing to play and restarted MuMu three times. It now knows the blue, purple and red (boss) glows. If a glow it doesn't know shows up, it plays the current world instead, with no restarts.
- After a node the map zooms in for a moment, and the bot once tapped a node mid-zoom. It now waits until the map stops moving.
- The **boss** of each depth (red node with a skull) is a plain fight ("Guardián del Caos"), not a board. The bot didn't recognize its card or its fight. Both work now. Tried live: the boss (3,3b HP) beat a ~300m-power account, which costs 10 energy per try. A boss win hasn't been seen yet.
- Tried live: 4 nodes won in a row (Normal, Normal, Caótico, Normal).
- The bot does not touch the Chaos Tree or the Chaos Shop (both spend portal currencies).

## 1.15.0 (2026-12-14)
- **New world: Portal del Caos.** Pick "Portal del Caos" in the World list. Mode and level are greyed out (that world has neither). The bot opens the World Map, enters the portal and plays the node that glows on its map. At a fork it reads both cards and plays the one with the lowest "Intensidad". The portal has its own energy (10 per node). When that runs out the bot stops, or with "Keep running" waits for it to refill. If the account has no portal, the bot plays the current world instead. Tried live: a node was won and the bot came back to the portal map.
- **Guild voyages ("Viajes")**, a new part of the full routine, after the donation. The bot collects the ships that came back, then attacks rival ships in the "Saqueo" tab while attempts are left. It steps through every ship and picks the best tier (white < green < blue < purple < yellow) whose defender is weaker than you, the weakest one within that tier. With no ship like that it uses the free refresh once. It never taps the paid "Tarjeta de Travesía" dock. Not yet done: **sending your own ships** with a guild companion. Today's trips were already used, so that screen hasn't been seen yet. The plunder fight itself hasn't been seen either (no attempts were left). English labels guessed.
- **Patrol rewards were no longer claimed.** Once the patrol counter hit its 8 h cap (for example after the bot was off overnight), the game shows it in a format the bot could not read, and the bot then skipped the claim on every visit, in every mode. An unreadable counter is now claimed (it's free).

## 1.14.1 (2026-12-11)
- **Tower renamed.** The game now calls the tower "Torre Carmesí" (same challenge, new look). The bot no longer recognized its screen, so the tower part failed with "Expected the tower screen" in every routine. It plays it again.
- **Loyalty free revive.** On death, the game now first offers the daily loyalty revive: "Resurrecciones gratis restantes hoy: 1/1" with a green "Revivir" button (crown logo) and no video. The bot did not know that popup and let the countdown run out. It now taps it. It isn't an ad, so this happens even with "Watch ads" off. When it's used up, the usual video revive works as before. English labels guessed.
## 1.14.0 (2026-11-17)
- **"Last unlocked" now keeps advancing.** After a win the bot plays the newly unlocked level next, so it pushes through the levels one by one until it runs out of energy. Before, it replayed the level it had just beaten from Desafío de Estrellas. After a defeat it tries the same level again. With "Alternar", normal and elite each advance through their own levels.

## 1.13.2 (2026-11-16)
- Tower: the bot stopped the tower with "Tower did not finish" after 40 floors, right on the reward chest of a beaten tower. An account that wins every floor gets its tickets back from each chest, so it can climb far more than 40 floors. The tower now goes on until the first defeat or until no tickets are left, however many floors that takes.
- The beaten tower's chest screen ("Felicidades por completar Torre de los Héroes N") has no back arrow. When a part failed there, the bot could not leave it and restarted the emulator. It now opens the chest from there too.

## 1.13.1 (2026-11-16)
- The new "Alternar" mode choice of 1.13.0 was not drawn in the window (it had no room next to Normal and Élite). It now shows, with the World picker to its right.

## 1.13.0 (2026-11-15)
- **New mode choice "Alternar" (Alternate)**, next to Normal and Élite: the bot plays the chosen level (last unlocked, last beaten, missing stars or a level number) once in normal, then once in elite, then normal again, and so on, until it runs out of energy. Each mode keeps its own level: with "Last unlocked", a win in normal repeats that normal level, and elite does the same with its own. If elite is not unlocked on the account, every level is played in normal.

## 1.12.0 (2026-11-14)
- **Heliora, blacksmith's anvil** ("Yunque del Herrero"): a new screen that offers an item to take ("Recibes") or to gamble on upgrading ("Reforzar", with a success chance). The bot stopped on it. Seen: a small attack boost → 70% → a common skill → 40% → a legendary skill → 10%. The bot upgrades while the chance is 40% or more, then takes the item. What a failed upgrade shows has not been seen yet.

## 1.11.1 (2026-11-14)
- Patrol: since the World Map compass moved the lobby buttons, the game's "Patrulla" and "Desafío de Estrellas" labels are sometimes read as one text, and the bot tapped between the two buttons (it opened the star list and the patrol was reported as failed). It now taps the patrol button itself.

## 1.11.0 (2026-11-14)
- **Worlds:** new "World" option (Current / Everdale / Heliora). The bot opens the game's World Map (the compass next to the chapter chest) and enters the chosen world before starting a level. "Current" keeps the world the game is in. If the account has no World Map or the world is locked, it plays the current world instead of stopping.
- **Heliora levels** (the bot used to get stuck on their new screens):
  - Forks ("Camino A / Camino B"): takes the path to the shop when it has at least 76 coins, otherwise the other path.
  - Shop: buys the stat boost first ("ATQ ↑↑↑", "PS máx. ↑↑", 3 per visit: three attack boosts raised the attack from 1.5m to 2.0m), and "Curar 30%" when below 50% HP. Then the skills, as before.
  - The Black Market is a normal shop paid with run coins at half price: the bot now buys there instead of leaving.
  - Campfire ("Un Momento de Descanso"): trains a skill at 60% HP or more, rests below that. It used to always rest, even at full HP.
  - Events: takes the free option (No gracias, Rechazar, Rezar, Espiar, Observar) instead of the ones that cost coins or max HP.
  - Treasure miner minigame ("Minero de Tesoros"): digs on a search pattern and, when it finds a piece of a treasure, digs around it until the treasure is whole (a whole treasure gives a skill).
  - Cursed vendor ("Vendedor Maldito"): signs the contract whose known terms add up best (campfires turned into inns are worth more than doubled shop prices; half the skills disabled is the worst).
  - Trained skill result ("NEXT" button): tapped. The bot took its green button for auto-play and waited there for hours.
- Skill picks: the bot waits until every card is on screen. A pick read while the cards were still flying in showed one card and wasted the reroll.
- The Spanish "Recompensas x2" button at the level end is recognised (doubled with "Watch ads" on).
- A screen that looks like auto-play for about 3 minutes with no fight in between now stops the level (and the usual restart recovery runs) instead of waiting forever.
- Result on Heliora 2-1 with a 28.8m power account: from dying at roll 16–22 to surviving the 30 rolls and reaching the boss. No victory yet.

## 1.10.0 (2026-11-08)
- Arena: the bot now fights the opponent highest in the list that is not stronger than you, since higher rows give more arena points. It used to pick the strongest opponent below your power, wherever it was in the list. If every opponent is stronger, nothing changes (free refresh, then the weakest).

## 1.9.0 (2026-10-28)
- Uses far less CPU: about 1.5 cores on average while running instead of 2.6–3.8 (−60% to −65% CPU per screen read), at the same speed in levels and ~35% faster when going back to the lobby and in the full routine. The text reader no longer keeps the processor busy while it waits, uses at most 4 cores, and no longer runs a step that turned short texts upside down, so it now reads texts like "x1", "x5", "Modos" or "3,3m" correctly. Finding the ✕, back arrow and tutorial hand on screen is ~15 times faster.
- Uses far less memory: ~120 MB committed instead of ~600 MB. Most of it was reserved at startup by a math library the bot doesn't need, once per processor core.
- The log in the window keeps the last 2000 lines (it grew without limit over days of running; `debug/bot.log` still keeps everything).

## 1.8.0 (2026-10-27)
- Arena: the bot always fights the closest opponent that is not stronger. Some opponent powers ("3,3m") were misread and that opponent was left out of the choice, so the bot sometimes fought a much weaker one. A misread power is now read again from a close-up of its row. The log lists every opponent's power.
- Unknown popups over the lobby (new seasonal events, like the autumn "¡Sendero de Ascuas!"): the bot no longer mistakes them for a level, which used to make it tap around the lobby and restart MuMu Player. A popup it doesn't recognize is closed by its ✕ (any size) or by a tap outside it, never inside it (popups have purchase buttons). Its screenshot is saved in `debug/popup_unknown_*.png`.

## 1.7.0 (2026-10-21)
- Fortune Teller ("Adivino") in levels: the bot now uses its crystal balls instead of leaving. On each visit it tries the 40% ball once, then the 70% ball up to 3 times, as long as the orbs allow (5 orbs = exactly that), and then leaves. Won skills are claimed.

## 1.6.0 (2026-10-18)
- Simpler options: "Keep running" and "Full routine" replace the three old checkboxes. Levels now always run until out of energy (claiming the free energy first). "Keep running" then waits for energy and starts again (with the full routine too, if ticked); off, the bot stops when out of energy. "Full routine" runs the secondary content first, then the levels from Mode/Level.
- Patrol: the reward is claimed once it holds at least 2 hours (it used to wait for almost 8). It is checked before each level and, in the full routine, before the modes.

## 1.5.2 (2026-10-16)
- Auto-play: if one press-and-hold on the dice doesn't turn auto-play back on (after a shop, for example), the bot holds again instead of rolling by taps for the rest of the level. It only switches to taps if auto-play never worked in that level, or after 3 misses in a row.

## 1.5.1 (2026-10-16)
- Interrupted level ("¿Continuar la aventura?" after the game was closed mid-level): the bot now recognizes the Spanish dialog and always taps "Confirmar" to resume the level (its energy is already spent), never "Abandonar".
- MuMu's own store ads drawn over the game ("Claim Your Free SSR Goddess") are closed automatically. They blocked every tap and ignored Back.
- If the bot finds a level still running when it tries to go back to the lobby, it plays the level out instead of restarting MuMu Player (the level used to be lost).
- Guild donation: the guild castle is found even when its name is hard to read behind the flag (the donation used to fail some days).

## 1.5.0 (2026-10-15)
- Frozen emulator: if the screen stays exactly the same with no input for 60 seconds (also during auto-play or fights), MuMu Player is restarted. If MuMu ignores the shutdown, its processes are closed.
- After a restart the full routine continues at the part it was doing, instead of starting over or giving up. A part that keeps breaking the run is marked failed and the routine moves on.
- Tower: after a win the bot taps "Próximo piso" and goes straight to the next floor (one ticket each, like before), skipping the loading screens and the tower screen. It never uses it for the last ticket.
- Dojo and guild raid skill picks now follow your build (nature, damage types, support), like levels.
- Dungeon Dive: its end screen ("DERROTA/VICTORIA" + "Confirmar") is recognized; a run used to get stuck there.
- Challenge buttons that the game ignored (right after a screen appears) are tapped again.
- If a part fails and leaves the game on a screen the bot can't leave, the bot restarts instead of failing every remaining part.
- Free energy: after claiming the Daily Pack or a video, the bot takes the reward first and then reads the popup again, so it no longer stops with energy videos left.
- Starting the bot while a level is still running (after Stop) plays that level out first instead of restarting MuMu.
- The log is also saved to `debug/bot.log`.

## 1.4.2 (2026-10-13)
- The bot finds its way back to the lobby from the Mascotas and Tienda tabs too (it didn't recognize the bottom tab bar there and got stuck).

## 1.4.1 (2026-10-13)
- Ads for other apps that the emulator shows over the game no longer stop the bot: it presses Back, brings the game to the front again and, if the ad only closes by tapping it, taps it and closes the page it opens.

## 1.4.0 (2026-10-13)
- Full routine: new Dojo Battle (fights while there are tickets, claims its free progress chest) and Dungeon Dive (plays its 3-depth runs like a level, with your build, until no tickets are left).
- Full routine: daily rewards (top-left menu → Recompensas Diarias, claimed on the game's web page, then back to the game) and mail (Reclamar todo).

## 1.3.0 (2026-10-12)
- New "Watch ads" option (off by default; only for accounts that have bought ad skipping). When off, the bot never watches an ad: no energy videos, x2 rewards, video revives, ad tickets or quick patrol videos.
- Every option in the window (and the language) is saved and restored the next time.
- Works on other accounts: features the account doesn't have yet (elite, Desafío de Estrellas, patrol, guild, modes…) are skipped instead of stopping the bot.
- Clearer Info section: requirements and what the bot does.

## 1.2.0 (2026-10-12)
- Auto-play: the bot holds the dice to turn on the game's auto-play, then lets the level roll by itself (it falls back to tapping if auto-play isn't available).
- Faster between levels: the Patrol popup is only opened when its reward is due (or after midnight, when the free quick patrols come back), instead of after every level.

## 1.1.0 (2026-10-12)
- Windows exe (`RogueLegendBot.exe`): no Python needed. Settings and the skill database live in a `data` folder next to it.
- Rogue Legend icon in the window, the taskbar and the exe.
- Changelog in the window (hidden by default).

## 1.0.0 (2026-10-12)
- Levels: normal or elite (highest elite cost the energy allows); last unlocked, last beaten, missing stars or any star challenge level.
- Repeat until out of energy, claiming the free energy (Daily Pack, videos).
- Build: skill picks and shop purchases follow the preferences (physical/magic, damage type order, a support skill every N).
- Full routine: VIP cards, Arena, Tower, Crystal Mines, Pet Kingdom, Patrol, guild raid and donation, then levels.
- Loop mode: routine, levels, wait for energy, again.
- Unattended: starts MuMu Player and the game, resumes interrupted levels, follows forced tutorials, restarts MuMu on freezes.
- Spanish and English (game and window).
