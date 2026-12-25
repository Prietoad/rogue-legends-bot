package com.diego.roguebot_phone.bot

import kotlin.math.abs

/** Port of roguebot/mode_screens.py: recognition for the full routine screens. Pure: no input. */
object ModeScreens {
    private val POWER_RE = Regex("^(\\d+(?:[.,]\\d+)?)\\s*([kmb]?)$")
    private val RATIO_RE = Regex("^(\\d+)\\s*/\\s*(\\d+)$")
    private val LEARN_RE = Regex("\\((\\d+)\\s*/\\s*(\\d+)\\)")
    private val TRAILING_NUMBER_RE = Regex("(\\d+)\\s*$")
    private val SCALE = mapOf("" to 1L, "k" to 1_000L, "m" to 1_000_000L, "b" to 1_000_000_000L)

    fun backArrow(img: Frame): P? = matchTemplate(img, Templates.backArrow, Config.BACK_ARROW_MIN_SCORE)

    /** "534,8k" -> 534800, "3,4m", "339k", "1045". */
    fun parsePower(s: String): Long? {
        val m = POWER_RE.find(s.trim().lowercase()) ?: return null
        val v = m.groupValues[1].replace(",", ".").toDouble() * SCALE.getValue(m.groupValues[2])
        return Math.rint(v).toLong()  // Python's round(): halves to even
    }

    /** The lobby's "Patrulla" button. OCR can join it with its neighbour ("Patrulla de Estrellas"): the button
     *  is then the left half of that text (its middle once opened the star list). */
    fun patrolButton(texts: List<Text>): Text? {
        val b = find(texts, L.PATROL) ?: return null
        return if (matches(b, L.STARS_BUTTON)) Text(b.text, b.x1, b.y1, (b.x1 + b.x2) / 2, b.y2) else b
    }

    fun inGuild(texts: List<Text>): Boolean = find(texts, L.GUILD_BUTTON, exact = true) != null

    fun vipCardsIcon(texts: List<Text>): Text? =
        texts.firstOrNull { matches(it, L.VIP_CARDS, exact = true) && it.center.x < Config.LOBBY_LEFT_ICONS_MAX_X }

    fun vipClaimAll(texts: List<Text>): Text? = texts.firstOrNull { matches(it, L.CLAIM_ALL, exact = true) && it.center.y > 2300 }

    /** The guild map's castle label; its second line "Gremio" counts too (the flag can garble "Sala de"). */
    fun guildHall(texts: List<Text>): Text? = find(texts, L.GUILD_HALL) ?: texts.firstOrNull {
        matches(it, L.GUILD_HALL_LOWER, exact = true) && it.center.y > Config.GUILD_HALL_LABEL_Y.first && it.center.y < Config.GUILD_HALL_LABEL_Y.second
    }

    fun guildHallDonate(texts: List<Text>): Text? = texts.firstOrNull { matches(it, L.DONATE, exact = true) && it.center.y > 2100 }

    fun freeDonation(texts: List<Text>): Text? {
        val title = find(texts, L.DONATION_TITLE) ?: return null
        return texts.firstOrNull { matches(it, L.FREE, exact = true) && it.center.y > title.center.y }
    }

    data class PatrolPopup(val claim: Text, val quick: Text, val elapsed: Int?)

    private val PATROL_TIME_RE = Regex("(\\d+):(\\d{2})(?::(\\d{2}))?\\s*$")

    fun patrolSeconds(text: String): Int? {
        val m = PATROL_TIME_RE.find(text) ?: return null
        val a = m.groupValues[1].toInt(); val b = m.groupValues[2].toInt(); val c = m.groupValues[3]
        return if (c.isNotEmpty()) a * 3600 + b * 60 + c.toInt() else a * 60 + b
    }

    fun parsePatrol(texts: List<Text>): PatrolPopup? {
        val timer = find(texts, L.PATROL_TIME)
        if (timer == null || find(texts, L.QUICK_PATROL_TEXT) != null) return null
        val row = texts.filter { it.center.y in Config.PATROL_BUTTONS_Y }
        val claim = row.firstOrNull { matches(it, L.PATROL_CLAIM, exact = true) }
        val quick = row.firstOrNull { matches(it, L.QUICK_PATROL) }
        return if (claim != null && quick != null) PatrolPopup(claim, quick, patrolSeconds(timer.norm)) else null
    }

    data class QuickPatrol(val video: Text?, val energy: Text?, val energyCost: Int = 0)

    private val ENERGY_COST_RE = Regex("^x\\s*(\\d+)$")

