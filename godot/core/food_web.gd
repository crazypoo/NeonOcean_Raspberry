extends RefCounted
## Curated gameplay relationships. Species IDs are independent of silhouettes.
## Unknown custom taxa intentionally have no implicit live prey; stock feeding remains.
const REVISION := 1
const DIET := {
	"phytoplankton":[],
	"ice_algae":[],
	"marine_diatoms":[],
	"marine_dinoflagellates":[],
	"seaweed":[],
	"kelp":[],
	"seagrass":[],
	"zooplankton":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"arctic_copepod":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"krill":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"antarctic_krill":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"crystal_krill":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"neon_fish":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"clownfish":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"seychelles_anemonefish":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"seahorse":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"pacific_sardine":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"atlantic_herring":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"atlantic_mackerel":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"indian_mackerel":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"arctic_cod":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"antarctic_silverfish":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"capelin":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"blue_whale":["krill","antarctic_krill","crystal_krill"],
	"humpback_whale":["krill","antarctic_krill","crystal_krill","neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin"],
	"north_atlantic_right_whale":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"bowhead_whale":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"reef_manta_ray":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"oceanic_manta":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"whale_shark":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"crabeater_seal":["krill","antarctic_krill","crystal_krill"],
	"giant_clam":["zooplankton","arctic_copepod","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"atlantic_sea_scallop":["zooplankton","arctic_copepod","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"coral":["zooplankton","arctic_copepod","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"cold_water_coral":["zooplankton","arctic_copepod","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"orca":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","seal","hawaiian_monk_seal","ringed_seal","leopard_seal","crabeater_seal","california_sea_lion","gray_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","southern_elephant_seal","walrus","emperor_penguin","adelie_penguin","chinstrap_penguin","gentoo_penguin","blue_whale","humpback_whale","sperm_whale","pilot_whale","dolphin","beluga","bowhead_whale","north_atlantic_right_whale","narwhal","harbor_porpoise","pacific_white_sided_dolphin","indian_ocean_humpback_dolphin","indian_ocean_bottlenose","shark","greenland_shark","tiger_shark","sea_turtle","green_sea_turtle","hawksbill_turtle","sea_otter"],
	"shark":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","seal","hawaiian_monk_seal","ringed_seal","leopard_seal","crabeater_seal","california_sea_lion","gray_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","southern_elephant_seal","walrus","green_sea_turtle","sea_turtle","hawksbill_turtle"],
	"tiger_shark":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","seal","hawaiian_monk_seal","ringed_seal","leopard_seal","crabeater_seal","california_sea_lion","gray_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","southern_elephant_seal","walrus","green_sea_turtle","sea_turtle","hawksbill_turtle"],
	"greenland_shark":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","seal","hawaiian_monk_seal","ringed_seal","leopard_seal","crabeater_seal","california_sea_lion","gray_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","southern_elephant_seal","walrus"],
	"dolphin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"pilot_whale":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"sperm_whale":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"beluga":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"narwhal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"harbor_porpoise":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"pacific_white_sided_dolphin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"indian_ocean_humpback_dolphin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"indian_ocean_bottlenose":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid"],
	"seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"hawaiian_monk_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"ringed_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"california_sea_lion":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"gray_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"bearded_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"harp_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"hooded_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"weddell_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"southern_elephant_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","atlantic_cod","pacific_bluefin_tuna","atlantic_bluefin_tuna","atlantic_goliath_grouper","pacific_halibut","chum_salmon","black_rockfish","haddock","european_hake","garibaldi","california_sheephead","queen_angelfish","stoplight_parrotfish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","longnose_butterflyfish","shorthorn_sculpin","arctic_char","antarctic_toothfish","mackerel_icefish","wolf_eel","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"leopard_seal":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill","emperor_penguin","adelie_penguin","chinstrap_penguin","gentoo_penguin","crabeater_seal","weddell_seal","ringed_seal"],
	"walrus":["sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_urchin","starfish"],
	"sea_otter":["sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_urchin","starfish"],
	"emperor_penguin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"adelie_penguin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"chinstrap_penguin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"gentoo_penguin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"sea_turtle":["jellyfish","moon_jelly","seaweed","kelp","seagrass"],
	"green_sea_turtle":["seagrass","seaweed","kelp"],
	"dugong":["seagrass"],
	"hawksbill_turtle":["sea_anemone","jellyfish","moon_jelly"],
	"squid":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill"],
	"giant_squid":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill"],
	"antarctic_squid":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill"],
	"octopus":["shrimp","giant_tiger_prawn","northern_shrimp","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","neon_fish"],
	"giant_pacific_octopus":["shrimp","giant_tiger_prawn","northern_shrimp","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","neon_fish"],
	"common_octopus":["shrimp","giant_tiger_prawn","northern_shrimp","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","neon_fish"],
	"shrimp":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates","zooplankton","arctic_copepod"],
	"giant_tiger_prawn":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates","zooplankton","arctic_copepod"],
	"northern_shrimp":["phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates","zooplankton","arctic_copepod"],
	"crab":["shrimp","giant_tiger_prawn","northern_shrimp","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop"],
	"japanese_spider_crab":["shrimp","giant_tiger_prawn","northern_shrimp","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop"],
	"american_lobster":["shrimp","giant_tiger_prawn","northern_shrimp","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop"],
	"caribbean_spiny_lobster":["shrimp","giant_tiger_prawn","northern_shrimp","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop"],
	"hermit_crab":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"sea_snail":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"queen_conch":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"sea_urchin":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"starfish":["sea_snail","queen_conch","giant_clam","atlantic_sea_scallop"],
	"crown_of_thorns":["coral","cold_water_coral"],
	"deep_sea_brittle_star":[],
	"sea_cucumber":[],
	"tube_worm":[],
	"jellyfish":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"moon_jelly":["zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill"],
	"sea_anemone":["shrimp","giant_tiger_prawn","northern_shrimp","zooplankton","arctic_copepod"],
	"pacific_bluefin_tuna":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"atlantic_bluefin_tuna":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"atlantic_cod":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"atlantic_goliath_grouper":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"pacific_halibut":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"chum_salmon":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"black_rockfish":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"haddock":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"european_hake":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"giant_trevally":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"shorthorn_sculpin":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"arctic_char":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"antarctic_toothfish":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"mackerel_icefish":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"west_indian_ocean_coelacanth":["squid","giant_squid","shrimp","neon_fish","deep_sea_anglerfish"],
	"deep_sea_anglerfish":["neon_fish","clownfish","seychelles_anemonefish","seahorse","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin","shrimp","giant_tiger_prawn","northern_shrimp","squid","giant_squid","antarctic_squid","krill","antarctic_krill","crystal_krill"],
	"wolf_eel":["crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","sea_urchin","shrimp","giant_tiger_prawn","northern_shrimp"],
	"california_sheephead":["crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","sea_urchin","shrimp","giant_tiger_prawn","northern_shrimp"],
	"humphead_wrasse":["crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","sea_snail","queen_conch","giant_clam","atlantic_sea_scallop","sea_urchin","shrimp","giant_tiger_prawn","northern_shrimp"],
	"garibaldi":["zooplankton","arctic_copepod","seaweed","kelp"],
	"queen_angelfish":["zooplankton","arctic_copepod","seaweed","kelp"],
	"regal_angelfish":["zooplankton","arctic_copepod","seaweed","kelp"],
	"moorish_idol":["zooplankton","arctic_copepod","seaweed","kelp"],
	"longnose_butterflyfish":["zooplankton","arctic_copepod","seaweed","kelp"],
	"stoplight_parrotfish":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"],
	"powder_blue_tang":["seaweed","kelp","phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates"]
}
const FEEDING_KIND := {
	"phytoplankton":"producer",
	"ice_algae":"producer",
	"marine_diatoms":"producer",
	"marine_dinoflagellates":"producer",
	"seaweed":"producer",
	"kelp":"producer",
	"seagrass":"producer",
	"zooplankton":"grazing",
	"arctic_copepod":"grazing",
	"krill":"grazing",
	"antarctic_krill":"grazing",
	"crystal_krill":"grazing",
	"neon_fish":"predation",
	"clownfish":"predation",
	"seychelles_anemonefish":"predation",
	"seahorse":"predation",
	"pacific_sardine":"predation",
	"atlantic_herring":"predation",
	"atlantic_mackerel":"predation",
	"indian_mackerel":"predation",
	"arctic_cod":"predation",
	"antarctic_silverfish":"predation",
	"capelin":"predation",
	"blue_whale":"filter",
	"humpback_whale":"filter",
	"north_atlantic_right_whale":"filter",
	"bowhead_whale":"filter",
	"reef_manta_ray":"filter",
	"oceanic_manta":"filter",
	"whale_shark":"filter",
	"crabeater_seal":"filter",
	"giant_clam":"filter",
	"atlantic_sea_scallop":"filter",
	"coral":"filter",
	"cold_water_coral":"filter",
	"orca":"predation",
	"shark":"predation",
	"tiger_shark":"predation",
	"greenland_shark":"predation",
	"dolphin":"predation",
	"pilot_whale":"predation",
	"sperm_whale":"predation",
	"beluga":"predation",
	"narwhal":"predation",
	"harbor_porpoise":"predation",
	"pacific_white_sided_dolphin":"predation",
	"indian_ocean_humpback_dolphin":"predation",
	"indian_ocean_bottlenose":"predation",
	"seal":"predation",
	"hawaiian_monk_seal":"predation",
	"ringed_seal":"predation",
	"california_sea_lion":"predation",
	"gray_seal":"predation",
	"bearded_seal":"predation",
	"harp_seal":"predation",
	"hooded_seal":"predation",
	"weddell_seal":"predation",
	"southern_elephant_seal":"predation",
	"leopard_seal":"predation",
	"walrus":"predation",
	"sea_otter":"predation",
	"emperor_penguin":"predation",
	"adelie_penguin":"predation",
	"chinstrap_penguin":"predation",
	"gentoo_penguin":"predation",
	"sea_turtle":"predation",
	"green_sea_turtle":"grazing",
	"dugong":"grazing",
	"hawksbill_turtle":"grazing",
	"squid":"predation",
	"giant_squid":"predation",
	"antarctic_squid":"predation",
	"octopus":"predation",
	"giant_pacific_octopus":"predation",
	"common_octopus":"predation",
	"shrimp":"grazing",
	"giant_tiger_prawn":"grazing",
	"northern_shrimp":"grazing",
	"crab":"predation",
	"japanese_spider_crab":"predation",
	"american_lobster":"predation",
	"caribbean_spiny_lobster":"predation",
	"hermit_crab":"grazing",
	"sea_snail":"grazing",
	"queen_conch":"grazing",
	"sea_urchin":"grazing",
	"starfish":"predation",
	"crown_of_thorns":"predation",
	"deep_sea_brittle_star":"detritus",
	"sea_cucumber":"detritus",
	"tube_worm":"unsupported",
	"jellyfish":"predation",
	"moon_jelly":"predation",
	"sea_anemone":"predation",
	"pacific_bluefin_tuna":"predation",
	"atlantic_bluefin_tuna":"predation",
	"atlantic_cod":"predation",
	"atlantic_goliath_grouper":"predation",
	"pacific_halibut":"predation",
	"chum_salmon":"predation",
	"black_rockfish":"predation",
	"haddock":"predation",
	"european_hake":"predation",
	"giant_trevally":"predation",
	"shorthorn_sculpin":"predation",
	"arctic_char":"predation",
	"antarctic_toothfish":"predation",
	"mackerel_icefish":"predation",
	"west_indian_ocean_coelacanth":"predation",
	"deep_sea_anglerfish":"predation",
	"wolf_eel":"predation",
	"california_sheephead":"predation",
	"humphead_wrasse":"predation",
	"garibaldi":"grazing",
	"queen_angelfish":"grazing",
	"regal_angelfish":"grazing",
	"moorish_idol":"grazing",
	"longnose_butterflyfish":"grazing",
	"stoplight_parrotfish":"grazing",
	"powder_blue_tang":"grazing"
}
const REGIONS := {
	"pacific_reef":["clownfish","coral","crab","crown_of_thorns","giant_clam","green_sea_turtle","hawaiian_monk_seal","hawksbill_turtle","hermit_crab","jellyfish","marine_diatoms","marine_dinoflagellates","neon_fish","oceanic_manta","octopus","phytoplankton","reef_manta_ray","sea_anemone","sea_snail","sea_turtle","seahorse","seaweed","shark","shrimp","starfish","whale_shark","zooplankton"],
	"pacific_kelp":["black_rockfish","california_sea_lion","california_sheephead","chum_salmon","crab","garibaldi","giant_pacific_octopus","jellyfish","kelp","krill","marine_diatoms","moon_jelly","octopus","orca","pacific_bluefin_tuna","pacific_halibut","pacific_sardine","pacific_white_sided_dolphin","phytoplankton","sea_otter","sea_snail","sea_urchin","seal","seaweed","shrimp","starfish","wolf_eel","zooplankton"],
	"pacific_deep":["cold_water_coral","crab","deep_sea_anglerfish","deep_sea_brittle_star","giant_squid","japanese_spider_crab","octopus","sperm_whale","squid","starfish","tube_worm"],
	"atlantic_shelf":["american_lobster","atlantic_bluefin_tuna","atlantic_cod","atlantic_herring","atlantic_mackerel","atlantic_sea_scallop","blue_whale","capelin","common_octopus","crab","dolphin","european_hake","gray_seal","haddock","harbor_porpoise","harp_seal","humpback_whale","krill","marine_diatoms","moon_jelly","north_atlantic_right_whale","orca","phytoplankton","pilot_whale","sea_snail","seal","seaweed","shrimp","sperm_whale","squid","zooplankton"],
	"atlantic_reef":["atlantic_goliath_grouper","caribbean_spiny_lobster","common_octopus","coral","crab","green_sea_turtle","hawksbill_turtle","hermit_crab","jellyfish","marine_dinoflagellates","neon_fish","oceanic_manta","octopus","phytoplankton","queen_angelfish","queen_conch","sea_anemone","sea_snail","sea_turtle","seahorse","seaweed","shrimp","starfish","stoplight_parrotfish","zooplankton"],
	"atlantic_deep":["cold_water_coral","crab","deep_sea_anglerfish","giant_squid","octopus","sea_cucumber","sperm_whale","squid","starfish","tube_worm"],
	"indian_reef":["clownfish","coral","crab","giant_trevally","hawksbill_turtle","hermit_crab","humphead_wrasse","jellyfish","longnose_butterflyfish","marine_diatoms","marine_dinoflagellates","moorish_idol","neon_fish","oceanic_manta","octopus","phytoplankton","powder_blue_tang","reef_manta_ray","regal_angelfish","sea_anemone","sea_snail","sea_turtle","seahorse","seaweed","seychelles_anemonefish","shrimp","starfish","tiger_shark","whale_shark","zooplankton"],
	"indian_seagrass":["crab","dolphin","dugong","giant_tiger_prawn","green_sea_turtle","indian_mackerel","indian_ocean_bottlenose","indian_ocean_humpback_dolphin","neon_fish","phytoplankton","sea_snail","sea_turtle","seagrass","seahorse","seaweed","shrimp","zooplankton"],
	"indian_deep":["cold_water_coral","crab","deep_sea_anglerfish","giant_squid","octopus","sperm_whale","squid","starfish","tube_worm","west_indian_ocean_coelacanth"],
	"arctic_ice":["arctic_cod","arctic_copepod","bearded_seal","beluga","bowhead_whale","harp_seal","ice_algae","marine_diatoms","narwhal","orca","phytoplankton","ringed_seal","zooplankton"],
	"arctic_shelf":["arctic_char","arctic_cod","atlantic_cod","bearded_seal","beluga","capelin","greenland_shark","haddock","harp_seal","hooded_seal","northern_shrimp","orca","phytoplankton","ringed_seal","sea_cucumber","shorthorn_sculpin","walrus","zooplankton"],
	"arctic_deep":["cold_water_coral","deep_sea_brittle_star","greenland_shark","sea_cucumber"],
	"southern_ice":["adelie_penguin","antarctic_krill","antarctic_silverfish","antarctic_squid","crabeater_seal","crystal_krill","emperor_penguin","ice_algae","krill","leopard_seal","orca","phytoplankton","weddell_seal","zooplankton"],
	"southern_shelf":["antarctic_krill","antarctic_silverfish","antarctic_toothfish","emperor_penguin","gentoo_penguin","humpback_whale","krill","leopard_seal","mackerel_icefish","orca","phytoplankton","sea_cucumber","southern_elephant_seal","zooplankton"],
	"southern_open":["adelie_penguin","antarctic_krill","antarctic_silverfish","antarctic_squid","blue_whale","chinstrap_penguin","humpback_whale","krill","leopard_seal","marine_diatoms","orca","phytoplankton","sperm_whale","squid","zooplankton"]
}
const MUTUALISM := [["clownfish","sea_anemone"],["seychelles_anemonefish","sea_anemone"]]
const CLEANING := [["shrimp","neon_fish"],["shrimp","clownfish"],["shrimp","seychelles_anemonefish"]]
const COMPETITION := [["sea_urchin","sea_snail"],["sea_urchin","queen_conch"],["atlantic_cod","haddock"],["atlantic_herring","atlantic_mackerel"],["powder_blue_tang","regal_angelfish"]]
const SCAVENGERS := ["shrimp","giant_tiger_prawn","northern_shrimp","crab","hermit_crab","japanese_spider_crab","american_lobster","caribbean_spiny_lobster","starfish","deep_sea_brittle_star","sea_cucumber"]
const DEFENSE := {"humpback_whale":["orca"],"sperm_whale":["orca"],"pilot_whale":["orca"]}
const COOPERATIVE := ["orca"]
static func prey_ids(spec:Dictionary) -> Array:
	if DIET.has(str(spec.get("id",""))):
		return DIET[str(spec.id)]
	var t:Variant=spec.get("trophic")
	return t.prey if t is Dictionary and t.get("prey") is Array else []
static func allows(predator:Dictionary,prey:Dictionary) -> bool:
	return predator.get("id","")!=prey.get("id","") and prey_ids(predator).has(prey.get("id",""))
static func feeding_kind(spec:Dictionary) -> String:
	if FEEDING_KIND.has(str(spec.get("id",""))):
		return FEEDING_KIND[str(spec.id)]
	var t:Variant=spec.get("trophic")
	return str(t.get("role","custom")) if t is Dictionary else "custom"
static func filter_feeder(spec:Dictionary) -> bool:
	return feeding_kind(spec)=="filter"
static func producer(spec:Dictionary) -> bool:
	return feeding_kind(spec)=="producer"
static func scavenger(spec:Dictionary) -> bool:
	return SCAVENGERS.has(spec.get("id","")) or (not DIET.has(spec.get("id","")) and feeding_kind(spec)=="scavenger")
static func pair_has(pairs:Array,a:String,b:String) -> bool:
	return pairs.has([a,b]) or pairs.has([b,a])
static func interaction(a:String,b:String) -> String:
	if pair_has(MUTUALISM,a,b): return "mutualism"
	if pair_has(CLEANING,a,b): return "cleaning"
	if pair_has(COMPETITION,a,b): return "competition"
	return ""
static func region_allows(biome:String,sid:String) -> bool:
	return biome.is_empty() or (REGIONS.has(biome) and REGIONS[biome].has(sid))

static func edge_kind(a:Dictionary,b:Dictionary) -> String:
	if producer(b): return "grazing"
	if filter_feeder(a): return "filter"
	return "predation"
static func region_spec(biome:String,spec:Dictionary) -> bool:
	if DIET.has(str(spec.get("id",""))):
		return region_allows(biome,str(spec.id))
	var h:Variant=spec.get("habitat")
	return h is Dictionary and h.get("biomes") is Array and h.biomes.has(biome) if h!=null else biome.is_empty()
static func region_pair(biome:String,a:Dictionary,b:Dictionary) -> bool:
	return region_spec(biome,a) and region_spec(biome,b)

# Virtual ectoparasite load, not a 121st rendered species or a taxonomic host record.
const PARASITE_HOSTS := ["neon_fish","clownfish","seychelles_anemonefish","atlantic_cod","atlantic_herring","atlantic_mackerel","arctic_cod","antarctic_silverfish","pacific_sardine","indian_mackerel","capelin","garibaldi","powder_blue_tang","regal_angelfish"]
const HABITAT_PROVIDERS := {"sea_anemone":"anemone","kelp":"weed","seagrass":"weed","seaweed":"weed","coral":"cave","cold_water_coral":"cave"}
