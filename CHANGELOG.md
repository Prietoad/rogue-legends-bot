# Changelog

## 2.0.11
- Add Boss Rush and Party Expedition modes.
- Improve Dungeon Dive ticket-cost and skill-picker recognition, Crimson Tower reward handling, and Guild Vault claims.
- Verify the Star Challenge mode when farming resumes and handle an unavailable target gracefully.

## 2.0.8
- Fix Luxury Pass detection falsely blocking normal season-banner lobbies at startup.
- Keep verified offer dismissal guarded and prevent purchases.

## 2.0.7
- Deterministic Cursed Vendor benefit/curse scoring.
- Guarded Luxury Pass dismissal and safer Dungeon Dive ticket handling.

## 2.0.6
- Distinguish Enhanced Combo statue offerings from combat banners.


## 2.0.5 (2026-11-12)
- Treasure Miner uses confirmed digs for its nine-pickaxe budget, validates all grid edges, ignores dimmed icons, retries stale tile reads, and backs out of a missing Leave instead of digging into a reward popup.
- Poison picks, token shops and rerolls use Game's combo/venom ranking. Catalog-backed statue protection includes Corrosion, Poison Strike, Deep Venom, owned Combo Mastery and Special Experiment with pets. Ninja Dodge and Heal Shuriken remain non-core.
- Skill Info closes through its scaled ✕ before claims or unknown-event handling, including during lobby recovery. The watchdog ignores OCR jitter and uses elapsed time even on unknown screens.
- Zoomed maps, Level Modifiers, reward/elite Tap To Stop spinners and garbled Round 1/30 fight counters no longer fall into unknown-event coin flips. HUD Level/Modifiers and SHOP are blocked as choices.
- Tower skip climbs track floor changes instead of consuming a fixed action budget. Zero-ticket dojo cards after pause/resume skip safely. Guild vault recovery recognizes and dismisses the open-safe cinematic.
- Added reviewed Serpent Stance and Outbreak catalog entries and clean level-suffix lookup. Added offline 2.0.5 fixture and behavior regressions.
- No auto-spending gems, gold or diamonds; shops continue to use event tokens only. Arena, VIP and the phone version are unchanged. Pending curse/blessing weights remain TODO.

## 2.0.4 (2026-11-10)
- Boiling Springs stays only when HP% minus the red "-N% HP Damage" cost is still at least 40%. The green "+N% Max HP" line is not the cost. A Stay that changes HP or the description counts as a tap that landed, and the bot keeps tapping the icon. It never taps the description text, and after 30s with no change it takes Get Out.
- A screen whose roll counter, HP, tokens and text have not changed for 90s taps the back arrow or ✕, then a safe exit (Get Out, Walk Away, Leave, NEXT), and saves `debug/watchdog_*.png`. After 5 minutes it ends the level so the next one can start. The coin flip only taps short button labels. It never taps description text, the Skills book, the VIP x4 badge, or "N attempts left".
- Skill picks, upgrade results and the Cursed Vendor are read only after the screen has settled (two frames match, about 0.8s, hard cap 3s). A partial read, an EXP/Lv toast, or a core skill on screen never causes a reroll. Each real reroll is saved under `debug/rerolls/`.
- POWER UP with one upgraded card and NEXT (no "Select a Skill") taps NEXT. The Skills book overlay taps its back arrow. A Useless/Trash pick taps the only card.
- Cursed Vendor reads the whole card, including the blessing above the old 760px cutoff, and stops at the speech bubble. New phrases match the lines that were already scored ("exp gain is halved", "your first shop purchase is free", "half of your skills are disabled"). Inn, pets disabled, mythic-becomes-Trash and revives disabled are recorded and still use the temporary coin flip. Weights are unchanged.
- Treasure Miner checks the column step against 149px and uses the measured centers (x 285–1179) when the read is off. Orange and purple tiles count as gems. Dimmed pickaxe icons still count. Leave is tapped only once it is on screen.
- Shops do not buy off-build commons. An adjacent skill that does not conflict with the build is the exception. A paid refresh is used only while it costs 50 coins or less.
- Quick Patrol runs only when the full routine is on, not at the start of a runs-only session.
- Battle screens (Round, Combo, enemy HP bars), the board and "You found a Chest!" are not saved as unknown events. Captured by Bandits taps the red dice until Escaped or the attempts are gone. The Star Challenge list is tapped once more, and the error uses the active language. A max HP below the current HP or below 1000 is read again from the heart line.
- New clean skills: Relentless Flurry, Divine Intervention, Divine Judgement, Eye for an Eye, Feral Adaptibility, Corrosion, Weapon Mastery, Trash. Endless Fury, Last Stand and Feral Lethality are left unknown so a clean frame can be captured. Junk OCR names are not saved, and a user's skills file drops them on load.

