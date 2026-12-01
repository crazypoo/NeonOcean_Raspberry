"""Strict data-only creature packages and crash-safe version registry."""
import hashlib
import fcntl
from contextlib import contextmanager
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

MAX_PACK = 256 * 1024
MAX_JSON = 16 * 1024
MAX_REGISTRY = 512 * 1024
MAX_SPECIES = 64
MAX_VERSIONS = 4
ENGINE = (2, 0, 0)
V2_FIELDS = frozenset(("lifecycle","reproduction","behavior","physiology","genetics","social","migration","substrate","metabolism","combat"))
CAPABILITIES = {"revision":1,"packSchemas":[1,2],"maxArchive":MAX_PACK,"maxVersions":MAX_VERSIONS,
                "features":["creature","scene","appearance","regionalHabitat","regionalFoodWeb","authoredLifecycle","authoredReproduction","authoredBehavior","authoredDiveInterval","authoredRespiration","authoredNurseries","authoredSceneEcology","authoredMicrohabitat","authoredGenetics","authoredSocial","authoredGroupOrganization","authoredLocalMigration","authoredSubstrate","authoredMetabolism","authoredCombat","verifiedDigest","shadowedResources"]}
from .scene_schema import validate_scene, PRESETS
LEGACY_SHAPES = frozenset(("fish", "shark", "orca", "whale", "dolphin", "seal", "squid", "shrimp", "jelly"))
BUILTINS = frozenset(["neon_fish","shark","orca","blue_whale","dolphin","seal","squid","shrimp","jellyfish","clownfish","seahorse","octopus","krill","crab","hermit_crab","sea_turtle","coral","sea_anemone","starfish","sea_snail","seaweed","phytoplankton","zooplankton","humpback_whale","pilot_whale","sperm_whale","giant_pacific_octopus","hawaiian_monk_seal","pacific_bluefin_tuna","japanese_spider_crab","atlantic_cod","atlantic_herring","north_atlantic_right_whale","atlantic_goliath_grouper","queen_conch","indian_ocean_humpback_dolphin","seychelles_anemonefish","seagrass","beluga","bowhead_whale","greenland_shark","arctic_cod","ringed_seal","ice_algae","leopard_seal","antarctic_silverfish","antarctic_krill","giant_squid","cold_water_coral","kelp","sea_otter","wolf_eel","american_lobster","dugong","west_indian_ocean_coelacanth","reef_manta_ray","whale_shark","narwhal","walrus","emperor_penguin","adelie_penguin","crabeater_seal","deep_sea_anglerfish","deep_sea_brittle_star","sea_cucumber","sea_urchin","garibaldi","california_sheephead","pacific_halibut","chum_salmon","pacific_sardine","black_rockfish","california_sea_lion","pacific_white_sided_dolphin","crown_of_thorns","giant_clam","atlantic_mackerel","haddock","european_hake","atlantic_bluefin_tuna","harbor_porpoise","gray_seal","queen_angelfish","stoplight_parrotfish","caribbean_spiny_lobster","atlantic_sea_scallop","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","indian_mackerel","longnose_butterflyfish","indian_ocean_bottlenose","tiger_shark","giant_tiger_prawn","shorthorn_sculpin","arctic_char","capelin","northern_shrimp","bearded_seal","harp_seal","hooded_seal","arctic_copepod","weddell_seal","southern_elephant_seal","chinstrap_penguin","gentoo_penguin","antarctic_toothfish","mackerel_icefish","crystal_krill","antarctic_squid","green_sea_turtle","hawksbill_turtle","oceanic_manta","moon_jelly","common_octopus","tube_worm","marine_diatoms","marine_dinoflagellates"])
SHAPES = frozenset(["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"])
FOODS = frozenset(("flake", "meat", "krill", "shrimp", "plankton"))
NAMES = frozenset(("manifest.json", "creature.json", "signature.bin"))