    private fun usesLeft(button: Text, texts: List<Text>): Int {
        val (lo, hi) = Config.REMAINING_BELOW_BUTTON
        for (t in texts) {
            val dy = t.center.y - button.center.y
            if (matches(t, L.REMAINING) && dy > lo && dy < hi && abs(t.center.x - button.center.x) < 150) {
                return TRAILING_NUMBER_RE.find(t.norm)?.groupValues?.get(1)?.toInt() ?: 0
            }
        }
        return 0
    }

    /** The energy option shows a cyan lightning left of its "x10"; a gem price would be purple. */
    private fun lightningIcon(img: Frame, label: Text): Boolean {
        val x = label.center.x; val y = label.center.y
        val x0 = maxOf(0, x - 150); val x1 = x - 35
        return img.fraction(x0, y - 45, x1, y + 45) { r, g, b ->
            val h = hsv(r, g, b)
            h[0] in 80..105 && h[1] > 90 && h[2] > 150
        } > Config.QUICK_PATROL_CYAN_MIN
    }

    fun parseQuickPatrol(img: Frame, texts: List<Text>): QuickPatrol? {
        if (find(texts, L.QUICK_PATROL_TEXT) == null) return null
        val video = texts.firstOrNull { matches(it, L.FREE, exact = true) && usesLeft(it, texts) > 0 }
        for (t in texts) {
            val m = ENERGY_COST_RE.find(t.norm)
            if (m != null && usesLeft(t, texts) > 0 && lightningIcon(img, t)) return QuickPatrol(video, t, m.groupValues[1].toInt())
        }
        return QuickPatrol(video, null, 0)
    }

    fun isModesList(texts: List<Text>): Boolean {
        val titles = listOf(L.ARENA, L.TOWER, L.MINES, L.PETS).map { find(texts, it, exact = it === L.ARENA) }
        return titles.count { it != null } >= 2 && find(texts, L.DIFFICULTY) == null
    }

    fun modeEntry(texts: List<Text>, label: Label): Text? = find(texts, label, exact = label === L.ARENA)

    fun modeClosed(texts: List<Text>, entry: Text): Boolean = texts.any {
        matches(it, L.ARENA_CLOSED) && it.center.y - entry.center.y in 1 until Config.MODE_SUBTITLE_BELOW
    }

    private fun bottomChallenge(texts: List<Text>): Text? = texts.firstOrNull { matches(it, L.CHALLENGE, exact = true) && it.center.y > 2300 }

    data class ArenaScreen(val challenge: Text, val tickets: Int)

    fun parseArena(img: Frame, texts: List<Text>, ocr: Ocr): ArenaScreen? {
        val title = find(texts, L.ARENA, exact = true)
        val button = bottomChallenge(texts)
        if (title == null || button == null || title.center.y >= Config.TOP_BAR_MAX_Y || find(texts, L.ARENA_PANEL) != null) return null
        val digits = ocr.read(img, Config.ARENA_TICKETS_REGION).filter { it.norm.isDigits() }
        if (digits.isEmpty()) return null
        return ArenaScreen(button, digits[0].norm.toInt())
    }

    data class Opponent(val power: Long, val challenge: Text?)
    data class ArenaOpponents(val ownPower: Long, val opponents: List<Opponent>, val freeRefresh: Text?)

    /** Where an opponent list shows our power, its rows and their powers. */
    private class PanelLayout(val title: Label, val ownY: Pair<Int, Int>, val ownRegion: Region, val rowsY: Pair<Int, Int>,
                              val powerX: Pair<Int, Int>, val powerBelow: Pair<Int, Int>)

    private val ARENA_PANEL = PanelLayout(L.ARENA_PANEL, Config.ARENA_POWER_Y, Config.ARENA_POWER_REGION, Config.ARENA_ROWS_Y,
        Config.ARENA_ROW_POWER_X, Config.ARENA_ROW_POWER_BELOW)
    private val PET_PANEL = PanelLayout(L.PET_PANEL, Config.PET_POWER_Y, Config.PET_POWER_REGION, Config.PET_ROWS_Y,
        Config.PET_ROW_POWER_X, Config.PET_ROW_POWER_BELOW)

    fun parseArenaOpponents(texts: List<Text>, img: Frame? = null, ocr: Ocr? = null) = parseOpponents(ARENA_PANEL, texts, img, ocr)