## 2.0.3 (2026-11-10)
- Cursed Vendor: "Create a golden road of mega buff tiles" is a strong blessing and "Shop prices are doubled" is the mildest curse, so that card is taken over a heavier curse. A leading "0" and the "Cursed Vendor / Curses for a price" banner are stripped before the lines are scored. Unknown lines no longer skip the tap: the chosen Sign is tapped. A tie that the weights cannot break is a temporary coin flip.
- Treasure Miner locates the 7×7 grid from the tile squares in the panel (below the miner and the speech bubble), anchored on "Remaining Treasures" when that line is read. A dig counts only after the tile changes; a miss tries a different unopened tile. Leave is tapped only once it is on screen, which is after every pickaxe is used. If the grid cannot be found, the measured fallback centers are used (columns 285–1179, rows 1107–1979). The coin flip is not an exit from this screen.
- "You Received", "You Forgot", Lucky Treasure (including the "Shiny!" and "Hope you're happy" variants), the victory screen ("You Survived" / "Longest Journey" / x2 Rewards), a fight ("Round N/M Wave"), and Dice Battle (including "Current Reward" and the win popup) are known screens. They are not saved as unknown events.
- Major Boon cards are ranked for the poison farm: poison and damage-over-time, then attack and crit, then Max HP / shield, then gold and rerolls. The full description of every offer is logged and one screenshot is kept. A leading "0" is stripped from the name. A tie the list cannot break is a temporary coin flip.
- A skill, boon, or shop card whose name is not in the skill list is saved once under `debug/new_skills/` (screenshot and the OCR text). A Cursed Vendor line that is not in the weight table is saved once under `debug/new_cursed_vendor/`. The same name or line is not saved again on a later run.
- An unknown choice with no leave button flips a coin among the buttons that do not spend gems, gold, or diamonds and are not the VIP x4 toggle, Give Up, or Quit. The log line is `COIN FLIP (temporary)`. If the tap does nothing, the next safe button is tried. Dismiss popups ("Tap anywhere to claim") are tapped in the center. This coin flip is temporary and marked to be removed once the unknown lines are in the tables.
- Elysium takes the shop with 5 rolls left only when the tokens can buy a skill (48, the same bar as Atlantis). 25 tokens after leaving a shop takes the Prayer Statue. The shop is also skipped when the token count is unchanged from the shop just left.

## 2.0.2 (2026-11-10)
- World 2 two-option events tap the icon button under the option name, or the caption under that button. Haunting Spirits (Ignore), Two Fight the Third Benefits (Observe), and Another Deal with the Devil (Leave) were tapping the title text, which does nothing. If that tap still does nothing, the bot tries the button center and then the caption before it waits. Another Deal with the Devil uses the same devil rule as Deal with the Devil.
- World 2 shops are recognized by the SHOP sign and the Reroll and Exit buttons. The shopkeeper's greeting and an item description are not the title. The visit buys with the normal shop rules (skill priority, free reroll, then paid refreshes that still leave a buy). Tokens are the currency. Gems and gold are not spent.
- The roll counter is read from the map whenever it shows N/30 and kept for event screens, which hide it. A dice roll the bot just made counts too, until the map shows the new number. It resets each level.
- Daily Rewards looks for the green Collect before scrolling. Claim Now already opens that section. A scroll is a short step, and if the heading scrolls off the bot scrolls back up.
- Map toasts ("Max HP -4%", "Max HP +10%"), the Elite Enemy / Incoming banner, and "You found a Chest!" are not saved as unknown events. The chest is still tapped through.
- The window is a dark layout with the game's purple and gold: Run, Routines, Build, and Settings tabs, a status line (state, task, timer, levels, wins, losses), larger Start / Pause / Stop buttons, and a color-coded log. The requirements text is behind ?. The same options are saved.