class PackError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PackError(message)


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    def reject(value):
        raise PackError("non-finite JSON number: " + value)
    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def version(value):
    require(isinstance(value, str) and re.fullmatch(r"(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})", value),
            "invalid version")
    parts = tuple(map(int, value.split(".")))
    require(all(n <= 65535 for n in parts) and parts != (65535, 65535, 65535), "version exceeds wire range")
    return parts


def species_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", value) is not None


def validate_habitat(value):
    from .ocean_catalog import _load, interval
    require(isinstance(value,dict) and set(value)=={"biomes","temperatureC","salinityPSU","depthMeters"},"invalid regional habitat")
    allowed={b["id"] for b in _load()["biomes"]}
    biomes=value["biomes"]
    require(isinstance(biomes,list) and 1<=len(biomes)<=15 and all(isinstance(b,str) and b in allowed for b in biomes) and len(set(biomes))==len(biomes),"invalid habitat biomes")
    for name,lo,hi in (("temperatureC",-2,40),("salinityPSU",0,45),("depthMeters",0,11000)):
        require(interval(value[name],lo,hi),"invalid habitat "+name)

TROPHIC_STOCKS=frozenset(("phyto","zoo","krill","seaweed","forage","benthos"))

def validate_trophic(spec):
    value=spec["trophic"]
    require("habitat" in spec and isinstance(value,dict) and set(value)=={"role","stocks","prey"},"invalid regional trophic fields")
    role=value["role"]
    require(role in ("producer","consumer","filter","scavenger"),"invalid trophic role")
    stocks,prey=value["stocks"],value["prey"]
    require(isinstance(stocks,list) and len(stocks)<=6 and all(isinstance(x,str) and x in TROPHIC_STOCKS for x in stocks) and len(set(stocks))==len(stocks),"invalid trophic stocks")
    require(isinstance(prey,list) and len(prey)<=12 and all(species_id(x) and x!=spec["id"] for x in prey) and len(set(prey))==len(prey),"invalid trophic prey")
    if role=="producer":
        require(spec["shape"] in ("phyto","seaweed") and not spec["food"] and not stocks and not prey,"invalid producer")
    else:
        require(spec["shape"] not in ("phyto","seaweed") and bool(spec["food"]) and bool(stocks),"consumer requires sustainable background food")
        if role=="scavenger":
            require(not prey,"scavenger cannot declare live prey")
        if role=="filter":
            require(set(stocks)<={"phyto","zoo","krill"},"invalid filter diet")

