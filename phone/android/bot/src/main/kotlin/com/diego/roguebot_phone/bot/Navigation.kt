package com.diego.roguebot_phone.bot

import kotlin.math.abs

/** Level screens goToLobby plays out instead of failing (a level left running). */
val ON_BOARD = setOf(LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY, LevelScreen.SHOP, LevelScreen.EVENT,
    LevelScreen.DICE_DUEL, LevelScreen.FLIP_CARDS, LevelScreen.REVIVE, LevelScreen.REVIVE_LOYALTY, LevelScreen.FORTUNE_TELLER,
    LevelScreen.PATH_CHOICE, LevelScreen.MINER, LevelScreen.CONTRACT, LevelScreen.ANVIL)

/** A level board (not fights or skill picks alone: dojo and raid fights have them too). */
fun onBoard(img: Frame, texts: List<Text>): Boolean {
    if (Screens.lobbyBehind(texts)) return false  // a popup over the lobby, whatever it looks like
    val kind = Screens.classifyLevelScreen(img, texts).kind
    if (kind == LevelScreen.SKILL_PICK) return find(texts, L.LEARN_SKILLS) == null
    return kind in ON_BOARD
}

/** Port of roguebot/navigation.py: from anywhere in the main UI to the start of the requested level. */

open class NavigationError(msg: String) : RuntimeException(msg)
open class LevelUnavailable(msg: String) : NavigationError(msg)
class StarsUnavailable(msg: String) : LevelUnavailable(msg)
class EliteUnavailable(msg: String) : LevelUnavailable(msg)
/** No Portal del Caos on this account (no World Map, not on it, or locked). */
class ChaosUnavailable(msg: String) : LevelUnavailable(msg)

/** Errors shown to the user by key (translated in the app), like emulator.EmulatorError. */
class BotError(val key: String, val args: Map<String, Any> = emptyMap()) : RuntimeException(key)

const val MAX_SCROLLS = 15
const val MAX_LOBBY_ATTEMPTS = 16
const val MAX_ENERGY_CLAIMS = 15
const val FEATURE_READS = 3
const val WORLD_READS = 3  // lobby reads for the level title (it tells the world) before opening the map anyway
const val VIDEO_COOLDOWN_REREADS = 3
const val MAX_ENERGY_REOPENS = 2
const val LEVEL_LOAD_TIMEOUT = 20.0
const val START_RETAP_AFTER = 4.0
const val START_RETAPS = 2
const val LANGUAGE_ATTEMPTS = 3

private fun samePlace(a: Text, b: Text) = abs(a.center.x - b.center.x) < 20 && abs(a.center.y - b.center.y) < 20

internal fun stillThere(button: Text, texts: List<Text>) = texts.any {
    it.norm == button.norm && abs(it.center.x - button.center.x) < 40 && abs(it.center.y - button.center.y) < 40
}

