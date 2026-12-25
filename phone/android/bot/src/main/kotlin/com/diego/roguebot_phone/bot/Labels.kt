package com.diego.roguebot_phone.bot

/**
 * Port of roguebot/labels.py: every game text the bot matches, per language. Values are normalized.
 * A label matches if any of its variants for the active language matches. The language is detected
 * once per run from the lobby; before that, both languages are tried. Keep in sync with labels.py.
 */
class Label(es: List<String>, en: List<String>) {
    val es = es.map(::normalize)
    val en = en.map(::normalize)
    val variants: List<String>
        get() = when (L.active) {
            null -> es + en
            "es" -> es
            else -> en
        }
}

private fun l(es: Any = emptyList<String>(), en: Any = emptyList<String>()): Label {
    @Suppress("UNCHECKED_CAST")
    fun list(v: Any) = if (v is String) listOf(v) else v as List<String>
    return Label(list(es), list(en))
}

object L {
    val LANGUAGES = listOf("es", "en")

    @Volatile
    var active: String? = null  // null = not detected yet: match every language

    fun setLanguage(lang: String?) {
        require(lang == null || lang in LANGUAGES)
        active = lang
    }

    // Lobby (Aventura / Adventure tab)
    val PATROL = l("patrulla", "patrol")
    val STARS_BUTTON = l("de estrellas", "challenge")
    val ELITE_ON = l("activado", "on")
    val ELITE_OFF = l("apagado", "off")
    val START_NORMAL = l("inicio", "start")
    val START_ELITE = l("listo", "ready")
    val LOADING = l("cargando")
    val POPUP_CLOSE = l("para cerrar", "to close")
    val WORLD_MAP_BUTTON = l("mundial", listOf("world map", "world"))  // lobby "Mapa / Mundial" compass; en guessed
    val WORLD_MAP_TITLE = l("mapa mundial", "world map")               // the map screen: one island per world; en guessed
    // Portal del Caos (seen 2026-12-14, Beta): a roguelite world with its own map of level nodes and its own energy
    val CHAOS_PORTAL = l("portal del caos", "chaos portal")  // exact; its island label on the World Map; en guessed
    val CHAOS_TITLE = l("reino del caos", "chaos realm")
    val CHAOS_INTENSITY = l("intensidad", "intensity")
    val CHAOS_DEPTH = l("profundidad del caos", "chaos depth")  // node map only (not the Chaos shop)
    val CHAOS_CARD = l("modificadores del portal", "portal modifiers")  // on every node card, the boss's too
    val CHAOS_INTENSITIES = listOf(l("normal", "normal"), l("caotico", "chaotic"), l("muy", "very"))  // easiest first
    val LOBBY_TAB = l("aventura", "adventure")  // exact; footer tab label, dimmed under lobby popups
    val MODES_BUTTON = l("modos", "modes")      // exact; lobby bottom-right (OCR often garbles it)

    // Star challenge list
    val STAR_LIST_TITLE = l("desafio de", "star challenge")
    val LIST_REWARDS = l("recompensas", "rewards")

    val ELITE_DIALOG_TITLE = l("modo elite", "elite mode")

    // Energy popup
    val ENERGY_POPUP_TITLE = l("comprar", "purchase")
    val ENERGY_CHANCES = l("intentos restantes", "chances left")
    val ENERGY_FREE = l("gratis", "free")
    val DAILY_PACK_CLAIMED = l("se actualiza en", "refresh in")

    // Level end
    val CONTINUE = l("continuar", "continue")
    val CONFIRM = l("confirmar", "confirm")  // Dungeon Dive end screen button (English guessed)
    val DEFEAT = l("derrota", "defeat")
    val VICTORY = l("victoria", "victory")
    val DOUBLE_REWARD = l(listOf("recompensas x2", "recompensasx2"), "x2 rewards")

