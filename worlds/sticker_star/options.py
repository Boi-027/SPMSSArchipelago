"""Options for Paper Mario: Sticker Star Archipelago."""
from dataclasses import dataclass
from Options import Choice, DefaultOnToggle, PerGameCommonOptions, Range, Toggle


class Goal(Choice):
    """
    What is required to complete your seed!
    - defeat_bowser: Reach W6-3 Bowser's Sky Castle (unlocked by collecting Required Royal Stickers) and defeat Bowser.
    - royal_sticker_hunt: Collect N Royal Stickers (set by required_royal_stickers) anywhere in the multiworld.
    - comet_piece_hunt: Collect N Comet Pieces (set by required_comet_pieces).
    - sticker_museum: Fill the Sticker Museum (all 96 Battle Stickers and 64 Thing Stickers).
    - all_bosses: Defeat all 5 World Royal Bosses plus Bowser.
    """
    display_name = "Goal"
    option_defeat_bowser = 0
    option_royal_sticker_hunt = 1
    option_comet_piece_hunt = 2
    option_sticker_museum = 3
    option_all_bosses = 4
    default = 0


class RequiredRoyalStickers(Range):
    """Number of Royal Stickers required to unlock World 6 / complete Royal Sticker Hunt."""
    display_name = "Required Royal Stickers"
    range_start = 1
    range_end = 5
    default = 5


class RequiredCometPieces(Range):
    """Number of Comet Pieces required when Goal is set to Comet Piece Hunt."""
    display_name = "Required Comet Pieces"
    range_start = 5
    range_end = 41
    default = 30


class LevelUnlockMode(Choice):
    """
    How World Map levels unlock:
    - world_keys: Worlds 1-5 are unlocked by receiving 'World X Unlock' items (World 1 is open from the start).
      Within an unlocked world, all levels on the World Map open up for flexible exploration!
    - level_keys: Every level outside World 1 requires its own Level Unlock item. The map is walked level by level, so the
      levels on the way there have to be unlocked too.
    - open_worlds: Worlds 1-5 and all their levels are unlocked on the World Map from the start (World 6 still requires Royal Stickers).
    """
    display_name = "Level Unlock Mode"
    option_world_keys = 0
    option_level_keys = 1
    option_open_worlds = 2
    default = 0


class Toadsanity(DefaultOnToggle):
    """Include all 37 rescued Toads, Enigmansion Boos, Wiggler segments, and Traveling Toad encounters as checks."""
    display_name = "Toadsanity"


class Doorsanity(DefaultOnToggle):
    """Include all 36 Secret Doors (and the Enigmansion shortcut door) as checks, and add Secret Door packs to the pool."""
    display_name = "Doorsanity"


class Puzzlesanity(DefaultOnToggle):
    """Include all 44 Paperize & world puzzles, 51 Bowser Tape peels, 5 Luigi sightings, and 8 Shop/Sling-a-Thing events."""
    display_name = "Puzzlesanity"


class Museumsanity(DefaultOnToggle):
    """Include all 160 Sticker Museum exhibit slots (96 Battle Stickers + 64 Thing Stickers) as checks."""
    display_name = "Museumsanity"


class Blocksanity(DefaultOnToggle):
    """Include all 270 ? Blocks, 99 Hidden Blocks, and 42 Paperize Blocks across every level as checks."""
    display_name = "Blocksanity"


class Stickersanity(DefaultOnToggle):
    """Include all 413 peelable field stickers across every level as checks."""
    display_name = "Stickersanity"


class Coinsanity(DefaultOnToggle):
    """Include all 152 brick/chest/global coins and 197 field coins across every level as checks."""
    display_name = "Coinsanity"


class TrapPercentage(Range):
    """Percentage of filler items replaced with traps (Poison Mushroom Trap, Coin Tax Trap, Worn-Out Trap)."""
    display_name = "Trap Percentage"
    range_start = 0
    range_end = 50
    default = 5


class StartingCoins(Range):
    """Extra coins granted at the start of the run."""
    display_name = "Starting Coins"
    range_start = 0
    range_end = 999
    default = 150


class DeathLink(Toggle):
    """When you die (HP reaches 0), everyone with DeathLink dies, and vice versa."""
    display_name = "Death Link"


@dataclass
class StickerStarOptions(PerGameCommonOptions):
    goal: Goal
    required_royal_stickers: RequiredRoyalStickers
    required_comet_pieces: RequiredCometPieces
    level_unlock_mode: LevelUnlockMode
    toadsanity: Toadsanity
    doorsanity: Doorsanity
    puzzlesanity: Puzzlesanity
    museumsanity: Museumsanity
    blocksanity: Blocksanity
    stickersanity: Stickersanity
    coinsanity: Coinsanity
    trap_percentage: TrapPercentage
    starting_coins: StartingCoins
    death_link: DeathLink