    /** Pet Battles "Elige oponente": 5 rows, 4 whole on screen. */
    fun parsePetOpponents(texts: List<Text>, img: Frame? = null, ocr: Ocr? = null) = parseOpponents(PET_PANEL, texts, img, ocr)

    /** An opponent panel. With [img] and [ocr], a power that full-frame OCR garbles ("3,3m" read as
     *  "'mε", seen live) is re-read from a crop, so no opponent is left out of the choice. */
    private fun parseOpponents(at: PanelLayout, texts: List<Text>, img: Frame?, ocr: Ocr?): ArenaOpponents? {
        fun cropPower(region: Region): Long? =
            if (img == null || ocr == null) null else ocr.read(img, region).firstNotNullOfOrNull { parsePower(it.norm) }

        if (find(texts, at.title) == null) return null
        val own = texts.firstNotNullOfOrNull { t ->
            if (t.center.y > at.ownY.first && t.center.y < at.ownY.second && t.center.x < at.ownRegion.x2) parsePower(t.norm) else null
        } ?: cropPower(at.ownRegion) ?: return null
        val opponents = ArrayList<Opponent>()
        for (b in texts) {
            if (!(matches(b, L.CHALLENGE, exact = true) && b.center.y > at.rowsY.first && b.center.y < at.rowsY.second)) continue
            val (lo, hi) = at.powerBelow
            val power = texts.firstNotNullOfOrNull { t ->
                val dy = t.center.y - b.center.y
                if (t.center.x > at.powerX.first && t.center.x < at.powerX.second && dy > lo && dy < hi) parsePower(t.norm) else null
            } ?: cropPower(Region(at.powerX.first, b.center.y + lo, at.powerX.second, b.center.y + hi))
            if (power != null) opponents.add(Opponent(power, b))
        }
        opponents.sortBy { it.challenge!!.center.y }  // list order, top first
        return ArenaOpponents(own, opponents, find(texts, L.FREE_REFRESH))
    }

    /** The lobby's "Batallas de Mascotas" icon, right column ("Fondo de Mascota Mítica" is on the left). */
    fun petBattlesIcon(texts: List<Text>): Text? =
        texts.firstOrNull { matches(it, L.PET_BATTLES_ICON) && it.center.x > Config.LOBBY_RIGHT_ICONS_MIN_X }

    /** `team`: "Mi equipo", the team screen with "Optimización Auto". */
    data class PetBattlesScreen(val challenge: Text, val team: Text, val tickets: Int)

    /** Pet Battles main screen (not under its opponent list, where its texts show dimmed). */
    fun parsePetBattles(img: Frame, texts: List<Text>, ocr: Ocr): PetBattlesScreen? {
        if (texts.none { matches(it, L.PET_BATTLES) && it.center.y < Config.TOP_BAR_MAX_Y } || find(texts, L.PET_PANEL) != null) return null
        val button = bottomChallenge(texts) ?: return null
        val team = find(texts, L.PET_TEAM) ?: return null
        val digits = ocr.read(img, Config.PET_TICKETS_REGION).firstOrNull { it.norm.isDigits() } ?: return null
        return PetBattlesScreen(button, team, digits.norm.toInt())
    }

    /** The highest opponent in the list (it gives the most arena points) that is not stronger than us,
     *  or null if all are stronger. [opponents] is in list order, top first. */
    fun pickOpponent(ownPower: Long, opponents: List<Opponent>): Opponent? = opponents.firstOrNull { it.power <= ownPower }

    data class TowerScreen(val challenge: Text, val tickets: Int)

    /** A whole tower beaten: the "Felicidades" screen with a reward chest (Config.TOWER_CHEST); no arrow, no button. */
    fun towerCleared(texts: List<Text>): Boolean = find(texts, L.TOWER_TITLE) != null && find(texts, L.TOWER_CLEARED) != null

    fun parseTower(texts: List<Text>): TowerScreen? {
        val button = bottomChallenge(texts)
        if (find(texts, L.TOWER_TITLE) == null || button == null) return null
        return texts.firstNotNullOfOrNull { t ->
            val m = RATIO_RE.find(t.norm)
            if (m != null && t.center.y < Config.TOP_BAR_MAX_Y) TowerScreen(button, m.groupValues[1].toInt()) else null
        }
    }

    data class DojoScreen(val challenge: Text?, val tickets: Int, val chest: Text?)

