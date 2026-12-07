"""Release capacity bounds and the explicit Raspberry SCALE profile ladder."""
import os
REVISION = 1
RELEASE_RESIDENTS = 100
RELEASE_FOOD = 180
LINEAGE = 4096
FAVORITES = 100
SUGGESTED_INITIAL = 200
NATIVE_EXPLORATION_MAX = 1000
PROFILE_LIMITS = {100: 100, 200: 220, 300: 320, 500: 520, 1000: 1000}

def profile_population(profile=None):
    """Return the selected plan profile, not its runtime birth-reserve limit."""
    if profile is None:
        raw = os.environ.get("NEONOCEAN_SCALE_POPULATION", "").strip()
        try:
            profile = int(raw)
        except (TypeError, ValueError):
            profile = RELEASE_RESIDENTS
    return profile if profile in PROFILE_LIMITS else RELEASE_RESIDENTS

def runtime_limit(profile=None):
    """Return a bounded profile limit; invalid/unset selection stays release-safe."""
    return PROFILE_LIMITS[profile_population(profile)]

def world_limit(snapshot=None):
    """Resolve the resident ceiling for one world snapshot.

    The process environment is only the launch default. Once a world has an
    explicit ``bootstrap.config.worldCapacity`` its persisted profile is the
    authority, so opening the same save on a Pi with a different environment
    cannot silently change its admission rules.
    """
    if snapshot is None:
        return runtime_limit()
    if not isinstance(snapshot, dict):
        raise ValueError("world capacity snapshot")
    bootstrap = snapshot.get("bootstrap", {})
    if not isinstance(bootstrap, dict):
        raise ValueError("world capacity bootstrap")
    config = bootstrap.get("config", {})
    if not isinstance(config, dict):
        raise ValueError("world capacity config")
    explicit = config.get("worldCapacity")
    recorded = bootstrap.get("runtimeCapacity")
    if explicit is None and recorded is None:
        return runtime_limit()
    profile = explicit if explicit is not None else recorded
    if type(profile) is not int or profile not in PROFILE_LIMITS:
        raise ValueError("world capacity profile")
    if explicit is not None and recorded is not None and (type(recorded) is not int or recorded != explicit):
        raise ValueError("world capacity mismatch")
    return runtime_limit(profile)

def admits(residents, reserved, lineage, amount=1, credit=0, lineage_increment=None, limit=None):
    if lineage_increment is None:
        lineage_increment = amount
    if any(type(x) is not int or x < 0 for x in (residents,reserved,lineage,amount,credit,lineage_increment)):
        return False
    limit = runtime_limit() if limit is None else limit
    if type(limit) is not int or not 1 <= limit <= NATIVE_EXPLORATION_MAX:
        return False
    return (amount > 0 and credit <= min(reserved,amount,lineage_increment)
            and residents + reserved + amount - credit <= limit
            and lineage + reserved + lineage_increment - credit <= LINEAGE)

def available(residents, reserved, lineage, limit=None):
    if any(type(x) is not int or x < 0 for x in (residents, reserved, lineage)):
        return 0
    limit = runtime_limit() if limit is None else limit
    if type(limit) is not int or not 0 <= limit <= NATIVE_EXPLORATION_MAX:
        return 0
    return max(0, min(limit-residents-reserved, LINEAGE-lineage-reserved))

# Same species identifiers as Balance.PROXY_STOCKS; test enforces parity.
PROXY_STOCKS = {"phytoplankton":"phyto","ice_algae":"phyto","marine_diatoms":"phyto","marine_dinoflagellates":"phyto","seaweed":"seaweed","kelp":"seaweed","seagrass":"seaweed","zooplankton":"zoo","arctic_copepod":"zoo","krill":"krill","antarctic_krill":"krill","crystal_krill":"krill"}