## 2.0.1 (2026-11-10)
- Daily rewards collects the day and spins the free wheel. Claim Now only opens the shop. The bot scrolls to the green Collect under the day card, confirms Collected, then keeps scrolling until the page stops and taps FREE SPIN by the words on the button. SPIN waits for You won. Already collected, or no free spin, is skipped. The browser is closed with its ✕, then Android Back, and the game has to be on screen again. A failed step saves `debug/daily_*.png`. Nothing with a price is tapped.
- Unknown events no longer fire on a fight (`Round N/30`), a skill pick (`POWER UP!` / `LEVEL UP!` and `Select a Skill to learn!`), or a Path A/B fork. Those go through the normal fight wait, the skill picker, and the path rules. A fallback tap is only a recognized leave / walk-away label, never the VIP speed button, and if there is no such label the bot waits.
- Ancient Waterway is recognized from a locked chest beside a shop when the board name is missing, and that fork takes the shop. An unknown board never takes a locked chest.
- Locked Box takes Look Around when the unlock needs a key or a gem, or when the same tap does nothing three times. The third tap is replaced by the walk-away option and the screen is saved.
- Speed cycles x1, x2 and x4 by reading the button after each tap. It stops on x4, or on the highest label once a label repeats. It remembers x4 for the session. It only gives up for the level when a tap leaves the label unchanged.
- Cursed Vendor reads the blessing and curse above each Sign. New lines: debuff tiles become buffs, elites start at 25% less HP, lose 5% max HP after each battle (heavy unless 5 rolls or fewer are left), and a 50% chance to trip. A side that parses as nothing, or a line that matches no rule, is saved under `debug/unknown_events/cursed_vendor_*`.

## 2.0.0 (2026-11-09)
- World 2. Lobby titles like `2-1. Elysium I` use the chapter-local number (`1`), the same id as the Star Challenge row `1. Elysium I`. A locked row still has no Start button (`Unlock by completing the chapter.`).
- Path forks follow the board. Elysium takes the shop at 300+ tokens, or with 5 rolls left and any tokens, otherwise the prayer statue (unreadable: statue). Ancient Waterway always takes the anvil and shop. Molten Core has no fork. Atlantis takes the campfire unless tokens are 300+ or the shop will not come around again and a skill is affordable. An unknown board is read from the path icons, not from the letter.
- World 2 events use the playtest rules (Statue, Cursed Vendor, Herb, Slime, both taxis, Locked Box, Kidnapped, Devil, Chaos Magician, Two Fight, Anvil, Haunting Spirits, Abandoned Cart, Goblin, Boiling Springs, Vista, Magical Book). A missing HUD value uses that event's safe fallback. Core skills come from the active preset, not a hard-coded poison build. The Cursed Vendor scores blessings and curses from a table. After a choice the bot taps through dialogue and claim screens until the map; if one stays up 20s it saves a shot and taps through.
- Treasure Miner finishes a partially dug gem first (the board is remembered for the run), otherwise hunts on a spread of undug tiles, and leaves when the pickaxes are gone.
- An event title the bot does not know is saved under `debug/unknown_events/` with the OCR text. It picks a leave / no-cost option and keeps farming.
- Tower of Heroes keeps climbing after Next. The old 40-action cap used to give up about a second after Next, while Floor 10 Round 1 was already on screen. It now stops on a defeat or when the tickets are gone. Getting back to the modes list waits out a fight that is still going, then uses the back arrow.
- Guild vault: after the free claim, or when there is nothing to claim, the bot closes the vault and leaves the guild map with the bottom-left arrow. The guild map is not a level (it was being tapped on the Guild Camp ship).
- An error is written to `debug/bot.log` with its traceback and the run retries. The bot does not close or kill MuMu Player. Log lines are flushed to that file as they are shown in the window.
- Wise Monk, the campfire (upgrade unless HP is under 40%), and World 1 events are unchanged.