    fun parseDojo(img: Frame, texts: List<Text>, ocr: Ocr): DojoScreen? {
        val title = find(texts, L.DOJO)
        if (title == null || title.center.y >= Config.DOJO_TITLE_MAX_Y) return null
        val digits = ocr.read(img, Config.DOJO_TICKETS_REGION).filter { it.norm.isDigits() }
        if (digits.isEmpty()) return null
        val chest = texts.firstOrNull { matches(it, L.DOJO_CHEST, exact = true) && it.center.y > Config.DOJO_CHEST_Y.first && it.center.y < Config.DOJO_CHEST_Y.second }
        return DojoScreen(bottomChallenge(texts), digits[0].norm.toInt(), chest)
    }

    data class DiveScreen(val challenge: Text, val tickets: Int)

    fun parseDive(texts: List<Text>): DiveScreen? {
        val button = bottomChallenge(texts)
        if (button == null || find(texts, L.DIVE_REWARDS, exact = true) == null || find(texts, L.TOWER_TITLE) != null) return null
        return texts.firstNotNullOfOrNull { t ->
            val m = RATIO_RE.find(t.norm)
            if (m != null && t.center.y < Config.TOP_BAR_MAX_Y) DiveScreen(button, m.groupValues[1].toInt()) else null
        }
    }

    fun menuEntry(texts: List<Text>, label: Label): Text? = texts.firstOrNull { matches(it, label, exact = true) && it.center.x < Config.MENU_MAX_X }

    fun dailyClaim(texts: List<Text>): Text? {
        val title = find(texts, L.DAILY_TITLE) ?: return null
        return texts.firstOrNull { matches(it, L.DAILY_CLAIM, exact = true) && it.center.y > title.center.y }
    }

    fun mailClaimAll(texts: List<Text>): Text? {
        if (find(texts, L.MAIL_TITLE, exact = true) == null) return null
        return find(texts, L.CLAIM_ALL, exact = true)
    }

    data class DungeonPopup(val difficulty: Int?, val tickets: Int, val challenge: Text?, val sweep: Text?, val ad: Text?)

    fun parseDungeonPopup(texts: List<Text>): DungeonPopup? {
        val diff = find(texts, L.DIFFICULTY)
        if (diff == null || (find(texts, L.MINES) == null && find(texts, L.PETS) == null)) return null
        val tickets = texts.firstNotNullOfOrNull { t ->
            val m = RATIO_RE.find(t.norm)
            if (m != null && t.center.y > Config.DUNGEON_TICKETS_Y.first && t.center.y < Config.DUNGEON_TICKETS_Y.second) m.groupValues[1].toInt() else null
        } ?: return null
        val level = texts.firstOrNull {
            it.norm.isDigits() && diff.center.y - it.center.y in 1 until 150 && abs(it.center.x - diff.center.x) < 100
        }?.norm?.toInt()
        return DungeonPopup(level, tickets, find(texts, L.CHALLENGE, exact = true), find(texts, L.SWEEP), find(texts, L.AD_TICKETS))
    }

    data class RaidScreen(val challenge: Text, val attempts: Int)

    fun parseRaid(texts: List<Text>): RaidScreen? {
        val button = bottomChallenge(texts)
        if (find(texts, L.RAID_TITLE) == null || button == null) return null
        val attempts = find(texts, L.RAID_ATTEMPTS)
        val m = attempts?.let { TRAILING_NUMBER_RE.find(it.norm) }
        return RaidScreen(button, m?.groupValues?.get(1)?.toInt() ?: 0)
    }

    data class SkillChoice(val cards: List<P>, val chosen: Int, val needed: Int, val learn: Text)

    private fun rarityRank(t: Text): Int? = L.RARITIES.indexOfFirst { matches(t, it, exact = true) }.takeIf { it >= 0 }

    fun parseSkillChoice(texts: List<Text>): SkillChoice? {
        val prompt = find(texts, L.SKILL_PROMPT)
        val learn = find(texts, L.LEARN_SKILLS)
        val m = learn?.let { LEARN_RE.find(it.norm) }
        if (prompt == null || m == null) return null
        val tags = texts.filter { it.center.y > prompt.center.y && rarityRank(it) != null && it.center.x in Config.SKILL_RARITY_X }
            .sortedWith(compareBy({ rarityRank(it) }, { it.center.y }))
        val cards = tags.map { P(Config.SKILL_CARD_TAP_X, it.center.y + Config.SKILL_CARD_TAP_BELOW_RARITY) }
        return SkillChoice(cards, m.groupValues[1].toInt(), m.groupValues[2].toInt(), learn)
    }

    /** nextFloor: tower victory "Próximo piso" (the next fight right away, one more ticket). */
    data class FightResult(val victory: Boolean, val button: Text, val nextFloor: Text? = null)