def validate_v2_profiles(spec):
    def exact(value, keys):
        require(isinstance(value,dict) and set(value)==set(keys), "invalid V2 profile fields")
    def number(v, lo, hi):
        return type(v) in (int,float) and lo<=v<=hi
    if "lifecycle" in spec:
        p=spec["lifecycle"]
        exact(p,("maturityDays","lifespanDays","gestationDays","interBirthDays"))
        require(number(p["lifespanDays"],2,73050) and number(p["maturityDays"],0.25,p["lifespanDays"]*0.6), "invalid biological lifespan")
        require(number(p["gestationDays"],0.01,p["lifespanDays"]*0.4) and number(p["interBirthDays"],p["gestationDays"],p["lifespanDays"]), "invalid biological reproduction timing")
    if "reproduction" in spec:
        p=spec["reproduction"]
        base={"kind","habitat","offspring","parentalCare","singleEpisode","protandry"}
        require(isinstance(p,dict) and base<=set(p)<=base|{"seasonMask","eggIncubation"}, "invalid reproduction fields")
        if "seasonMask" in p:
            require(type(p["seasonMask"]) is int and 1<=p["seasonMask"]<=15, "invalid breeding season mask")
        if "eggIncubation" in p:
            require(p["eggIncubation"] in ("independent","father") and (p["eggIncubation"]=="independent" or (p["kind"]=="egg" and p["habitat"] in ("shore","ice","deep","freshwater"))), "invalid incubation policy")
        require("lifecycle" in spec and p["kind"] in ("egg","live","bud","male_brood") and p["habitat"] in ("water","shore","ice","freshwater","deep"), "invalid reproduction policy")
        require((p["kind"]=="bud")== (spec["shape"] in ("phyto","seaweed","coral","anemone")) and (p["kind"]=="male_brood")== (spec["shape"]=="seahorse"), "reproduction incompatible with shape")
        require(p["habitat"]=="water" or p["kind"]=="egg", "non-water nursery requires eggs")
        if p["habitat"] in ("shore","ice"):
            require(spec["shape"] in ("seal","turtle"), "platform nursery requires a platform-capable shape")
        if p["habitat"] in ("deep","freshwater"):
            require("habitat" in spec and spec["shape"] not in ("orca","whale","dolphin","seal","turtle","humpback","pilot","sperm","coral","anemone","seaweed"), "aquatic nursery requires a matching mobile habitat")
            if p["habitat"]=="deep":
                require(spec["habitat"]["depthMeters"][1]>200, "deep nursery requires a deep habitat")
            else:
                require(spec["habitat"]["salinityPSU"][1]<=0.5, "freshwater nursery requires freshwater salinity")
        require(not p["protandry"] or (p["kind"]=="egg" and spec["shape"] in ("fish","clownfish")), "invalid protandry")
        n=p["offspring"]
        require(isinstance(n,list) and len(n)==2 and all(type(x) is int and 1<=x<=5 for x in n) and n[0]<=n[1], "invalid offspring count")
        require(number(p["parentalCare"],0,1) and type(p["singleEpisode"]) is bool and type(p["protandry"]) is bool, "invalid parental policy")
    if "behavior" in spec:
        p=spec["behavior"]
        exact(p,("aggression","territoriality"))
        require(all(number(x,0,1) for x in p.values()), "invalid behavior profile")
    if "physiology" in spec:
        p=spec["physiology"]
        air = spec["shape"] in ("orca","whale","dolphin","seal","turtle","humpback","pilot","sperm")
        if air:
            require(isinstance(p,dict) and set(p) in ({"diveSeconds"},{"diveSeconds","recoverySeconds","activityMultiplier","juvenileCapacity","elderCapacity"}), "invalid air respiration fields")
            require(number(p["diveSeconds"],10,600), "invalid air-breather dive interval")
            if "recoverySeconds" in p:
                require(number(p["recoverySeconds"],1,30) and number(p["activityMultiplier"],1,3) and number(p["juvenileCapacity"],0.5,1) and number(p["elderCapacity"],0.5,1), "invalid dynamic dive profile")
        else:
            exact(p,("oxygenDemandFactor","minimumOxygen"))
            require(spec["shape"] not in ("phyto","seaweed","zoo","krill") and number(p["oxygenDemandFactor"],0.5,2) and number(p["minimumOxygen"],20,80), "invalid water respiration profile")

    if "genetics" in spec:
        p=spec["genetics"]
        exact(p,("mutationRate","mutationStrength","protogyny"))
        require(number(p["mutationRate"],0,0.25) and number(p["mutationStrength"],0.25,1) and type(p["protogyny"]) is bool, "invalid authored genetics")
        if p["protogyny"]:
            rep=spec.get("reproduction",{})
            require(rep.get("kind")=="egg" and rep.get("protandry") is False and spec["shape"]=="fish", "invalid protogyny")
    if "social" in spec:
        p=spec["social"]
        require(isinstance(p,dict) and set(p) in ({"mutualists","cooperativeHunt"},{"mutualists","cooperativeHunt","organization"}), "invalid social profile fields")
        peers=p["mutualists"]
        require(isinstance(peers,list) and len(peers)<=8 and all(isinstance(x,str) and species_id(x) and x!=spec["id"] for x in peers) and len(set(peers))==len(peers), "invalid authored mutualists")
        require(type(p["cooperativeHunt"]) is bool and (not p["cooperativeHunt"] or (spec.get("trophic",{}).get("role")=="consumer" and bool(spec.get("trophic",{}).get("prey")) and spec["school"])), "cooperative hunting requires schooling consumer with prey")
        require(not set(peers)&set(spec.get("trophic",{}).get("prey",[])), "mutualist cannot be prey")
        if "organization" in p:
            o=p["organization"]
            exact(o,("groupStyle","groupRadius","careMode","careRadius","careStressRelief"))
            require(o["groupStyle"] in ("loose","leader","family") and (o["groupStyle"]=="loose" or (spec["school"] and spec["shape"] not in ("phyto","seaweed","zoo","krill","coral","anemone"))), "invalid group organization")
            require(number(o["groupRadius"],80,260) and o["careMode"] in ("none","follow","guard","both") and number(o["careRadius"],60,240) and number(o["careStressRelief"],0,0.4), "invalid parental care policy")
    if "migration" in spec:
        p=spec["migration"]
        exact(p,("localSeasonal",))
        require(type(p["localSeasonal"]) is bool and (not p["localSeasonal"] or (spec["shape"] in ("fish","shark","orca","whale","dolphin","seal","turtle","humpback","pilot","sperm") and "habitat" in spec)), "local seasonal migration requires mobile regional species")
    if "substrate" in spec:
        p=spec["substrate"]
        exact(p,("kind","growthFactor","lightRequired"))
        require(p["kind"] in ("reef","grass","algae") and number(p["growthFactor"],0.25,2) and type(p["lightRequired"]) is bool and "habitat" in spec, "invalid authored substrate")
        require((p["kind"]=="reef" and spec["shape"]=="coral") or (p["kind"] in ("grass","algae") and spec["shape"]=="seaweed" and p["lightRequired"]), "substrate incompatible with shape")
    if "metabolism" in spec:
        p=spec["metabolism"]
        exact(p,("rateFactor","assimilation","excretionSeconds"))
        require(spec["shape"] not in ("phyto","seaweed","zoo","krill") and number(p["rateFactor"],0.5,2) and number(p["assimilation"],0.25,0.85) and number(p["excretionSeconds"],30,600), "invalid authored metabolism")

    if "combat" in spec:
        p=spec["combat"]
        exact(p,("powerFactor","defendGroup"))
        require(spec["shape"] not in ("phyto","seaweed","zoo","krill","coral","anemone") and number(p["powerFactor"],0.75,1.25) and type(p["defendGroup"]) is bool, "invalid authored combat")

