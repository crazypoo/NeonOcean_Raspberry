"""Release capacity bounds, intentionally independent of numerical kernel ceiling."""
REVISION = 1
RELEASE_RESIDENTS = 100
RELEASE_FOOD = 180
LINEAGE = 4096
FAVORITES = 100
SUGGESTED_INITIAL = 200
NATIVE_EXPLORATION_MAX = 1000

def admits(residents, reserved, lineage, amount=1, credit=0, lineage_increment=None):
    if lineage_increment is None:
        lineage_increment = amount
    if any(type(x) is not int or x < 0 for x in (residents,reserved,lineage,amount,credit,lineage_increment)):
        return False
    return (amount > 0 and credit <= min(reserved,amount,lineage_increment)
            and residents + reserved + amount - credit <= RELEASE_RESIDENTS
            and lineage + reserved + lineage_increment - credit <= LINEAGE)

def available(residents, reserved, lineage):
    if any(type(x) is not int or x < 0 for x in (residents, reserved, lineage)):
        return 0
    return max(0, min(RELEASE_RESIDENTS-residents-reserved, LINEAGE-lineage-reserved))

# Same species identifiers as Balance.PROXY_STOCKS; test enforces parity.
PROXY_STOCKS = {"phytoplankton":"phyto","ice_algae":"phyto","marine_diatoms":"phyto","marine_dinoflagellates":"phyto","seaweed":"seaweed","kelp":"seaweed","seagrass":"seaweed","zooplankton":"zoo","arctic_copepod":"zoo","krill":"krill","antarctic_krill":"krill","crystal_krill":"krill"}
