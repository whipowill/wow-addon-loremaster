"""Short display names for the Lore Master dungeon list (used by make-lore-master-data.py and for patching Data.lua)."""
SHORT = {
    "Hellfire Citadel: Ramparts": "Hellfire Ramparts",
    "Ahn'kahet: The Old Kingdom": "Ahn'kahet",
    "The Escape From Durnholde": "Old Hillsbrad",
    "Opening of the Dark Portal": "Black Morass",
    "The Battle for Mount Hyjal": "Mount Hyjal",
    "Coilfang: Serpentshrine Cavern": "Serpentshrine Cavern",
    "Stormwind Stockade": "Stockade",
    "Onyxia's Lair": "Onyxia",
}

def short_name(name):
    if name in SHORT:
        return SHORT[name]
    if ": " in name:
        name = name.split(": ", 1)[1]
    if name.startswith("The ") and name != "The Sunwell":
        name = name[4:]
    return name

ZONE_SHORT = {"Blade's Edge Mountains": "Blade's Edge"}

def short_zone(name):
    return ZONE_SHORT.get(name, name)
