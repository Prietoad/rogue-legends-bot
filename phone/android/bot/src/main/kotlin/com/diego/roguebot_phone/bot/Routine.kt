package com.diego.roguebot_phone.bot

import kotlin.math.abs

/**
 * Port of roguebot/routine.py: full routine (VIP cards, daily rewards, mail, the six modes, patrol,
 * guild raid, donation and voyages). A part that gets stuck is reported as failed and the next one runs.
 */
object Parts {
    val ALL = listOf("vip", "daily", "mail", "patrol", "arena", "dojo", "tower", "dive", "mines", "pets", "raid", "donate", "voyage")
    val MODES = listOf("arena", "dojo", "tower", "dive", "mines", "pets")
    const val DONE = "done"
    const val SKIPPED = "skipped"
    const val FAILED = "failed"
}

const val MAX_BACK_STEPS = 8
const val LOBBY_RETRIES = 3
const val SCREEN_TIMEOUT = 20.0
const val PART_RESTARTS = 2       // recoveries a part may cause before the routine marks it failed and moves on
const val PRESS_RETAP_AFTER = 4.0  // seconds with a pressed button still in place before tapping it again
const val PRESS_RETAPS = 2

/** A part failed and the lobby can't be reached: the run recovers and resumes the routine at the next part. */
class StuckError(msg: String) : NavigationError(msg)

/** Survives a recovery (Runner's state): finished parts, and how often each part was started. */
class RoutineProgress {
    val parts = ArrayList<Pair<String, String>>()
    val tries = HashMap<String, Int>()
}