open class Navigator(
    val device: Device,
    val ocr: Ocr,
    val dryRun: Boolean = false,
    val ads: Boolean = false,
    val clock: Clock = SystemClock,
    val debug: DebugSink = DebugSink { _, name -> name },
    var world: String? = null,  // the world to play (Config.WORLDS), null = whichever the lobby shows
) {
    var resumeLevel: (() -> Any)? = null  // plays an interrupted run to its end

    // --- public API ---

    fun startLatest(mode: Mode): Int? {
        val lobby = setMode(mode)
        Log.info("Starting latest ${mode.value} level: ${lobby.levelTitle}")
        pressStart(lobby.startButton, mode)
        return parseLevelNumber(lobby.levelTitle ?: "")
    }

    fun startLastBeaten(mode: Mode): Int {
        val lobby = setMode(mode)
        val latest = parseLevelNumber(lobby.levelTitle ?: "")
        if (latest == null || latest < 2) fail("No beaten ${mode.value} level (lobby level: ${lobby.levelTitle})", device.screenshot(), ::StarsUnavailable)
        startStarChallenge(mode, latest - 1)
        return latest - 1
    }

    open fun startStarChallenge(mode: Mode, level: Int) {
        openStarList(mode)
        val card = scrollTo(level)
        Log.info("Starting ${mode.value} star challenge: ${card.header.text}")
        pressStart(card.button!!, mode)
    }

    fun startPendingStars(mode: Mode): Int? {
        openStarList(mode)
        var prev: List<Int>? = null
        repeat(MAX_SCROLLS) {
            val (img, texts) = capture()
            val cards = Screens.parseStarList(img, texts, ocr)
            val pending = cards.filter { it.button != null && it.stars < 3 }
            if (pending.isNotEmpty()) {
                var card = pending.maxBy { it.number }
                card = scrollTo(card.number)
                Log.info("Starting ${mode.value} star challenge for missing stars: ${card.header.text} (${card.stars}/3)")
                pressStart(card.button!!, mode)
                return card.number
            }
            val numbers = cards.map { it.number }
            if (numbers.isEmpty() || numbers == prev || numbers[0] == 1) {
                Log.info("Every beaten ${mode.value} level has 3 stars")
                return null
            }
            prev = numbers
            dragList(-Config.MAX_DRAG)
        }
        Log.info("Every beaten ${mode.value} level has 3 stars")
        return null
    }

    private fun openStarList(mode: Mode) {
        var lobby = setMode(mode)
        if (lobby.starsButton == null) lobby = lobbyUntil { it.starsButton != null }
        if (lobby.starsButton == null) fail("Desafio de Estrellas is not unlocked on this account", device.screenshot(), ::StarsUnavailable)
        tapText(lobby.starsButton!!)
        val (img, texts) = captureChange { Screens.isStarList(it) }
        if (!Screens.isStarList(texts)) fail("Desafio de Estrellas list did not open", img)
    }

    /** Just after opening the game (splash, loading, login popups): retry until the lobby shows. */
    fun waitForLobby(timeout: Double): Lobby {
        val deadline = clock.now() + timeout
        while (true) {
            try {
                return goToLobby()
            } catch (e: NavigationError) {
                if (clock.now() > deadline) throw BotError("err_game_load", mapOf("seconds" to timeout.toInt()))
            }
        }
    }

    fun detectLanguage(): String {
        L.setLanguage(null)
        var lang: String? = null
        var img: Frame? = null
        for (i in 0 until LANGUAGE_ATTEMPTS) {
            goToLobby()
            val c = capture()
            img = c.first
            lang = L.detectLanguage(c.second)
            if (lang != null) break
        }
        if (lang == null) fail("Could not detect the game language in the lobby", img!!)
        L.setLanguage(lang)
        Log.info("Game language: $lang")
        return lang
    }

    /** Open the energy popup and take every free option (Daily Pack, videos). Never the gem button. */
    fun claimFreeEnergy(): Int {
        goToLobby()
        device.tap(Config.ENERGY_ICON)
        var reopened = 0
        var rereads = 0
        var img: Frame? = null
        repeat(MAX_ENERGY_CLAIMS) {
            val c = capture()
            img = c.first
            val texts = c.second
            // The claimed energy shows over the popup and hides its video button and counter: claim it first.
            val reward = if (Screens.popupClose(texts) == null) find(texts, L.TAP_TO_CLAIM) else null
            if (reward != null) {
                tapText(reward)
                return@repeat
            }
            val offers = Screens.parseEnergyPopup(c.first, texts)
            if (offers == null) {
                val close = Screens.popupClose(texts)?.center ?: Screens.closeButton(c.first)
                if (close != null) {  // a lobby popup came late, over or instead of the energy popup
                    Log.info("Closing popup")
                    device.tap(close)
                    if (reopened < MAX_ENERGY_REOPENS && capture().let { (i, t) -> openLobby(i, t) } != null) {
                        device.tap(Config.ENERGY_ICON)
                        reopened++
                    }
                } else {
                    clock.sleep(Config.UI_SETTLE)
                }
                return@repeat
            }
            when {
                offers.freePack != null -> {
                    Log.info("Claiming free Daily Pack energy")
                    tapText(offers.freePack)
                }
                offers.video != null && ads -> {
                    Log.info("Watching a video for energy")
                    device.tap(offers.video, settle = Config.VIDEO_SETTLE)
                }
                offers.videosLeft > 0 && ads && rereads < VIDEO_COOLDOWN_REREADS -> {
                    if (rereads == 0) save(c.first, "energy_cooldown")
                    Log.info("Videos left (${offers.videosLeft}) but no video button yet, waiting")
                    rereads++
                    clock.sleep(Config.VIDEO_SETTLE)
                }
                offers.videosLeft > 0 && !ads -> {
                    Log.info("No free energy left to claim (videos are off)")
                    device.tap(Config.ENERGY_POPUP_CLOSE)
                    return goToLobby().energy ?: 0
                }
                else -> {
                    Log.info("No free energy left to claim (screenshot: ${save(c.first, "energy_none")})")
                    device.tap(Config.ENERGY_POPUP_CLOSE)
                    return goToLobby().energy ?: 0
                }
            }
        }
        fail("Energy popup did not settle", img!!)
    }

    // --- steps ---

    /** The lobby with nothing over it (open for tests: their frames are blank). */
    open fun openLobby(img: Frame, texts: List<Text>): Lobby? = Screens.openLobby(img, texts)

    open fun goToLobby(): Lobby {
        var handTaps = 0
        var unknown = 0  // frames in a row on a popup over the lobby that nothing below recognized
        var img: Frame? = null
        repeat(MAX_LOBBY_ATTEMPTS + Config.TUTORIAL_MAX_STEPS) {
            val c = capture()
            img = c.first
            val texts = c.second
            val hand = if (handTaps < Config.TUTORIAL_MAX_STEPS) Screens.tutorialHand(c.first) else null
            if (hand != null) {
                Log.info("Following the tutorial hand")
                device.tap(hand)
                handTaps++
                return@repeat
            }
            if (Screens.updateRequired(texts)) throw BotError("err_game_update")
            val resume = Screens.resumePrompt(texts)
            if (resume != null) {
                val play = resumeLevel ?: fail("An interrupted level is waiting to be resumed", c.first)
                Log.info("Resuming the interrupted level")
                tapText(resume)
                play()
                return@repeat
            }
            val resync = find(texts, L.RESYNC, exact = true)  // "Servidor desconectado"
            if (resync != null) {
                Log.info("The game lost its server, resyncing")
                tapText(resync)
                return@repeat
            }
            openLobby(c.first, texts)?.let { return it }
            val closeText = Screens.popupClose(texts) ?: find(texts, L.TAP_TO_CLAIM)  // or a reward banner (the tower chest's)
            val closeX by lazy { Screens.closeButton(c.first) }  // template matching: only when needed
            val back by lazy { ModeScreens.backArrow(c.first) }
            val end by lazy { endButton(c.first, texts) }
            val more = find(texts, L.TAP_TO_CONTINUE)  // news carousel, rewards of an opened bag ("Bolsa de adepto")
            when {
                Screens.isLoading(texts) -> clock.sleep(Config.UI_SETTLE)
                closeText != null -> { Log.info("Closing popup"); tapText(closeText) }
                closeX != null -> { Log.info("Closing popup (✕)"); device.tap(closeX!!) }
                // A level or mode fight ended and nothing took its result (a part that failed in it).
                end != null -> { Log.info("Leaving a result screen"); device.tap(end!!) }
                more != null -> { Log.info("Tapping to continue"); tapText(more) }
                // A level is still running (goToLobby can't leave it). Twice: a screen sliding in can look like one.
                resumeLevel != null && onBoard(c.first, texts) && capture().let { (i, t) -> onBoard(i, t) } -> { Log.info("A level is on screen: playing it out"); resumeLevel!!() }
                Screens.isStarList(texts) -> { Log.info("In star challenge list, going back"); device.tap(Config.LIST_BACK) }
                back != null -> { Log.info("In a menu, going back"); device.tap(back!!) }
                ModeScreens.towerCleared(texts) -> { Log.info("Tower cleared: opening the reward chest"); device.tap(Config.TOWER_CHEST) }
                Screens.footerVisible(c.first) -> { Log.info("Not in Aventura lobby, tapping footer tab"); device.tap(Config.AVENTURA_TAB) }
                // A popup we don't know (new seasonal events): improvise after a few frames (its "para cerrar" may blink).
                Screens.lobbyBehind(texts) -> {
                    unknown++
                    if (unknown >= Config.UNKNOWN_POPUP_PATIENCE) {
                        improviseClose(c.first, texts)
                        unknown = 0
                    } else {
                        clock.sleep(Config.UI_SETTLE)
                    }
                }
                !leaveOtherApp() -> clock.sleep(Config.UI_SETTLE)  // loading or a screen we don't know: wait
            }
        }
        fail("Could not reach the Aventura lobby", img!!)
    }

    /** An unknown popup over the lobby: its ✕ at another size, else a tap outside it (the dimmed footer),
     *  never inside it (popups hold purchase buttons). The frame is saved to add it later. */
    fun improviseClose(img: Frame, texts: List<Text>) {
        val path = save(img, "popup_unknown")
        val closeX = Screens.closeButtonAnySize(img)
        when {
            closeX != null -> { Log.info("Unknown popup: closing its ✕ (screenshot: $path)"); device.tap(closeX) }
            Screens.outsideTapClear(texts) -> { Log.info("Unknown popup: tapping outside it (screenshot: $path)"); device.tap(Config.POPUP_OUTSIDE_TAP) }
            else -> { Log.info("Unknown popup with text where the bot would tap outside it: waiting (screenshot: $path)"); clock.sleep(Config.UI_SETTLE) }
        }
    }

    /** The button of a level end (VICTORIA/DERROTA + Continuar/Confirmar) or mode fight result screen. */
    fun endButton(img: Frame, texts: List<Text>): P? {
        val state = Screens.classifyLevelScreen(img, texts)
        if (state.kind == LevelScreen.VICTORY || state.kind == LevelScreen.DEFEAT) return state.tap
        return ModeScreens.parseFightResult(texts)?.button?.center
    }

    /** Another app is in front of the game (an ad for another app, or the page it opened): Back, bring the
     * game to the front; an ad that only closes by tapping it is tapped and left the same way. */
    fun leaveOtherApp(): Boolean {
        val pkg = device.foregroundPackage()
        if (pkg == null || pkg == Config.PACKAGE) return false
        Log.info("Another app is in front ($pkg), going back to the game")
        for (tapAd in listOf(false, true)) {
            if (tapAd) {
                Log.info("Tapping the ad to close it")
                device.tap(Config.OTHER_APP_AD_TAP, settle = Config.VIDEO_SETTLE)
            }
            repeat(Config.BROWSER_BACK_MAX) {
                if (device.foregroundPackage() == Config.PACKAGE) return true
                device.back()
            }
            device.launch(Config.PACKAGE)
            if (device.foregroundPackage() == Config.PACKAGE) return true
        }
        return true
    }

    internal fun setMode(mode: Mode): Lobby {
        var lobby = lobbyUntil { it.mode == mode || it.hasElite }
        if (lobby.mode != mode && !lobby.hasElite) fail("Elite mode is not unlocked on this account", device.screenshot(), ::EliteUnavailable)
        if (lobby.mode != mode) {
            Log.info("Switching mode ${lobby.mode.value} -> ${mode.value}")
            device.tap(Config.ELITE_TOGGLE)
            val deadline = clock.now() + Config.CHANGE_TIMEOUT
            while (goToLobby().also { lobby = it }.mode != mode) {
                if (clock.now() > deadline) fail("Mode toggle did not switch to ${mode.value}", device.screenshot())
                clock.sleep(Config.POLL_INTERVAL)
            }
        }
        return setWorld(lobby)
    }

    /** Switch the lobby to the wanted world through the "Mapa Mundial" compass (the game remembers the
     *  world per mode, so this runs after the mode is set). A world that can't be entered (no map on this
     *  account, locked, unknown name) is given up for the session and the current world is played. */
    internal fun setWorld(lobby0: Lobby): Lobby {
        val name = world ?: return lobby0
        var lobby = lobby0
        val wanted = Config.WORLDS.indexOf(name) + 1
        if (lobby.world == null) lobby = lobbyUntil(WORLD_READS) { it.world != null }
        if (lobby.world == wanted) return lobby
        if (lobby.mapButton == null) lobby = lobbyUntil { it.mapButton != null }
        val button = lobby.mapButton
        if (button == null) {
            if (wanted == 1 && (lobby.world == null || lobby.world == 1)) return lobby  // an account without worlds is in the first one
            return noWorld("there is no World Map on this account", lobby)
        }
        Log.info("Switching world to ${name.replaceFirstChar(Char::uppercase)}")
        tapText(button)
        val (img, texts) = captureChange { Screens.parseWorldMap(it) != null }
        val island = Screens.parseWorldMap(texts)?.get(name)
        if (island == null) {
            save(img, "world")
            return noWorld("it is not on the World Map", goToLobby())
        }
        tapText(island)
        val deadline = clock.now() + Config.CHANGE_TIMEOUT
        while (Screens.parseWorldMap(capture().second) != null) {  // a locked world leaves the map open
            if (clock.now() > deadline) return noWorld("it is locked", goToLobby())
            clock.sleep(Config.POLL_INTERVAL)
        }
        lobby = lobbyUntil(WORLD_READS) { it.world == wanted }
        if (lobby.world != null && lobby.world != wanted) return noWorld("the lobby did not change to it", lobby)
        return lobby
    }

    private fun noWorld(why: String, lobby: Lobby): Lobby {
        Log.info("Can't switch to the world ${world?.replaceFirstChar(Char::uppercase)}: $why. Playing the current world")
        world = null
        return lobby
    }

    internal fun lobbyUntil(reads: Int = FEATURE_READS, ok: (Lobby) -> Boolean): Lobby {
        var lobby = goToLobby()
        for (i in 1 until reads) {
            if (ok(lobby)) break
            lobby = goToLobby()
        }
        return lobby
    }

    fun scrollTo(level: Int): Card {
        var prevNumbers: List<Int>? = null
        var prevTarget: Card? = null
        var img: Frame? = null
        repeat(MAX_SCROLLS) {
            val c = capture()
            img = c.first
            val cards = Screens.parseStarList(c.first, c.second, ocr)
            val numbers = cards.map { it.number }
            if (cards.isEmpty()) fail("No level cards recognized in the list", c.first)
            val target = cards.firstOrNull { it.number == level }
            if (target?.button != null) {
                if (prevTarget != null && samePlace(prevTarget!!.button!!, target.button)) return target
                prevTarget = target  // the list may still be gliding: only tap a button seen twice in place
                clock.sleep(Config.SCROLL_SETTLE)
                return@repeat
            }
            if (target != null && target.header.center.y < Config.LIST_BOTTOM - Config.HEADER_ABOVE_BUTTON) {
                fail("Level $level is locked", c.first, ::LevelUnavailable)
            }
            if (numbers == prevNumbers) fail("Level $level not found (list ends at ${numbers.last()})", c.first, ::LevelUnavailable)
            prevNumbers = numbers
            dragList(scrollDelta(cards, level))
        }
        fail("Level $level not reached after $MAX_SCROLLS scrolls", img!!)
    }

    private fun dragList(delta: Int) {
        val startY = if (delta > 0) Config.LIST_BOTTOM - 100 else Config.LIST_TOP + 100
        device.swipe(P(Config.SCROLL_X, startY), P(Config.SCROLL_X, startY - delta), duration = Config.SCROLL_DURATION)
    }

    open fun pressStart(button0: Text, mode: Mode) {
        var button = button0
        if (mode == Mode.ELITE) {
            tapText(button)  // opens the "Modo Élite" dialog; nothing is spent yet
            button = setEliteCost()
            if (dryRun) {
                Log.info("[dry-run] would tap '${button.text}' at ${button.center}")
                device.tap(Config.ELITE_DIALOG_CLOSE)
                return
            }
        } else if (dryRun) {
            Log.info("[dry-run] would tap '${button.text}' at ${button.center}")
            return
        }
        tapText(button)
        var deadline = clock.now() + LEVEL_LOAD_TIMEOUT
        var lastTap = clock.now()
        var retaps = 0
        var img: Frame? = null
        while (clock.now() < deadline) {
            val c = capture()
            img = c.first
            if (Screens.classifyLevelScreen(c.first, c.second).kind != LevelScreen.UNKNOWN) {
                Log.info("Level started")
                return
            }
            if (stillThere(button, c.second) && retaps < START_RETAPS && clock.now() - lastTap > START_RETAP_AFTER) {
                Log.info("Start tap did not register, tapping again")
                tapText(button)
                lastTap = clock.now(); retaps++
                deadline = maxOf(deadline, lastTap + LEVEL_LOAD_TIMEOUT)
            }
            clock.sleep(1.0)
        }
        fail("Level did not start (no in-level screen detected)", img ?: device.screenshot())
    }

    internal fun setEliteCost(): Text {
        var (img, texts) = capture()
        val energy = Screens.parseEnergy(texts) ?: fail("Could not read the energy counter", img)
        val affordable = Config.ELITE_COSTS.filter { it <= energy }
        if (affordable.isEmpty()) fail("Not enough energy for an elite run ($energy)", img)
        val target = affordable.max()
        repeat(2 * Config.ELITE_COSTS.size) {
            val dialog = Screens.parseEliteDialog(texts) ?: fail("Elite dialog not recognized", img)
            if (dialog.cost == target) {
                Log.info("Elite cost set to $target (energy $energy)")
                return dialog.startButton
            }
            device.tap(if (dialog.cost < target) Config.ELITE_COST_PLUS else Config.ELITE_COST_MINUS)
            val c = captureChange { t -> Screens.parseEliteDialog(t).let { d -> d == null || d.cost != dialog.cost } }
            img = c.first; texts = c.second
        }
        fail("Could not set elite cost to $target", img)
    }

    // --- Portal del Caos ---

    /** Open its node map and start the node that glows (a fork glows on each path: the lowest "Intensidad"
     *  is played, so runs go further). false, with nothing started, when its own energy can't pay the node. */
    fun startChaos(): Boolean {
        var (img, texts) = openChaos()
        val energy = Screens.chaosEnergy(texts)
        var (nodes, cards) = chaosCards(img)
        if (cards.isEmpty()) {  // read once more: a tap the map ignored, a node still hidden
            img = capture().first
            chaosCards(img).let { nodes = it.first; cards = it.second }
        }
        if (cards.isEmpty()) fail("No playable node on the Portal del Caos map", img, ::ChaosUnavailable)  // an unknown glow: no restart loop
        val (card, node) = cards.minBy { it.first.intensity }
        if (nodes.size > 1) {
            device.tap(node)
            captureChange { Screens.parseChaosCard(it) != null }
        }
        if (energy == null || card.cost == null || energy < card.cost) {
            Log.info("Portal del Caos: energy $energy, a node costs ${card.cost}: nothing to play")
            closeChaosCard(capture().first)
            return false
        }
        val name = L.CHAOS_INTENSITIES.getOrNull(card.intensity)?.variants?.get(0) ?: "boss"
        Log.info("Portal del Caos: starting a node (intensity $name, energy $energy, cost ${card.cost})")
        pressStart(card.start!!, Mode.NORMAL)
        return true
    }

    /** The glowing nodes, and the (card, node) of those that can be started. A single node's card stays open. */
    private fun chaosCards(img0: Frame): Pair<List<P>, List<Pair<Screens.ChaosCard, P>>> {
        val nodes = settledNodes(img0)
        val cards = ArrayList<Pair<Screens.ChaosCard, P>>()
        for (node in nodes) {
            device.tap(node)
            val (img, texts) = captureChange { Screens.parseChaosCard(it) != null }
            val card = Screens.parseChaosCard(texts)
            if (card == null) {  // not a node after all (two lit paths meeting look like one): try the others
                Log.info("Portal del Caos: nothing to play at $node")
                Screens.closeButton(img)?.let { device.tap(it) }
                continue
            }
            if (card.start != null) cards.add(card to node)
            if (nodes.size > 1 || card.start == null) closeChaosCard(img)  // read every card of a fork first
        }
        return nodes to cards
    }

    /** The glowing nodes once two frames in a row agree: back from a node, the map zooms in for a moment. */
    internal open fun settledNodes(img0: Frame): List<P> {
        var nodes = Screens.chaosNodes(img0)
        val deadline = clock.now() + Config.CHAOS_NODES_TIMEOUT
        while (clock.now() < deadline) {
            val (img, texts) = capture()
            val again = if (Screens.chaosMap(texts)) Screens.chaosNodes(img) else emptyList()
            if (again.isNotEmpty() && again.size == nodes.size && again.zip(nodes).all { (a, b) ->
                    kotlin.math.abs(a.x - b.x) <= Config.CHAOS_NODE_STILL && kotlin.math.abs(a.y - b.y) <= Config.CHAOS_NODE_STILL })
                return again
            nodes = again
            clock.sleep(Config.POLL_INTERVAL)
        }
        return nodes
    }

    /** The Portal del Caos's own energy (its map is opened to read it). */
    fun chaosEnergy(): Int? = Screens.chaosEnergy(openChaos().second)

    /** The node map: lobby → World Map → the portal. Reward popups on the way are claimed. Throws
     *  ChaosUnavailable when the account has no way in. */
    private fun openChaos(): Pair<Frame, List<Text>> {
        var c = capture()
        if (Screens.chaosMap(c.second)) return c
        var lobby = goToLobby()
        if (lobby.mapButton == null) lobby = lobbyUntil { it.mapButton != null }
        val button = lobby.mapButton ?: fail("There is no World Map on this account", capture().first, ::ChaosUnavailable)
        tapText(button)
        c = captureChange { Screens.parseWorldMap(it) != null }
        val portal = Screens.parseWorldMap(c.second)?.get(Config.CHAOS)
            ?: fail("The Portal del Caos is not on the World Map", c.first, ::ChaosUnavailable)
        tapText(portal)
        val deadline = clock.now() + Config.CHANGE_TIMEOUT + LEVEL_LOAD_TIMEOUT
        while (clock.now() < deadline) {
            c = capture()
            if (Screens.chaosMap(c.second)) return c
            val away = find(c.second, L.TAP_TO_CLAIM) ?: Screens.popupClose(c.second)
            val close = if (Screens.parseChaosCard(c.second) != null) Screens.closeButton(c.first) else null  // a card left open
            if (away != null) tapText(away) else if (close != null) device.tap(close)
            clock.sleep(Config.POLL_INTERVAL)
        }
        if (Screens.parseWorldMap(c.second) != null) fail("The Portal del Caos is locked", c.first, ::ChaosUnavailable)
        fail("The Portal del Caos map did not open", c.first)
    }

    private fun closeChaosCard(img: Frame) {
        val close = Screens.closeButton(img) ?: fail("The Portal del Caos node card has no ✕", img)
        device.tap(close)
        captureChange { Screens.chaosMap(it) }
    }

    // --- helpers ---

    /** Screenshot + OCR, past the rewards of an opened bag or chest ("Bolsa de aprendiz/adepto/maestro"): any
     *  reward can hold one, so the screen can cover any step. Only its "Toca para continuar" is ever tapped: a
     *  chest shows a gem button ("Uno más x10") right above it. The text blinks: a faded one is waited for. */
    open fun capture(): Pair<Frame, List<Text>> {
        repeat(Config.BAG_FRAMES - 1) {
            val img = device.screenshot()
            val texts = ocr.read(img)
            if (find(texts, L.SKIP_ANIMATION) == null) return img to texts
            val more = find(texts, L.TAP_TO_CONTINUE)
            if (more != null) {
                Log.info("Rewards of an opened bag: continuing")
                tapText(more)
            } else {
                clock.sleep(Config.POLL_INTERVAL)
            }
        }
        val img = device.screenshot()
        return img to ocr.read(img)
    }

    fun captureChange(changed: (List<Text>) -> Boolean): Pair<Frame, List<Text>> {
        val deadline = clock.now() + Config.CHANGE_TIMEOUT
        while (true) {
            val c = capture()
            if (changed(c.second) || clock.now() > deadline) return c
            clock.sleep(Config.POLL_INTERVAL)
        }
    }

    fun tapText(t: Text) = device.tap(t.center)

    fun save(img: Frame, name: String): String = debug.save(img, name)

    fun fail(msg: String, img: Frame, error: (String) -> NavigationError = ::NavigationError): Nothing {
        throw error("$msg (screenshot: ${save(img, "fail")})")
    }

    companion object {
        /** Pixels to scroll (positive = down) to bring the level's header to TARGET_HEADER_Y. */
        fun scrollDelta(cards: List<Card>, level: Int): Int {
            val ref = cards.minBy { abs(it.number - level) }
            val targetY = ref.header.center.y + (level - ref.number) * Config.CARD_PITCH
            var delta = targetY - Config.TARGET_HEADER_Y
            if (abs(delta) < Config.MIN_DRAG) delta = if (delta >= 0) Config.MIN_DRAG else -Config.MIN_DRAG
            return delta.coerceIn(-Config.MAX_DRAG, Config.MAX_DRAG)
        }
    }
}