def validate_spec(spec, expected):
    required={"id", "shape", "color", "scale", "speed", "food", "count", "school", "min_y", "max_y"}
    require(isinstance(spec,dict) and required<=set(spec)<=required|{"displayName","appearance","habitat","trophic"}|V2_FIELDS, "unsupported creature fields")
    if "displayName" in spec:
        name=spec["displayName"]
        require(isinstance(name,str) and 1<=len(name)<=60 and name.strip()==name and all(ch.isprintable() for ch in name),"invalid display name")
    if "appearance" in spec:
        appearance=spec["appearance"]
        require(isinstance(appearance,dict) and set(appearance)=={"pattern","accent","finColor"},"invalid appearance")
        require(appearance["pattern"] in ("none","stripes","spots"),"invalid pattern")
        for field in ("accent","finColor"):
            require(isinstance(appearance[field],str) and re.fullmatch(r"#[0-9A-Fa-f]{6}",appearance[field]),"invalid appearance color")
    require(spec["id"] == expected and species_id(expected) and expected not in BUILTINS,
            "invalid or reserved species ID")
    require(isinstance(spec["shape"], str) and spec["shape"] in SHAPES, "unsupported shape")
    require(isinstance(spec["color"], str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", spec["color"]), "invalid color")
    for key, low, high in (("scale", .15, 2.0), ("speed", 5, 150),
                           ("min_y", 40, 660), ("max_y", 40, 680)):
        require(type(spec[key]) in (int, float) and low <= spec[key] <= high, "invalid " + key)
    require(spec["min_y"] <= spec["max_y"], "invalid habitat")
    if "habitat" in spec:
        validate_habitat(spec["habitat"])
    require(type(spec["count"]) is int and 0 <= spec["count"] <= 12, "invalid spawn count")
    require(type(spec["school"]) is bool, "invalid schooling flag")
    food = spec["food"]
    require(isinstance(food, list) and (1 <= len(food) <= 5 or (not food and spec["shape"] in ("seaweed", "phyto"))) and
            all(isinstance(f, str) and f in FOODS for f in food) and len(set(food)) == len(food),
            "invalid food")
    if "trophic" in spec:
        validate_trophic(spec)
    validate_v2_profiles(spec)
    return spec


def key_fingerprint(public_key):
    key = subprocess.run(["openssl", "pkey", "-pubin", "-in", str(public_key), "-outform", "DER"], capture_output=True, timeout=5, check=False)
    require(key.returncode == 0 and len(key.stdout) == 44 and key.stdout.startswith(bytes.fromhex("302a300506032b6570032100")), "trusted key must be Ed25519")
    return hashlib.sha256(key.stdout[-32:]).hexdigest()

def verify_signature(manifest, signature, public_key):
    require(len(signature) == 64, "invalid Ed25519 signature size")
    fingerprint=key_fingerprint(public_key)
    with tempfile.TemporaryDirectory() as tmp:
        message, sig = Path(tmp) / "manifest", Path(tmp) / "sig"
        message.write_bytes(manifest)
        sig.write_bytes(signature)
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin",
                                 "-inkey", str(public_key), "-rawin",
                                 "-in", str(message), "-sigfile", str(sig)],
                                capture_output=True, timeout=5, check=False)
        require(result.returncode == 0, "signature verification failed")
    return fingerprint