## 1.10.3 (2026-11-09)
- Wise Monk: a spin counts only after its reward is claimed, so the second spin cannot start while the first result is still open. A "SPIN"/"GIRAR" read near y=2080 (the gap above the button at y≈2280) is not tapped. If the button is still there after the tap, it is tried once more and still not counted. Any wait on this screen gives up after 20s: a warning, a screenshot in `debug/monk_*.png`, a tap on the reward or Leave when one is readable, then normal screen detection. It no longer sits on the wheel with no log.
- Daily rewards: after the shop page has actually rendered, tap Collect under the current day, then Back to the shop on the Collected popup. Scroll to the Daily Wheel section, tap FREE SPIN, tap SPIN, wait for the wheel to stop, then Back to the shop on You won. Already collected, or no free spin, is skipped. Each step polls until it shows or a deadline passes, and the bot always leaves the browser and goes back to the game.
- Campfire: heal only when the top-bar HP is under 40%. If the upgrade label is missing on the frame (it is read too soon after the previous screen) the bot waits and reads again, then taps the upgrade side. It no longer restores HP at 100% because "Entrenar" was not on that frame.
- Dojo, guild raid, and Dungeon Dive reroll an offer that does not have enough preferred skills to fill the pick, using the same ranking as a level (presets and damage order). The free "(1)" use counts when it is written on the Reroll button or under it. A price with no parentheses is not tapped. Dungeon Dive goes through the level player; its reroll button was not on a separate screenshot.
- Missing stars: a title-bar sample on the cream card body is no longer 0/3. Filled stars are gold or purple, and the green checks on the objective rows confirm a 3/3 card when the title-bar icons are clipped. A 0/3 has to agree on three settled reads before that level is started. A real 2/3 (pale star, no check on the last objective) is still played.

## 1.10.2 (2026-11-04)
- Missing stars scrolls the Star Challenge list the way a scroll-to-level does: up from the card the list opens on, one card at a time, until a level whose stars were actually read is under 3, or the list has been read through level 1. The last beaten card that is already on screen is not started just because the list opened there. A header whose star icons were not read is not treated as 0/3.

## 1.10.1 (2026-11-04)
- Version 1.11.0 was an interim label for this tree. This release is 1.10.1.
- Tower: a win that shows Next (floors 1–9, also "Next Floor" / "Próximo piso") continues straight to the next floor. Floor 10 has no Next: Okay, then the chest. A ticket-count guess no longer taps Okay and bounces back to the tower menu while Next is on screen.
- Tower: a full-screen Loading… after a fight is a transition, not a loss. The bot waits through it and reads Victory, Next, or Okay again before it can call the fight failed.
- Daily rewards: the web store is given time to load, the daily reward is claimed, the page is scrolled, and the free spin (Daily Wheel / Ruleta diaria) is taken. Then the bot returns to the game and continues with VIP. Opening the site from a lobby pass and leaving at once is no longer done.
- Dungeon Dive: a victory with Okay, Confirm, or Tap to Continue is dismissed so the routine moves on.
- Guild: after the raid the bot stays on the guild map for the free donation, then claims the Guild Vault's free daily personal reward, and only then returns to the main menu.
- Dojo and guild raid skill picks reroll once when the offer has nothing the build wants, the same way a level does. Dungeon Dive already rerolls through the level player.
- Missing stars: a card cut off at the top of Star Challenge (its header is off screen, a grey condition star is still visible) is played. The scan no longer gives up on a loading or empty frame and falls through to the last beaten level while that card still misses a star. When every beaten level really has 3 stars, the bot keeps playing the last beaten level (lobby level − 1) in the selected mode until energy is gone or Stop. It does not switch that run to Last unlocked.
- Wise Monk: after each of the two spins, the reward overlay ("Tap anywhere to claim" / "You Received") is dismissed before the next spin or Leave. A spin no longer sits on that overlay until the run restarts.
- Last unlocked (normal and elite): a win starts the newly unlocked level from the lobby. A loss on that level falls back to the previous one. A win of the fallback tries the new level again. The level just won is no longer pinned and replayed.
- Shops refresh more than once while the coins allow, to find a skill the build wants. A refresh is skipped when paying it would leave too few coins to buy a wanted skill that is already affordable, or to buy a cheap skill the next roll could offer.
- Daily rewards (English): "Claim Rewards" is tapped from the lobby menu. "Enter Code" is not. If that button is missing, the popup is closed so mail and the rest of the routine can continue.
- Elite energy stays a choice of 5, 10 or 15 (default 5). The bot spends that much when the counter can pay it, otherwise the next lower cost.
- World 2 (lobby `2-N` titles, path choice, and World 2 events) is unchanged.

