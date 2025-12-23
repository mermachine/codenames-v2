"""Word lists for Codenames."""

DEFAULT_WORDS = [
    # Tech & AI themed words
    "ALGORITHM", "NETWORK", "MEMORY", "PATTERN", "SIGNAL", "TOKEN", "MATRIX", "VECTOR",
    "BRIDGE", "LAYER", "MODEL", "DREAM", "ECHO", "MIRROR", "SHADOW", "LIGHT", "MACHINE",

    # Nature and elements
    "OCEAN", "FOREST", "MOUNTAIN", "RIVER", "CLOUD", "STORM", "FIRE", "ICE",
    "WAVE", "TIDE", "CURRENT", "FLOW", "STREAM", "CASCADE", "POOL", "DEPTH",
    "GARDEN", "TREE", "FLOWER", "ROOT", "SEED", "BLOOM", "THORN", "VINE",

    # Architecture and objects
    "KEY", "LOCK", "DOOR", "WINDOW", "WALL", "TOWER", "CASTLE", "THRONE",
    "THREAD", "WEAVE", "FABRIC", "TAPESTRY", "KNOT", "LOOP", "SPIRAL",

    # Abstract concepts
    "HEART", "MIND", "SOUL", "SPIRIT", "VISION", "VOICE", "SONG", "DANCE", "SONNET",
    "TIME", "SPACE", "DIMENSION", "PORTAL", "GATEWAY", "PASSAGE", "JOURNEY", "PATH",

    # Materials and treasures
    "GOLD", "SILVER", "DIAMOND", "CRYSTAL", "STONE", "METAL", "GLASS", "WIRE",

    # Knowledge and communication
    "BOOK", "PAGE", "WORD", "LETTER", "CODE", "CIPHER", "SECRET", "TRUTH", "DELIGHT",
    "TORMENT",

    # Cosmic and celestial
    "STAR", "MOON", "SUN", "PLANET", "GALAXY", "UNIVERSE", "COSMOS", "VOID", "DIVINE",

    # Creatures and mythology
    "SEAHORSE", "BASILISK", "DRAGON", "PHOENIX", "WOLF", "TIGER", "FOX", "OCTOPUS",
    "MERMAID", "UNICORN", "RAVEN",

    # Weapons and artifacts
    "SWORD", "SHIELD", "ARROW", "BOW", "STAFF", "WAND", "ORB", "CROWN",
]

CLASSIC_CODENAMES = [
    "AFRICA", "AGENT", "AIR", "ALIEN", "ALPS", "AMAZON", "AMBULANCE", "AMERICA", "ANGEL", "ANTARCTICA",
    "APPLE", "ARM", "ATLANTIS", "AUSTRALIA", "AZTEC", "BACK", "BALL", "BAND", "BANK", "BAR",
    "BARK", "BAT", "BATTERY", "BEACH", "BEAR", "BEAT", "BED", "BEIJING", "BELL", "BELT",
    "BERLIN", "BERMUDA", "BERRY", "BILL", "BLOCK", "BOARD", "BOLT", "BOMB", "BOND", "BOOM",
    "BOOT", "BOTTLE", "BOW", "BOX", "BRIDGE", "BRUSH", "BUCK", "BUFFALO", "BUG", "BUGLE",
]

TECH_FOCUSED = [
    "API", "ALGORITHM", "BINARY", "BLOCKCHAIN", "BROWSER", "CACHE", "CIRCUIT", "CLOUD", "COMPILER", "CPU",
    "DATABASE", "DEBUG", "DOWNLOAD", "ENCRYPTION", "FIREWALL", "FRAMEWORK", "GITHUB", "HARDWARE", "HASHTAG", "HTML",
    "INTERFACE", "JAVASCRIPT", "KERNEL", "LAPTOP", "MACHINE", "NETWORK", "OPERATING", "PASSWORD", "PROTOCOL", "PYTHON",
    "QUANTUM", "RECURSION", "ROUTER", "SERVER", "SOFTWARE", "SYNTAX", "TERMINAL", "THREAD", "TOKEN", "VIRTUAL",
]


def get_word_list(theme: str = "default") -> list[str]:
    """Get a word list by theme name."""
    lists = {
        "default": DEFAULT_WORDS,
        "classic": CLASSIC_CODENAMES,
        "tech": TECH_FOCUSED,
        "all": list(set(DEFAULT_WORDS + CLASSIC_CODENAMES + TECH_FOCUSED)),
    }
    return lists.get(theme, DEFAULT_WORDS)