def verify_pack(path, public_key, creator_public_key=None):
    path = Path(path)
    require(0 < path.stat().st_size <= MAX_PACK, "archive size")
    archive = path.read_bytes()
    digest = hashlib.sha256(archive).hexdigest()
    import io
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        infos = z.infolist()
        require(len(infos) == 3 and {i.filename for i in infos} in (NAMES, {"manifest.json","scene.json","signature.bin"}), "unexpected archive entries")
        for i in infos:
            # Never extract: only read three bounded regular data entries by exact name.
            mode = (i.external_attr >> 16) & 0o170000
            require(not i.is_dir() and mode in (0, 0o100000) and not (i.flag_bits & 1)
                    and i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and 0 < i.file_size <= MAX_JSON, "unsafe ZIP entry")
        raw = z.read("manifest.json")
        signature = z.read("signature.bin")
        keys=[key for key in (public_key,creator_public_key) if key is not None]
        require(bool(keys),"no trusted resource signing key")
        for index,key in enumerate(keys):
            try:
                signer=verify_signature(raw,signature,key)
                break
            except PackError:
                if index==len(keys)-1: raise
        manifest = strict_json(raw)
        require(isinstance(manifest, dict) and set(manifest) == {
            "schemaVersion", "packageType", "speciesId", "packageVersion",
            "minEngineVersion", "dependencies", "files"}, "invalid manifest")
        require(type(manifest["schemaVersion"]) is int and manifest["schemaVersion"] in (1,2)
                and manifest["packageType"] in ("creature","scene"), "unsupported package type/schema")
        sid = manifest["speciesId"]
        is_scene = manifest["packageType"] == "scene"
        require(species_id(sid) and sid not in (PRESETS if is_scene else BUILTINS), "reserved resource")
        version(manifest["packageVersion"])
        require(version(manifest["minEngineVersion"]) <= ENGINE, "engine incompatible")
        require(manifest["schemaVersion"]==1 or version(manifest["minEngineVersion"]) >= (2,0,0), "V2 requires engine 2.0.0")
        deps = manifest["dependencies"]
        require(isinstance(deps, dict) and len(deps) <= 16, "invalid dependencies")
        for dep, minimum in deps.items():
            require(species_id(dep) and dep != sid, "invalid dependency")
            version(minimum)
        payload_name = "scene.json" if is_scene else "creature.json"
        require({i.filename for i in infos} == {"manifest.json",payload_name,"signature.bin"}, "payload type mismatch")
        payload = z.read(payload_name)
        require(manifest["files"] == {payload_name: hashlib.sha256(payload).hexdigest()}, "payload hash mismatch")
        if is_scene:
            require(version(manifest["minEngineVersion"]) >= (1,2,0), "scene requires engine 1.2.0")
            spec=validate_scene(strict_json(payload))
            require(spec["schemaVersion"]==1 or manifest["schemaVersion"]==2,"scene ecology requires V2 manifest")
            require(spec["id"]==sid,"scene ID mismatch")
            require(all(name in BUILTINS or name in deps for name,count in spec["population"].items() if count>0), "scene population dependency not declared")
        else:
            spec = validate_spec(strict_json(payload), sid)
            require(not (V2_FIELDS & set(spec)) or manifest["schemaVersion"]==2, "authored profiles require V2")
            if "social" in spec:
                require(all(x in BUILTINS or x in deps for x in spec["social"]["mutualists"]), "custom mutualist dependency not declared")
            if "trophic" in spec:
                require(version(manifest["minEngineVersion"]) >= (1,5,0), "regional food web requires engine 1.5.0")
                require(all(x in BUILTINS or x in deps for x in spec["trophic"]["prey"]),"custom prey dependency not declared")
            if "habitat" in spec:
                require(version(manifest["minEngineVersion"]) >= (1,4,0), "regional habitat requires engine 1.4.0")
            if "displayName" in spec or "appearance" in spec:
                require(version(manifest["minEngineVersion"]) >= (1,3,0), "custom appearance requires engine 1.3.0")
            require(spec["shape"] in LEGACY_SHAPES or version(manifest["minEngineVersion"]) >= (1, 1, 0), "new shape requires engine 1.1.0")
    return {"speciesId": sid, "version": manifest["packageVersion"], "sha256": digest,
            "dependencies": deps, "spec": spec, "signerFingerprint":signer, **({"packageType":"scene"} if is_scene else {})}


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_json(path, data):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(canonical(data))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class Registry:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / "registry.json"

    def read(self):
        if not self.path.exists():
            return {"schemaVersion": 1, "revision": 0, "species": {}}
        require(self.path.stat().st_size <= MAX_REGISTRY, "registry too large")
        data = strict_json(self.path.read_bytes())
        require(isinstance(data, dict) and data.get("schemaVersion") == 1
                and type(data.get("revision")) is int and isinstance(data.get("species"), dict),
                "registry invalid")
        return data

    def check_dependencies(self, data):
        entries = data["species"]
        for sid, item in list(entries.items())+list(data.get("scenes",{}).items()):
            if item["active"] is None or (sid in BUILTINS and sid in entries and item is entries[sid]) or (sid in PRESETS and item is data.get("scenes",{}).get(sid)):
                continue # retained historical collisions are never effective resources
            record = item["versions"][item["active"]]
            for dep, minimum in record["dependencies"].items():
                if dep in BUILTINS:
                    actual = (1, 0, 0) if dep in ("neon_fish", "shark", "orca", "blue_whale", "dolphin", "seal", "squid", "shrimp", "jellyfish") else (1, 1, 0)
                else:
                    other = entries.get(dep)
                    require(other is not None and other["active"] is not None, "dependency absent: " + dep)
                    actual = version(other["active"])
                require(actual >= version(minimum), "dependency version: " + dep)
        # Reject cycles among installed packages.
        visiting, done = set(), set()
        def visit(sid):
            require(sid not in visiting, "dependency cycle")
            if sid in done or sid in BUILTINS:
                return
            visiting.add(sid)
            item = entries[sid]
            for dep in item["versions"][item["active"]]["dependencies"]:
                visit(dep)
            visiting.remove(sid)
            done.add(sid)
        for sid, item in entries.items():
            if item["active"] is not None:
                visit(sid)

    def save(self, data):
        self.check_dependencies(data)
        data["revision"] += 1
        require(len(canonical(data)) <= MAX_REGISTRY, "registry size limit")
        atomic_json(self.path, data)
        return data["revision"]

    @contextmanager
    def locked(self):
        with (self.root / "registry.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def install(self, record, dry_run=False):
        with self.locked():
            return self._install(record, dry_run)

    def _install(self, record, dry_run=False):
        data = self.read()
        sid, ver = record["speciesId"], record["version"]
        require(species_id(sid) and sid not in (PRESETS if record.get("packageType")=="scene" else BUILTINS), "reserved resource")
        entries = data.setdefault("scenes",{}) if record.get("packageType")=="scene" else data["species"]
        require(sid in entries or len(entries) < MAX_SPECIES, "species capacity")
        item = entries.setdefault(sid, {"active": None, "versions": {}})
        versions = item["versions"]
        if ver in versions:
            old=versions[ver]
            if "signerFingerprint" not in old and "signerFingerprint" in record and old=={k:v for k,v in record.items() if k!="signerFingerprint"}:
                # Re-verification of the exact legacy archive supplies missing
                # provenance. Never infer a signer from its species ID.
                versions[ver]=record
                item["active"]=ver
                if dry_run:
                    self.check_dependencies(data)
                    require(len(canonical(data))<=MAX_REGISTRY,"registry size limit")
                    return data["revision"]
                return self.save(data)
            require(old == record, "version already exists with different content")
            require(item["active"] == ver, "use explicit version selection")
            return data["revision"]
        require(not versions or version(ver) > max(map(version, versions)), "version must increase")
        require(len(versions) < MAX_VERSIONS, "version retention limit")
        versions[ver] = record
        item["active"] = ver
        if dry_run:
            self.check_dependencies(data)
            require(len(canonical(data)) <= MAX_REGISTRY, "registry size limit")
            return data["revision"]
        return self.save(data)

    def reconcile_signers(self, allowed):
        """Quarantine active untrusted versions and transitive dependents.
        Retained specs and living residents are never deleted.
        """
        with self.locked():
            data=self.read()
            entries=data["species"]
            rows=list(entries.values())+list(data.get("scenes",{}).values())
            changed=False
            for item in rows:
                active=item["active"]
                if active is not None and item["versions"][active].get("signerFingerprint") not in allowed:
                    item["active"]=None
                    changed=True
            again=True
            while again:
                again=False
                for item in rows:
                    active=item["active"]
                    if active is None: continue
                    deps=item["versions"][active]["dependencies"]
                    if any(dep not in BUILTINS and (dep not in entries or entries[dep]["active"] is None or version(entries[dep]["active"])<version(minimum)) for dep,minimum in deps.items()):
                        item["active"]=None
                        changed=again=True
            return self.save(data) if changed else data["revision"]

    def select(self, sid, ver, package_type="creature", allowed=None):
        with self.locked():
            return self._select(sid, ver, package_type, allowed)

    def _select(self, sid, ver, package_type="creature", allowed=None):
        data = self.read()
        item = data.get("scenes",{}).get(sid) if package_type=="scene" else data["species"].get(sid)
        require(item is not None and (ver is None or ver in item["versions"]), "unknown retained version")
        require(ver is None or sid not in (PRESETS if package_type=="scene" else BUILTINS), "resource shadowed by bundled ID")
        require(ver is None or allowed is None or item["versions"][ver].get("signerFingerprint") in allowed,"resource signer no longer trusted; re-verify original archive")
        if item["active"] == ver:
            return data["revision"]
        item["active"] = ver
        return self.save(data)