    // In level
    val SKILL_PROMPT = l("selecciona una habilidad", "select a skill")
    val EXACT_BUTTONS = l(listOf("girar", "girar!", "reclamar", "next"), listOf("spin", "spin!", "claim", "next"))  // "NEXT" (not translated): a trained skill's result
    val CONTINUE_BUTTONS = listOf(l(listOf("toca en cualquier lugar", "toca en cualquierlugar"), "tap anywhere"), l("toca para continuar", "tap to continue"))
    val DUEL_ROLL = l("tirar", "roll")
    val DUEL_STAND = l("resistir", "stand")
    val DUEL_SCORE_PREFIX = l("yo", "me")
    val FLIP_CARDS_PROMPT = l("voltea 3 de las mismas", "flip 3 identical cards")
    val SHOP_REROLL = l("nueva tirada", "reroll")
    val SKILL_REROLL = l("volver a tirar", "reroll")
    val PATROL_TIME = l("tiempo de patrulla", "patrol time")
    val PATROL_CLAIM = l("reclamar", "claim")
    val QUICK_PATROL = l("patrulla rapid", listOf("quick patro", "quickpatro"))
    val QUICK_PATROL_TEXT = l("reclama de inmediato", "immediately claim")
    val REMAINING = l("cantidad restante", "remaining")
    val FREE = l("gratis", "free")
    val SOLD_OUT = l(listOf("agotado", "vendido"), listOf("sold out", "soldout"))
    val LEAVE = l("salir", listOf("exit", "leave", "walk away"))
    val FORTUNE_TELLER = l("adivino", "fortune teller")
    val FIGHT_ROUND = l("ronda", "round")
    val REVIVE_PROMPT = l("revivir ahora", "revive")
    val REVIVE_FREE = l("gratis", "free")
    val REVIVE_LOYALTY = l("resurrecciones gratis", listOf("free revives", "free resurrections"))  // loyalty free revive; en guessed
    val REVIVE_BUTTON = l("revivir", "revive")  // exact; the loyalty popup button
    val LEVEL_MODIFIERS = l("modificadores de nivel", "level modifiers")
    val PATH_OPTION = l("camino", "path")  // board fork cards "Camino A" / "Camino B" (Heliora); en guessed
    val PATH_SHOP = l(listOf("shop", "market"), listOf("shop", "market"))  // exact; the sign drawn on a fork card that leads to a shop
    val EVENT_REST = l("descansar", "rest")    // "Un Momento de Descanso": restores 48% HP; en guessed
    val EVENT_TRAIN = l("entrenar", "train")   // ...or upgrades 1 skill; en guessed
    val EVENT_PREFER = listOf(                 // event options taken when offered, first match wins (en guessed)
        l("no, gracias", "no, thanks"),              // magic taxi: a free +15% heal (the taxi costs 75 coins)
        l("rechazar", listOf("decline", "refuse")),  // slime chef: 75 coins for a random reward; the shop uses them better
        l("rezar", "pray"),                          // statue of the gods: a free benefit (the offering forgets a skill)
        l("espiar", "peek"),                         // dark fissure: a free common skill (the mythic one costs 50% max HP)
        l("observar", "observe"),                    // two monsters fight: a free common skill (the legendary one costs 25% max HP)
    )
    val SHOP_HEAL = l("curar", "heal")         // shop stat item "Curar 30%" (starts with); en guessed
    val CURSED_VENDOR = l("vendedor maldito", listOf("cursed vendor", "cursed merchant"))  // two contracts (a boon + a curse each): one must be signed; en guessed
    val ANVIL = l("yunque del herrero", listOf("blacksmith's anvil", "blacksmith anvil"))  // an item to take or to gamble on upgrading; en guessed
    val ANVIL_TAKE = l("recibes", listOf("receive", "take"))        // exact; en guessed
    val ANVIL_UPGRADE = l("reforzar", listOf("reinforce", "upgrade"))  // exact; en guessed
    val ANVIL_CHANCE = l("exito del", "success")  // "¡Éxito del 70%!" above the upgrade button; en guessed
    val SIGN = l("firmar", "sign")             // exact; a contract's button (also the devil's deal event option)
    val CONTRACT_TERMS = listOf(               // what a contract's text is worth (see Strategy.chooseContract); en guessed
        l("posada", "inn") to 3,               // every campfire becomes an inn: full heal + 2 skill upgrades
        l("se renuevan", "refresh") to 1,      // the skill pick reroll comes back at every pick
        l("actuan primero", "act first") to -1,  // enemies always act first
        l("se duplican", "double") to -2,      // shop prices double
        l("casillas de buff", "buff tiles") to 2,  // every debuff tile becomes a buff tile for the rest of the run
        l("se eliminan todas las fogatas", "campfires are removed") to -2,
        l("casillas enemigas", "enemy tiles") to 1,  // half the enemy tiles removed, for EXP and shop coins
        l("quedan desactivadas", "are disabled") to -3,  // half the skills disabled for the next 5 fights (the elites)
        l("mercado negro", "black market") to 2,  // every shop is a black market (half price)
        l("500 fichas", "500 shop") to 2,  // 500 shop coins (~5 skills)
        l("menos de hp", "less hp") to 2,  // elites and bosses start with 25% less HP
        l("mega buff", "mega buff") to 2,  // a golden path of mega buff tiles
        l("primera compra", "first purchase") to 1,  // the first shop purchase is free
        l("exp obtenida", "exp gained") to -2,  // half the EXP: fewer skills
        l("revivir esta", "revive is") to -2,  // no revive (the free one is lost)
        l("se convierte en basura", "becomes junk") to -2,  // the next mythic skill is lost
        l("tus mascotas quedan", "pets are") to -1,  // no pets for the first 3 rounds of each battle
        l("pierde 5%", "lose 5%") to -3,  // -5% max HP after every battle
        l("de tropezar", "to trip") to -3,  // half the basic attacks hurt us instead
    )
    val TREASURE_MINER = l("minero de tesoros", "treasure miner")  // minigame: dig a 7x7 grid for treasures (skills); en guessed
    val TREASURES_LEFT = l("tesoros restantes", "treasures left")  // "Tesoros Restantes: 5"; en guessed