    fun parseFightResult(texts: List<Text>): FightResult? {
        val button = find(texts, L.OK, exact = true) ?: find(texts, L.TAP_TO_CONTINUE) ?: return null
        if (find(texts, L.VICTORY) != null) return FightResult(true, button, find(texts, L.TOWER_NEXT_FLOOR))
        if (find(texts, L.DEFEAT) != null) return FightResult(false, button)
        return null
    }

    // --- Guild voyages ---

    private val COUNT_RE = Regex("(\\d+)\\s*/\\s*(\\d+)\\s*$")
    private val SHIP_ARRIVAL_RE = Regex("[il1]lega|arriv")  // "Barco de biff · llega en 5m" (OCR: "Ilega")
    private val SHIP_NAME_TAIL_RE = Regex("[^a-z0-9#]+$")

    /** "Viajes restantes hoy: 0/3" -> (0, 3). */
    private fun count(t: Text?): Pair<Int, Int>? =
        t?.let { COUNT_RE.find(it.norm) }?.let { it.groupValues[1].toInt() to it.groupValues[2].toInt() }

    /** The guild map's "Viajes"/"Voyages" harbour label (bottom left, under the guild buildings). */
    fun voyagesLabel(texts: List<Text>): Text? = texts.firstOrNull { matches(it, L.VOYAGES, exact = true) && it.center.y > 1800 }

    data class VoyageScreen(val voyagesLeft: Int?, val collect: Text?, val plunderTab: Text?)

    /** The harbour's "Viaje" tab: our docks, a ship back to collect, the voyages left today. null under a
     *  dialog or popup (its texts can show through). */
    fun parseVoyages(texts: List<Text>): VoyageScreen? {
        val left = find(texts, L.VOYAGES_LEFT) ?: return null
        if (find(texts, L.VOYAGE_DURATION) != null || find(texts, L.VOYAGE_GUARDS) != null || find(texts, L.GUARD_PAY) != null) return null
        return VoyageScreen(count(left)?.first, find(texts, L.VOYAGE_COLLECT, exact = true), plunderTab(texts))
    }

    /** "Paga del Guardia Aliado" (we guarded a guildmate's ship): its "Recolectar". It covers the harbour. */
    fun guardPay(texts: List<Text>): Text? =
        if (find(texts, L.GUARD_PAY) != null) find(texts, L.VOYAGE_COLLECT, exact = true) else null

    /** Our docks without a ship ("+"), left to right; never the paid third one, nor under a popup. */
    fun freeDocks(img: Frame): List<P> = colorSpots(img, Config.VOYAGE_DOCKS_Y, Config.VOYAGE_PLUS_HSV, Config.VOYAGE_PLUS_CELLS,
        Config.VOYAGE_PLUS_MIN, Config.VOYAGE_PLUS_GAP).sortedBy { it.x }

    /** `choose`: "Elegir" the allied guard; null once there is one ("Cambiar"). */
    data class SendDialog(val sail: Text, val choose: Text?)

    /** A free dock's dialog ("Barco Común"), not under the guard list. */
    fun parseSend(texts: List<Text>): SendDialog? {
        val sail = find(texts, L.VOYAGE_SAIL, exact = true) ?: return null
        if (find(texts, L.VOYAGE_DURATION) == null || find(texts, L.VOYAGE_GUARDS) != null) return null
        return SendDialog(sail, find(texts, L.VOYAGE_CHOOSE, exact = true))
    }

    /** The allied guard list's rows (power, "Elegir"), strongest first; null on another screen. */
    fun parseGuards(texts: List<Text>): List<Opponent>? {
        if (find(texts, L.VOYAGE_GUARDS) == null) return null
        val (lo, hi) = Config.VOYAGE_GUARD_POWER_BELOW
        val (x0, x1) = Config.VOYAGE_GUARD_POWER_X
        return texts.filter { matches(it, L.VOYAGE_CHOOSE, exact = true) && it.center.y > Config.VOYAGE_GUARD_ROWS_Y.first &&
            it.center.y < Config.VOYAGE_GUARD_ROWS_Y.second }.map { b ->
            Opponent(texts.firstNotNullOfOrNull { t ->
                val dy = t.center.y - b.center.y
                if (t.center.x > x0 && t.center.x < x1 && dy > lo && dy < hi) parsePower(t.norm) else null
            } ?: 0, b)
        }.sortedByDescending { it.power }
    }