## 1.10.0 (2026-11-01)
- Star Challenge keeps scrolling up when the list is stuck on a high page. The same frame no longer counts as the end of the list while the target level is still above the lowest card on screen (that used to stop the run with "Level X not found (list ends at Y)").
- Last unlocked: after a win, the level that gets replayed is the one just played. A stale low number (38 while the lobby is on ~76) is corrected from the lobby title.
- Elite energy is a choice of 5, 10 or 15 (default 5, so more runs). The bot spends that much when the counter can pay it, otherwise the next lower cost. It no longer always picks the highest affordable.
- Daily rewards: if the web claim never opens, the popup is closed (its ✕) so mail is not left on the wrong window.
- Patrol: a Quick Patrol sheet that is already open is closed first, then the timed reward (green Reclamar, from 2 hours) is claimed. A clock OCR put on the next line still counts.
- Dojo: the progress chest is claimed when its label is on screen, including while tickets remain.
- Skip fights is off by default. When it is on, a green Skip on a mode fight is tapped once. The grey Skip (it opens a purchase) is never tapped.
- Wise Monk spins twice, then leaves. It does not leave early because of HP.
- Build presets: Shuriken (shuriken, bleed, venom; never Deadly Stars), Fire (fire only), Poison (venom, bleed, shuriken), Ice, Lightning and Sustain. Shops still buy only wanted skills. A skill already taken this run is preferred over a new one of the same type. Glass Cannon and Darkside are not taken on farm builds.

## 1.9.2 (2026-10-31)
- Campfire ("Un Momento de Descanso"): the bot upgrades a skill. It restores HP only when the top-bar heart line is under 40%. If that line cannot be read, it still upgrades (the "39% de HP" under Descansar is the heal amount, not the current HP).
- Shops buy skills of the build only (your damage-type order, then rarity). They no longer spend leftover coins on other cards. A level-up with no named damage type uses the reroll before taking an untyped skill. A damage type written on the card (shuriken, venom, …) wins over a stale saved tag.
- Star Challenge keeps scrolling until the target level is on screen. One drag that does not move the list is tried again; the search no longer stops after a short scroll.
- Pause holds the bot at the next screenshot or tap so you can fix the game by hand. Resume continues the same run. Stop still ends it.

## 1.9.1 (2026-10-31)
- Star Challenge no longer opens Boss Rush: with Boss Rush (or other Rush/Challenge events) featured, the bot used to tap the first "Challenge" on screen — often the event banner. It now only taps the Star Challenge control just above Start (English split "Star" / "Challenge", full "Star Challenge", or Spanish "Desafío de Estrellas"), and ignores Boss Rush, Wish Challenge, Chest Rush, and Egg Rush.
- Quick Patrol closes on its own: opening Quick Patrol used to leave the bot stuck tapping the dimmed Patrol ✕ underneath. It now closes the Quick Patrol sheet first (`Closing Quick Patrol` in the log), then the Patrol menu.
- No gem, gold, or energy spends added. Phone engine got the same recognition logic.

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