    // Full routine
    val GUILD_BUTTON = l("gremio", listOf("guild", "guiid"))
    val ARENA = l("arena", "arena")
    val ARENA_CLOSED = l("abre en", "opens in")
    val TOWER = l("desafio de torre", "tower challenge")
    val MINES = l("minas de cristal", listOf("crystal mines", "crystalmines"))
    val PETS = l(listOf("reino de las mascotas", "reino de mascotas"), listOf("pet kingdom", "petkingdom"))
    val CHALLENGE = l(listOf("desafiar", "desafio"), "challenge")
    val ARENA_PANEL = l("desafio de la arena", "arena challenge")
    // Pet Battles (seen 2026-12-25, Spanish; en guessed)
    val PET_BATTLES_ICON = l("de mascotas", listOf("pet battles", "battles"))  // lobby icon, wraps "Batallas / de Mascotas"
    val PET_BATTLES = l("batallas de", "pet battles")
    val PET_TEAM = l(listOf("mi equipo", "miequipo"), listOf("my team", "myteam"))
    val PET_AUTO = l(listOf("optimizacion", "optimizac"), listOf("auto optimize", "optimize", "auto-optimize"))
    val PET_PANEL = l("elige oponente", listOf("choose opponent", "choose an opponent", "select opponent"))
    val FREE_REFRESH = l("recarga gratis", "free refresh")
    val TOWER_TITLE = l(listOf("torre de los heroes", "torre carmesi"), listOf("tower of heroes", "crimson tower"))  // renamed "Torre Carmesí" 2026-12 (en guessed)
    val TOWER_NEXT_FLOOR = l("proximo piso", "next floor")  // tower victory: the next floor right away; en guessed
    val TOWER_CLEARED = l(listOf("felicidades", "enhorabuena"), "congratulations on clearing")
    val DIFFICULTY = l("dificultad", "difficulty")
    val SWEEP = l("barrer", "sweep previous")
    val AD_TICKETS = l("boletos de mazmorra", "dungeon tickets")
    val DOJO = l("batalla de dojo", "dojo battle")
    val DIVE = l("descenso a", "dungeon dive")
    val DIVE_REWARDS = l("recompensas", "rewards")
    val DOJO_CHEST = l("reclamar", "claim")
    val MENU_DAILY = l(listOf("diarias", "recompensas diarias"), listOf("daily", "daily rewards"))
    val MENU_MAIL = l("correo", "mail")
    val DAILY_TITLE = l("recompensas diarias", "daily rewards")
    val DAILY_CLAIM = l("reclamar", "claim")
    val DAILY_WEB_CLAIM = l("reclamar ahora", "claim now")
    val MAIL_TITLE = l("correo", "mail")
    val VIP_CARDS = l(listOf("tarjetas vip", "tarjetas", "vip"), listOf("vip cards", "cards", "vip"))
    val CLAIM_ALL = l("reclamar todo", "claim all")
    val GUILD_HALL = l("sala de", listOf("guildhall", "guild hall"))
    val GUILD_HALL_LOWER = l("gremio", "guild hall")  // exact; its second line (the flag over "Sala de" garbles it)
    val DONATE = l("donar", "donate")
    val DONATION_TITLE = l("donacion de gremio", "guild donation")
    // Guild voyages (seen 2026-12-14, Spanish only; en guessed)
    val VOYAGES = l("viajes", "voyages")                     // exact; guild map label, and the harbour screen title
    val VOYAGES_LEFT = l("viajes restantes hoy", "voyages left today")
    val VOYAGE_COLLECT = l("recolectar", "collect")          // exact
    val VOYAGE_DURATION = l("duracion del viaje", "voyage duration")
    val VOYAGE_CHOOSE = l("elegir", listOf("choose", "select"))  // exact; pick the allied guard
    val VOYAGE_GUARDS = l("guardias aliad", listOf("allied guard", "ally guard"))
    val VOYAGE_SAIL = l("zarpar", listOf("set sail", "sail"))    // exact ("Nueva tirada" next to it costs 50 gems)
    val GUARD_PAY = l("paga del guardia", listOf("guard's pay", "guard pay", "ally guard pay"))
    val PLUNDER = l("saqueo", "plunder")                     // exact; the bottom tab, and the panel's button
    val PLUNDER_TITLE = l("barcos rivales", "rival ships")
    val PLUNDER_ATTEMPTS = l("intentos restantes hoy", "attempts left today")
    // Panel header: "Barco de biff · llega en 5m"; since 2026-12-25 "Dueño ... Llega en 2h 6m" with the name below
    val PLUNDER_SHIP = l(listOf("barco de", "dueno", "guardia aliado"), listOf("ship of", "owner", "allied guard", "ally guard"))
    val SHIP_NAMED = l("barco de", "ship of")                // the older header, with the name in it
    val PLUNDERED = l("saqueado", "plundered")
    val SHIP_TIERS = listOf(l(listOf("mitico", "mitica"), "mythic"), l(listOf("legendario", "legendaria"), "legendary"),
        l(listOf("epico", "epica"), "epic"), l(listOf("raro", "rara"), "rare"), l("superior", listOf("superior", "uncommon")),
        l("comun", "common"))  // best first (sails: yellow, purple, blue, green, white)
    val RAID_BOSS = l("incursion", "raid boss")
    val RAID_TITLE = l("asalto de gremio", "guild raid")
    val RAID_ATTEMPTS = l("intentos diarios", "daily attempts left")
    val LEARN_SKILLS = l("aprender habilidades", "learn skills")
    val RESYNC = l("resincronizar", "resync")        // exact; "Servidor desconectado": reconnects; en guessed
    val GUILD_LIST = l("lista de gremios", "guild list")  // the lobby's "Gremio" button without a guild; en guessed
    val UPDATE_REQUIRED = l("nueva actualizacion", "new update")
    val RESUME_ADVENTURE = l(listOf("continuar la aventura", "aventura en curso"), listOf("continue adventure", "ongoing adventure"))  // buttons: Abandonar / Confirmar
    val OK = l(listOf("ok", "aceptar", "confirmar"), listOf("ok", "confirm"))
    val TAP_TO_CONTINUE = CONTINUE_BUTTONS[1]
    val SKIP_ANIMATION = l("omitir animacion", "skip animation")  // checkbox of an opened bag or chest's rewards; en guessed
    val TAP_TO_CLAIM = CONTINUE_BUTTONS[0]
    val RARITIES = listOf(  // best first; exact match on the card's tag
        l(listOf("mitico", "mitica"), "mythic"),
        l(listOf("legendario", "legendaria"), "legendary"),
        l(listOf("epico", "epica"), "epic"),
        l(listOf("raro", "rara"), "rare"),
        l("comun", "common"),
    )

    /** Language of a lobby screen, from its "Patrulla"/"Patrol" button. */
    fun detectLanguage(texts: List<Text>): String? {
        val norms = texts.map { it.norm }
        return LANGUAGES.firstOrNull { lang ->
            val vs = if (lang == "es") PATROL.es else PATROL.en
            vs.any { v -> norms.any { v in it } }
        }
    }
}