    fun plunderTab(texts: List<Text>): Text? =
        texts.firstOrNull { matches(it, L.PLUNDER, exact = true) && it.center.y > Config.PLUNDER_PANEL_Y.second }

    /** A rival ship's panel. `id` tells the ships apart while stepping through them (OCR reads tier and
     *  power more steadily than names). */
    data class Ship(val name: String, val tier: Int?, val power: Long?, val plundered: Boolean, val button: Text?) {
        val id: Pair<Int?, Long?> get() = tier to power
    }

    data class PlunderScreen(val attempts: Int?, val ship: Ship?, val freeRefresh: Text?)

    private fun shipTier(t: Text): Int? = L.SHIP_TIERS.indexOfFirst { matches(t, it, exact = true) }.takeIf { it >= 0 }

    /** The harbour's "Saqueo" tab ("Barcos Rivales"). With `img` and `ocr`, a defender power that full-frame
     *  OCR misses is read again from a crop. */
    fun parsePlunder(texts: List<Text>, img: Frame? = null, ocr: Ocr? = null): PlunderScreen? {
        if (find(texts, L.PLUNDER_TITLE) == null) return null
        val attempts = count(find(texts, L.PLUNDER_ATTEMPTS))?.first
        val panel = texts.filter { it.center.y > Config.PLUNDER_PANEL_Y.first && it.center.y < Config.PLUNDER_PANEL_Y.second }
        val header = find(panel, L.PLUNDER_SHIP)
        var ship: Ship? = null
        if (header != null) {
            val named = if (matches(header, L.SHIP_NAMED)) header.norm else panel.firstOrNull {
                it.center.y > Config.PLUNDER_NAME_Y.first && it.center.y < Config.PLUNDER_NAME_Y.second && it.center.x < 720
            }?.norm ?: ""
            val name = SHIP_NAME_TAIL_RE.replace(SHIP_ARRIVAL_RE.split(named)[0], "")
            val tier = panel.firstNotNullOfOrNull { shipTier(it) }
            val r = Config.PLUNDER_POWER_REGION
            val power = panel.firstNotNullOfOrNull {
                if (it.center.x > r.x1 && it.center.x < r.x2 && it.center.y > r.y1 && it.center.y < r.y2) parsePower(it.norm) else null
            } ?: if (img != null && ocr != null) ocr.read(img, r).firstNotNullOfOrNull { parsePower(it.norm) } else null
            val done = count(find(panel, L.PLUNDERED))
            val plundered = if (done != null) done.first >= done.second else img != null && noPlunderLeft(img)
            ship = Ship(name, tier, power, plundered, find(panel, L.PLUNDER, exact = true))
        }
        return PlunderScreen(attempts, ship, find(texts, L.FREE_REFRESH))
    }

    /** Both sword icons of the panel dark: the ship was plundered twice (a red one = a plunder left). */
    private fun noPlunderLeft(img: Frame): Boolean = Config.PLUNDER_SWORDS.all { box ->
        var red = 0
        for (y in box.y1 until box.y2) for (x in box.x1 until box.x2)
            if (img.r(x, y) > 180 && img.g(x, y) < 110 && img.b(x, y) < 140) red++
        red < Config.PLUNDER_SWORD_RED_MIN * (box.x2 - box.x1) * (box.y2 - box.y1)
    }

    /** Rival ships on the plunder tab's sea (unlabeled: found by their wooden hulls), best match first. */
    fun shipSpots(img: Frame): List<P> = colorSpots(img, Config.PLUNDER_SEA_Y, Config.PLUNDER_HULL_HSV,
        Config.PLUNDER_HULL_CELLS, Config.PLUNDER_HULL_MIN, Config.PLUNDER_HULL_GAP)

    /** The best tier whose defender is weaker than us and that can still be plundered; the weakest defender
     *  among the same tier. null if no ship qualifies. */
    fun pickShip(ownPower: Long, ships: List<Ship>): Int? = ships.indices
        .filter { ships[it].power != null && ships[it].power!! < ownPower && !ships[it].plundered && ships[it].tier != null }
        .minWithOrNull(compareBy({ ships[it].tier }, { ships[it].power }))

    /** Our power in the lobby, top-left under the name ("262,9m"). */
    fun parseOwnPower(texts: List<Text>): Long? {
        val r = Config.LOBBY_POWER_REGION
        return texts.firstNotNullOfOrNull {
            if (it.center.x > r.x1 && it.center.x < r.x2 && it.center.y > r.y1 && it.center.y < r.y2) parsePower(it.norm) else null
        }
    }
}