open class Routine(
    val device: Device,
    val ocr: Ocr,
    val nav: Navigator,
    val ads: Boolean = false,
    val playLevel: (() -> LevelScreen)? = null,
    val clock: Clock = SystemClock,
    val build: Build = Build(),       // skill picks in Dojo / raid fights follow the build, like levels
    var catalog: Catalog? = null,
) {
    var patrolWait: Double? = null  // set by patrol(): seconds until it is worth opening again

    /** Every part in order. `progress` outlives a recovery: finished parts are not run again, and a part
     * that keeps breaking the run (more than PART_RESTARTS times) is marked failed and skipped. */
    fun runParts(progress: RoutineProgress = RoutineProgress()): List<Pair<String, String>> {
        val steps = mapOf<String, () -> String>(
            "arena" to ::arena, "dojo" to ::dojo, "dive" to ::dive, "daily" to ::daily, "mail" to ::mail, "tower" to ::tower,
            "mines" to { dungeon(L.MINES) }, "pets" to { dungeon(L.PETS) }, "raid" to ::raid, "vip" to ::vip,
            "patrol" to ::patrol, "donate" to ::donate, "voyage" to ::voyage,
        )
        val results = progress.parts
        val finished = results.map { it.first }.toSet()
        for ((i, part) in Parts.ALL.withIndex()) {
            val following = Parts.ALL.getOrNull(i + 1)
            if (part in finished) continue
            val tries = (progress.tries[part] ?: 0) + 1
            progress.tries[part] = tries
            if (tries > PART_RESTARTS + 1) {
                Log.error("Routine: $part broke the run ${tries - 1} times, skipping it")
                results.add(part to Parts.FAILED)
                continue
            }
            Log.info("Routine: $part" + if (tries > 1) " (again after a recovery, try $tries)" else "")
            val status = try {
                steps.getValue(part)()
            } catch (e: NavigationError) {
                Log.error("Routine: $part failed: ${e.message}"); Parts.FAILED
            } catch (e: PlayError) {
                Log.error("Routine: $part failed: ${e.message}"); Parts.FAILED
            }
            results.add(part to status)
            if (!(part in Parts.MODES && following in Parts.MODES && backToModes())) {
                try {
                    nav.goToLobby()
                } catch (e: NavigationError) {
                    Log.error("Routine: could not get back to the lobby after $part: ${e.message}")
                    // Stuck where the part broke: every next part would fail the same way.
                    if (status == Parts.FAILED) throw StuckError("Stuck after $part failed: ${e.message}")
                }
            }
        }
        return results
    }

    // --- parts ---

    open fun arena(): String {
        if (!openMode(L.ARENA)) {
            Log.info("Arena: closed for now")
            return Parts.SKIPPED
        }
        repeat(Config.MAX_MODE_ACTIONS) {
            val screen = waitFor("arena screen") { img, texts -> claimOr(texts) { ModeScreens.parseArena(img, it, ocr) } }
            if (screen.tickets < 1) {
                Log.info("Arena: no tickets left")
                return Parts.DONE
            }
            press(screen.challenge) { ModeScreens.parseArenaOpponents(it) != null }
            var panel = waitFor("arena opponent list") { img, texts -> claimOr(texts) { ModeScreens.parseArenaOpponents(it, img, ocr) } }
            var choice = ModeScreens.pickOpponent(panel.ownPower, panel.opponents)
            if (choice == null && panel.freeRefresh != null) {
                Log.info("Arena: every opponent is stronger, using the free refresh")
                tap(panel.freeRefresh!!)
                clock.sleep(Config.UI_SETTLE)
                panel = waitFor("arena opponent list") { img, texts -> claimOr(texts) { ModeScreens.parseArenaOpponents(it, img, ocr) } }
                choice = ModeScreens.pickOpponent(panel.ownPower, panel.opponents)
            }
            if (choice == null) {
                if (panel.opponents.isEmpty()) fail("No arena opponents recognized")
                choice = panel.opponents.minBy { it.power }
            }
            Log.info("Arena: power ${panel.ownPower} vs ${choice.power} of ${panel.opponents.map { it.power }} (${screen.tickets} tickets)")
            tap(choice.challenge!!)
            fight()
        }
        fail("Arena did not run out of tickets")
    }

    /** Climb until the first defeat or no tickets. After a win, "Próximo piso" starts the next floor right
     * away while another ticket is left; never for the last ticket (it could offer tickets for gems). */
    open fun tower(): String {
        openMode(L.TOWER)
        var tickets = 0
        while (true) {  // no action limit: each cleared tower's chest gives tickets back
            if (tickets < 1) {  // read the tower screen (at the start, or after "Confirmar")
                val screen = waitFor("tower screen") { _, texts -> claimOr(texts, ::towerOrChest) }
                tickets = screen.tickets
                if (tickets < 1) {
                    Log.info("Tower: no tickets left")
                    return Parts.DONE
                }
                Log.info("Tower: challenge ($tickets tickets)")
                press(screen.challenge)
            }
            val result = fight(nextFloor = tickets > 1)
            if (!result.victory) return Parts.DONE
            tickets = if (result.nextFloor != null) tickets - 1 else 0  // 0: back on the tower screen
            if (tickets > 0) Log.info("Tower: next floor ($tickets tickets)")
        }
    }

    open fun dungeon(label: Label): String {
        openMode(label)
        val name = label.variants[0]
        var lost = false
        repeat(Config.MAX_MODE_ACTIONS) {
            val popup = waitFor("dungeon popup") { _, texts -> claimOr(texts, ModeScreens::parseDungeonPopup) }
            when {
                popup.tickets < 1 -> {
                    if (popup.ad == null || !ads) {
                        Log.info("$name: no tickets left")
                        return Parts.DONE
                    }
                    Log.info("$name: watching an ad for a ticket")
                    device.tap(popup.ad.center, settle = Config.VIDEO_SETTLE)
                }
                lost -> {
                    val sweep = popup.sweep ?: fail("Sweep button not found")
                    Log.info("$name: sweeping the previous stage (${popup.tickets} tickets)")
                    tap(sweep)
                }
                else -> {
                    val challenge = popup.challenge ?: fail("Challenge button not found")
                    Log.info("$name: challenging difficulty ${popup.difficulty}")
                    press(challenge)
                    lost = !fight().victory
                }
            }
        }
        fail("Dungeon did not run out of tickets")
    }

    open fun dojo(): String {
        if (!openMode(L.DOJO)) {
            Log.info("Dojo: closed for now")
            return Parts.SKIPPED
        }
        repeat(Config.MAX_MODE_ACTIONS) {
            val screen = waitFor("dojo screen") { img, texts -> claimOr(texts) { ModeScreens.parseDojo(img, it, ocr) } }
            when {
                screen.chest != null -> {
                    Log.info("Dojo: claiming the progress chest")
                    tap(screen.chest)
                    clock.sleep(Config.UI_SETTLE)
                }
                screen.tickets < 1 || screen.challenge == null -> {
                    Log.info("Dojo: no tickets left")
                    return Parts.DONE
                }
                else -> {
                    Log.info("Dojo: challenge (${screen.tickets} tickets)")
                    press(screen.challenge)
                    fight()
                }
            }
        }
        fail("Dojo did not run out of tickets")
    }

    open fun dive(): String {
        if (!openMode(L.DIVE)) {
            Log.info("Dungeon Dive: closed for now")
            return Parts.SKIPPED
        }
        repeat(Config.MAX_MODE_ACTIONS) {
            val screen = waitFor("dungeon dive screen") { _, texts -> claimOr(texts, ModeScreens::parseDive) }
            if (screen.tickets < 1) {
                Log.info("Dungeon Dive: no tickets left")
                return Parts.DONE
            }
            Log.info("Dungeon Dive: challenge (${screen.tickets} tickets)")
            press(screen.challenge)
            Log.info("Dungeon Dive finished: ${playLevel!!().value}")
        }
        fail("Dungeon Dive did not run out of tickets")
    }

    open fun daily(): String {
        if (!openMenu(L.MENU_DAILY)) return Parts.SKIPPED
        tap(waitFor("daily rewards popup") { _, texts -> ModeScreens.dailyClaim(texts) })
        try {
            val claim = waitFor("daily reward web page") { _, texts -> find(texts, L.DAILY_WEB_CLAIM) }
            Log.info("Daily rewards: claiming on the web page")
            tap(claim)
            clock.sleep(Config.VIDEO_SETTLE)
        } finally {
            backToGame()
        }
        return Parts.DONE
    }

    open fun mail(): String {
        if (!openMenu(L.MENU_MAIL)) return Parts.SKIPPED
        tap(waitFor("mail popup") { _, texts -> ModeScreens.mailClaimAll(texts) })
        Log.info("Mail: claim all")
        clock.sleep(Config.UI_SETTLE)
        waitFor("mail popup") { _, texts -> claimOr(texts, ModeScreens::mailClaimAll) }
        return Parts.DONE
    }

    open fun raid(): String {
        val texts = lobbyTexts()
        if (!ModeScreens.inGuild(texts)) {
            Log.info("Not in a guild, skipping the raid")
            return Parts.SKIPPED
        }
        device.tap(Config.GUILD_BUTTON)
        tap(waitFor("guild map") { _, t -> find(t, L.RAID_BOSS) })
        repeat(Config.MAX_MODE_ACTIONS) {
            val screen = waitFor("raid screen") { _, t -> ModeScreens.parseRaid(t) }
            if (screen.attempts < 1) {
                Log.info("Raid: no attempts left")
                return Parts.DONE
            }
            Log.info("Raid: ${screen.attempts} attempts left")
            press(screen.challenge)
            fight()
        }
        fail("Raid did not run out of attempts")
    }

    open fun patrol(): String {
        val texts = lobbyTexts()
        val button = ModeScreens.patrolButton(texts) ?: fail("Patrol button not found in the lobby")
        tap(button)
        var popup = waitFor("patrol popup") { _, t -> claimOr(t, ModeScreens::parsePatrol) }
        patrolWait = popup.elapsed?.let { maxOf(0, Config.PATROL_CLAIM_AFTER - it).toDouble() }
        val elapsed = popup.elapsed
        // An unreadable counter is claimed too: past its 8 h cap it shows no time any more (a claim is free).
        if (elapsed == null || elapsed >= Config.PATROL_CLAIM_AFTER) {
            Log.info("Patrol: claiming the reward (${elapsed?.let { "${it / 3600}:${"%02d".format(it % 3600 / 60)}" } ?: "counter unreadable"})")
            tap(popup.claim)
            patrolWait = Config.PATROL_CLAIM_AFTER.toDouble()
            clock.sleep(Config.UI_SETTLE)
            popup = waitFor("patrol popup") { _, t -> claimOr(t, ModeScreens::parsePatrol) }
        } else {
            Log.info("Patrol: not claiming yet (counter ${elapsed / 3600}:${"%02d".format(elapsed % 3600 / 60)})")
        }
        tap(popup.quick)
        repeat(Config.MAX_MODE_ACTIONS) {
            val (quick, energy) = waitFor("quick patrol popup") { img, t ->
                claimOr(t) { tt -> ModeScreens.parseQuickPatrol(img, tt)?.let { it to (Screens.parseEnergy(tt) ?: 0) } }
            }
            when {
                quick.video != null && ads -> {
                    Log.info("Patrol: quick patrol with a free video")
                    tap(quick.video)
                    clock.sleep(Config.VIDEO_SETTLE)
                }
                quick.energy != null && energy >= quick.energyCost -> {
                    Log.info("Patrol: quick patrol for ${quick.energyCost} energy ($energy)")
                    tap(quick.energy)
                    clock.sleep(Config.UI_SETTLE)
                }
                else -> {
                    Log.info("Patrol: no free quick patrol left")
                    return Parts.DONE
                }
            }
        }
        fail("Quick patrol did not run out")
    }

    open fun donate(): String {
        val texts = lobbyTexts()
        if (!ModeScreens.inGuild(texts)) {
            Log.info("Not in a guild, skipping the donation")
            return Parts.SKIPPED
        }
        device.tap(Config.GUILD_BUTTON)
        tap(waitFor("guild map") { _, t -> ModeScreens.guildHall(t) })
        tap(waitFor("guild hall") { _, t -> ModeScreens.guildHallDonate(t) })
        waitFor("donation popup") { _, t -> find(t, L.DONATION_TITLE) }
        repeat(Config.DONATE_FREE_MAX) {
            val t = waitFor("donation popup") { _, tt -> claimOr(tt) { x -> if (find(x, L.DONATION_TITLE) != null) x else null } }
            val free = ModeScreens.freeDonation(t)
            if (free == null) {
                Log.info("Guild donation: no free donation left")
                return Parts.DONE
            }
            Log.info("Guild donation: free donation")
            tap(free)
            waitChange { x -> ModeScreens.freeDonation(x) == null }  // never decide on a stale "Gratis" frame
        }
        return Parts.DONE
    }

    /** Guild harbour ("Viajes"): collect the ships that are back, then plunder rival ships while attempts
     *  are left. Skipped outside a guild or without the harbour on the guild map. */
    open fun voyage(): String {
        var texts = lobbyTexts()
        if (!ModeScreens.inGuild(texts)) {
            Log.info("Not in a guild, skipping the voyages")
            return Parts.SKIPPED
        }
        val own = ModeScreens.parseOwnPower(texts) ?: ModeScreens.parseOwnPower(ocr.read(capture().first, Config.LOBBY_POWER_REGION))
        device.tap(Config.GUILD_BUTTON)
        texts = waitFor("guild map") { _, t -> if (ModeScreens.guildHall(t) != null || find(t, L.RAID_BOSS) != null) t else null }
        val harbour = ModeScreens.voyagesLabel(texts)
        if (harbour == null) {
            Log.info("No voyages on the guild map, skipping")
            return Parts.SKIPPED
        }
        tap(harbour)
        var screen: ModeScreens.VoyageScreen
        var actions = 0
        while (true) {
            screen = waitFor("voyages screen") { _, t -> claimOr(t, ModeScreens::parseVoyages) }
            val collect = screen.collect ?: break
            if (++actions > Config.MAX_MODE_ACTIONS) fail("Voyages did not stop showing ships to collect")
            Log.info("Voyages: collecting a ship that is back")
            tap(collect)
            waitChange { find(it, L.VOYAGE_COLLECT, exact = true) == null }  // never tap it twice
        }
        Log.info("Voyages: ${screen.voyagesLeft ?: "?"} left today")
        val tab = screen.plunderTab ?: fail("Plunder tab not found on the voyages screen")
        if (own == null) {
            Log.info("Plunder: our power not read in the lobby, skipping it")
            return Parts.DONE
        }
        tap(tab)
        return plunder(own)
    }

    /** Rival ships: while attempts are left, the best tier whose defender is weaker than us. No ship like
     *  that: the free refresh once, then stop. */
    private fun plunder(own: Long): String {
        var refreshed = false
        repeat(Config.MAX_MODE_ACTIONS) {
            val screen = waitFor("plunder screen") { _, t -> claimOr(t) { x -> ModeScreens.parsePlunder(x) } }
            if (screen.attempts == null || screen.attempts == 0) {
                Log.info("Plunder: no attempts left")
                return Parts.DONE
            }
            val ships = readShips()
            val i = ModeScreens.pickShip(own, ships)
            Log.info("Plunder: power $own, ships ${ships.map { s -> listOf(s.name, s.tier?.let { L.SHIP_TIERS[it].variants[0] } ?: "?", s.power, if (s.plundered) "done" else "") }}")
            if (i == null) {
                val refresh = screen.freeRefresh
                if (refresh != null && !refreshed) {
                    Log.info("Plunder: no weaker ship to plunder, using the free refresh")
                    tap(refresh)
                    refreshed = true
                    clock.sleep(Config.UI_SETTLE)
                    return@repeat
                }
                Log.info("Plunder: no weaker ship to plunder")
                return Parts.DONE
            }
            val ship = selectShip(ships[i])
            Log.info("Plunder: attacking ${ship.name} (${L.SHIP_TIERS[ship.tier!!].variants[0]}, power ${ship.power})")
            press(ship.button ?: fail("The rival ship's plunder button was not read"))
            fight()
        }
        fail("Plunder did not run out of attempts")
    }

    /** The selected ship's panel, once it shows another ship than `previous` (or after CHANGE_TIMEOUT: a
     *  single ship never changes). */
    private fun shipPanel(previous: Pair<Int?, Long?>? = null): ModeScreens.Ship {
        if (previous != null) waitChange { ModeScreens.parsePlunder(it)?.ship?.let { s -> s.id != previous } == true }
        return waitFor("rival ship panel") { img, t -> ModeScreens.parsePlunder(t, img, ocr)?.ship }
    }

    /** Every rival ship's panel: tap one ship, then the › arrow until the first one shows again. */
    private fun readShips(): List<ModeScreens.Ship> {
        val img = capture().first
        val spots = ModeScreens.shipSpots(img)
        if (spots.isEmpty()) fail("No rival ships found", img)
        device.tap(spots[0])
        val ships = arrayListOf(shipPanel())
        repeat(Config.PLUNDER_MAX_SHIPS) {
            device.tap(Config.PLUNDER_NEXT)
            val ship = shipPanel(ships.last().id)
            if (ship.id == ships[0].id) return ships
            ships.add(ship)
        }
        return ships
    }

    /** Step with the › arrow until the wanted ship's panel shows. */
    private fun selectShip(wanted: ModeScreens.Ship): ModeScreens.Ship {
        var ship = shipPanel()
        repeat(Config.PLUNDER_MAX_SHIPS) {
            if (ship.id == wanted.id) return ship
            device.tap(Config.PLUNDER_NEXT)
            ship = shipPanel(ship.id)
        }
        fail("The chosen rival ship did not show again")
    }

    open fun vip(): String {
        val texts = lobbyTexts()
        val icon = ModeScreens.vipCardsIcon(texts)
        if (icon == null) {
            Log.info("No VIP cards icon in the lobby, skipping")
            return Parts.SKIPPED
        }
        tap(icon)
        tap(waitFor("VIP cards screen") { _, t -> ModeScreens.vipClaimAll(t) })
        Log.info("VIP cards: claim all")
        clock.sleep(Config.UI_SETTLE)
        waitFor("VIP cards screen") { _, t -> claimOr(t, ModeScreens::vipClaimAll) }
        return Parts.DONE
    }

    // --- steps ---

    internal open fun openMode(label: Label): Boolean {
        var texts = capture().second
        if (!ModeScreens.isModesList(texts)) {
            nav.goToLobby()
            device.tap(Config.MODES_BUTTON)
            texts = waitFor("modes list") { _, t -> if (ModeScreens.isModesList(t)) t else null }
        }
        var scrolled = false
        for (i in 0 until Config.MODES_MAX_SCROLLS) {
            if (find(texts, L.ARENA, exact = true) != null) break
            Log.info("Modes list scrolled down, scrolling to the top")
            device.swipe(Config.MODES_SCROLL_UP.first, Config.MODES_SCROLL_UP.second, duration = Config.SCROLL_DURATION)
            texts = capture().second
            scrolled = true
        }
        var entry = ModeScreens.modeEntry(texts, label)
        while (scrolled && entry != null) {  // inertia: only tap a card seen twice in the same place
            texts = capture().second
            val again = ModeScreens.modeEntry(texts, label)
            scrolled = !(again != null && abs(again.center.y - entry.center.y) < 20)
            entry = again
        }
        if (entry == null) fail("${label.variants[0]} not found in the modes list")
        if (ModeScreens.modeClosed(texts, entry)) return false
        tap(entry)
        return true
    }

    private fun openMenu(label: Label): Boolean {
        lobbyTexts()
        device.tap(Config.MENU_BUTTON)
        val deadline = clock.now() + SCREEN_TIMEOUT
        while (clock.now() < deadline) {
            val texts = capture().second
            if (ModeScreens.menuEntry(texts, L.MENU_MAIL) != null) {
                val entry = ModeScreens.menuEntry(texts, label)
                if (entry != null) {
                    tap(entry)
                    return true
                }
                break
            }
            clock.sleep(Config.POLL_INTERVAL)
        }
        Log.info("No ${label.variants[0]} in the lobby menu, skipping")
        return false
    }

    private fun backToGame() {
        repeat(Config.BROWSER_BACK_MAX) {
            if (device.foregroundPackage() == Config.PACKAGE) return
            device.back()
        }
        // The phone may not go back to the game from the browser: bring it to the front.
        device.launch(Config.PACKAGE)
        if (device.foregroundPackage() != Config.PACKAGE) fail("Could not get back to the game from the browser")
    }

    internal open fun backToModes(): Boolean {
        repeat(MAX_BACK_STEPS) {
            val (img, texts) = capture()
            if (ModeScreens.isModesList(texts)) return true
            val closeText = Screens.popupClose(texts) ?: find(texts, L.TAP_TO_CLAIM)  // or a reward banner (the tower chest's)
            when {
                closeText != null -> tap(closeText)
                else -> {
                    val closeX = Screens.closeButton(img)
                    val back = if (closeX == null) ModeScreens.backArrow(img) else null
                    when {
                        closeX != null -> device.tap(closeX)
                        back != null -> device.tap(back)
                        ModeScreens.towerCleared(texts) -> device.tap(Config.TOWER_CHEST)  // no arrow: the chest is the way out
                        else -> clock.sleep(Config.UI_SETTLE)
                    }
                }
            }
        }
        Log.info("Could not get back to the modes list")
        return false
    }

    /** Wait out a mode/raid fight, picking skills (Dojo, raid) by the build. Never taps "Skip" (paid VIP
     * offer). With `nextFloor`, a tower win goes on with "Próximo piso" (when shown) instead of "Confirmar";
     * the result's nextFloor says which one was tapped. */
    internal open fun fight(nextFloor: Boolean = false): ModeScreens.FightResult {
        val deadline = clock.now() + Config.MODE_FIGHT_TIMEOUT
        var img: Frame? = null
        val state = BuildState()  // skills taken in this fight
        var learned: List<String>? = null  // the last offer learned
        while (clock.now() < deadline) {
            val c = capture()
            img = c.first
            var result = ModeScreens.parseFightResult(c.second)
            if (result != null) {
                Log.info("Fight finished: ${if (result.victory) "victory" else "defeat"}")
                if (!(nextFloor && result.victory)) result = ModeScreens.FightResult(result.victory, result.button)
                tap(result.nextFloor ?: result.button)
                // The next fight follows: never read this win again on a stale frame.
                if (result.nextFloor != null) waitChange { ModeScreens.parseFightResult(it) == null }
                return result
            }
            val choice = ModeScreens.parseSkillChoice(c.second)
            if (choice == null) {
                clock.sleep(Config.POLL_INTERVAL)
                continue
            }
            val skills = choiceSkills(c.second, choice)
            val order = Choice.shopOrder(skills, build, state, canReroll = false)!!  // wanted first, then rarest
            if (choice.chosen < choice.needed) {
                if (choice.chosen >= choice.cards.size) fail("Skill cards not recognized", c.first)
                val skill = skills[order[choice.chosen]]
                Log.info("Skill: ${skill.name} (${skill.rarity}, ${skill.damageType ?: "-"}, ${skill.role.ifEmpty { "-" }})")
                device.tap(choice.cards[order[choice.chosen]])
            } else {
                val offer = skills.map { it.name }
                if (offer != learned) order.take(choice.needed).forEach { state.take(skills[it]) }  // a repeat: the Learn tap did not land
                learned = offer
                tap(choice.learn)
            }
        }
        fail("Fight did not finish", img)
    }

    /** The skills on a Dojo / raid pick, in the order of choice.cards. A card whose name was not read counts
     * by its rarity only (the build never wants it). */
    private fun choiceSkills(texts: List<Text>, choice: ModeScreens.SkillChoice): List<Skill> {
        val below = Config.SKILL_CARD_TAP_BELOW_RARITY
        val named = Screens.parseSkillCards(texts).associateBy { it.tag.center.y + below }
        val rarities = texts.mapNotNull { t -> Screens.rarityName(t)?.let { t.center.y + below to it } }.toMap()
        return choice.cards.map { p ->
            val card = named[p.y]
            if (card != null) {
                val cat = catalog ?: Catalog(null).also { catalog = it }
                cat.lookup(card.name, card.description, card.rarity, L.active)
            } else {
                Skill("?", null, rarities[p.y] ?: "", null, "", "")
            }
        }
    }

    private fun towerOrChest(texts: List<Text>): ModeScreens.TowerScreen? {
        if (ModeScreens.towerCleared(texts)) {
            Log.info("Tower cleared: opening the reward chest")
            device.tap(Config.TOWER_CHEST)
            return null
        }
        return ModeScreens.parseTower(texts)
    }

    /** Tap away reward popups and popups that close by text; otherwise parse the screen. */
    private fun <T> claimOr(texts: List<Text>, parse: (List<Text>) -> T?): T? {
        val away = find(texts, L.TAP_TO_CLAIM) ?: Screens.popupClose(texts)
        if (away != null) {
            tap(away)
            return null
        }
        return parse(texts)
    }

    private fun lobbyTexts(): List<Text> {
        var texts: List<Text> = emptyList()
        repeat(LOBBY_RETRIES) {
            nav.goToLobby()
            texts = capture().second
            if (Screens.parseLobby(texts) != null) return texts
        }
        return texts
    }

    private fun waitChange(changed: (List<Text>) -> Boolean) {
        val deadline = clock.now() + Config.CHANGE_TIMEOUT
        while (!changed(capture().second) && clock.now() < deadline) clock.sleep(Config.POLL_INTERVAL)
    }

    private fun <T> waitFor(what: String, parse: (Frame, List<Text>) -> T?): T {
        val deadline = clock.now() + SCREEN_TIMEOUT
        var img: Frame? = null
        while (clock.now() < deadline) {
            val c = capture()
            img = c.first
            parse(c.first, c.second)?.let { return it }
            clock.sleep(Config.POLL_INTERVAL)
        }
        fail("Expected the $what", img)
    }

    private fun capture(): Pair<Frame, List<Text>> = nav.capture()

    private fun tap(t: Text) = device.tap(t.center)

    /** Tap a button that leaves the screen (a mode's Challenge). A tap the game ignored (a toast, still
     * settling) is tapped again while the button is still in place after PRESS_RETAP_AFTER s; a tap that
     * registered leaves the screen, so this never spends twice. `left` tells it worked when the button
     * stays visible under the next screen. */
    internal open fun press(button: Text, left: ((List<Text>) -> Boolean)? = null) {
        tap(button)
        repeat(PRESS_RETAPS) {
            val deadline = clock.now() + PRESS_RETAP_AFTER
            var texts: List<Text>
            while (true) {
                texts = capture().second
                if (if (left != null) left(texts) else !stillThere(button, texts)) return
                if (clock.now() > deadline) break
                clock.sleep(Config.POLL_INTERVAL)
            }
            if (!stillThere(button, texts)) return  // another screen (popup, loading): the caller's wait handles it
            Log.info("The tap on ${button.text} did not register, tapping again")
            tap(button)
        }
    }

    private fun fail(msg: String, img: Frame? = null): Nothing = nav.fail(msg, img ?: device.screenshot())
}
