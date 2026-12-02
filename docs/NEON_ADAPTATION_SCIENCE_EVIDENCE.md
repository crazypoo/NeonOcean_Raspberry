# ADAPTATION-010 evidence dossier and independent-review checklist

Scope: actual implemented ADAPTATION-001–050; not genetic selection. Sources reviewed at abstract level 2026-12-02. This is a developer evidence dossier, NOT independent expert approval or calibration of game coefficients.

| Mechanism | External evidence | Model limitation |
|---|---|---|
| Directional osmotic acclimation | Physiological mechanisms used by fish to cope with salinity stress, PMID 26085667, https://pubmed.ncbi.nlm.nih.gov/26085667/ | The cited mechanisms are specifically discussed in euryhaline fish; direction and magnitude are physiologically relevant, but this cannot be generalized as measured tolerance of the three pilot species; no evidence for the exact 2 PSU, 10% injury attenuation, or 24 h formation thresholds in the three pilot species. |
| Combined heat and oxygen stress | Hypoxia and High Temperature as Interacting Stressors: Will Plasticity Promote Resilience of Fishes in a Changing World?, PMID 36548973, https://pubmed.ncbi.nlm.nih.gov/36548973/ | Partial compensation is plausible; joint stress responses vary and evidence is limited. No validation for the model's normalized pressure formula or acute/chronic timescales. |
| Species and context-specific hypoxia | A new analysis of hypoxia tolerance in fishes using a database of critical oxygen level (Pcrit), https://pmc.ncbi.nlm.nih.gov/articles/PMC4849809/ | Physical oxygen tolerance varies with species, temperature, body mass and salinity. The game oxygen index is not Pcrit, dissolved oxygen mg/L or saturation. |
| Social grouping | Impacts of climate-related stressors on social group cohesion and individual sociability in fish, PMID 38941355, https://pubmed.ncbi.nlm.nih.gov/38941355/ | Review reports some evidence of reduced cohesion at low oxygen. The 20% reduction in game school-affinity increments is a deliberately bounded proxy, not an empirically estimated effect or a prediction of schooling geometry. |
| Genetic vs acquired phenotype | Fish models to explore epigenetic determinants of hypoxia-tolerance, PMID 39778711, https://pubmed.ncbi.nlm.nih.gov/39778711/ | Individual acclimation must not be presented as a genetic adaptation. No claim about inheritance, epigenetic memory or multigeneration calibration. |

## Required external review (not yet performed)

An independent fish ecophysiology/ecology reviewer must assess: species identity and applicability; temperature/salinity/oxygen baselines; interaction of stressors; age and developmental stage; nutrition/assimilation and energy units; time scales; social proxy; limits and welfare of educational interpretation. Record reviewer identity/qualification, reviewed commit, date, objections, proposed corrections, and disposition. No auto-approval. The existing game numerical parameters and code-level conservation are not biological measurements. Keep the user-directed default-on settings with explicit supported-mode and safety fences. The independent review remains an open acceptance gate.

## Batch 16 review handoff

Rechecked the PubMed abstracts of PMID 26085667, 36548973, 38941355 and 39778711. The published reviews support qualitative mechanisms, not the simulator's numeric coefficients. The salinity source concerns euryhaline fish; combined hypoxia/heat compensation is typically partial and species/context dependent; the grouping review describes limited evidence and does not calibrate graph affinity; epigenetic variation is not a license to inherit the game's individual acquired score. The Pcrit citation is retained from the earlier dossier, not independently re-evaluated here.

The exact code/CI evidence for the reviewed version d4b75b42a605bbc36b0b0b3e096b9f63d79c39f6 is in the ledger, including actual 54,000-tick pressure recovery and two-fish social graph settlement. These verify implementation behavior, not biological truth. Review disposition remains pending. For each mechanism, the external reviewer should record source relevance (direct species evidence / other species / general qualitative context), numerical support (measured / proxy / unsupported), proposed changes, and approval or rejection of the educational wording. No reviewer identity or approval is fabricated.

## Batch 20 source audit (2026-12-02)

Additional source checks for foundation scope and units:

| Topic | Source | Relevance and limits |
|---|---|---|
| Reversible acclimation vs genetic evolution | Hypoxia and High Temperature as Interacting Stressors, DOI 10.1086/722115, https://www.journals.uchicago.edu/doi/10.1086/722115 ; Plastic and evolutionary responses to climate change in fish, DOI 10.1111/eva.12135, https://pmc.ncbi.nlm.nih.gov/articles/PMC3894899/ | Individual acclimation is generally reversible over variable timescales. Population genetic change is distinct and requires heritable variation and evidence. The game's fixed time constants are design proxies. |
| Oxygen units | A new analysis of hypoxia tolerance in fishes using a database of critical oxygen level (Pcrit), https://pmc.ncbi.nlm.nih.gov/articles/PMC4849809/ | Source checked: Pcrit describes aspects of oxygen extraction capacity and varies between species/populations. It is not interchangeable with the game's 0–100 oxygen index; Pcrit alone does not exhaust hypoxia tolerance. |
| Activity timing | Circadian rhythms in zebrafish (Danio rerio) behaviour and the sources of their variability, PMID 33331134, https://pubmed.ncbi.nlm.nih.gov/33331134/ | Review supports light/other cue effects and variable rhythms in zebrafish; not direct evidence for any of the three pilot IDs or a universal midnight reduction. The 4% game rhythm and imposed 24h phase are design choices, not measured clocks. |
| Nutrition | Fish gut plasticity and its role as a potential mechanism for coping with warming and hypoxia, PMID 40605717, https://pubmed.ncbi.nlm.nih.gov/40605717/ | Review discusses functional and structural gut plasticity and research gaps; not evidence for the game's 5% assimilation gain or energy/satiety transfer coefficients. |

### Reviewer response record (blank, not approval)

- Reviewed source/commit: 9fbf5f9ec755dc010c0cc6113284bb4fba44ead6 plus Batch 20 contract changes (reviewer must pin the actual reviewed commit).
- Reviewer name, institutional affiliation or qualification: pending.
- Conflicts of interest and independence: pending.
- Per mechanism: species applicability, evidence level, parameter evidence, objections, requested changes and disposition: pending.
- Overall disposition (approve / request changes / reject), date and signature: pending.

This is an internal literature and implementation audit. Independent expert review remains unperformed. A source being peer reviewed does not imply that the authors have reviewed this simulator. Do not change ADAPTATION-010 to verified without the recorded external review and resolution of objections.

## Batch 21: verified bibliography and taxonomic applicability (2026-12-02)

Repository checked at d5136447bd9e5d56541beb443bddbdcdc10d481b. `godot/data/species.json` contains the three game IDs without species-level scientific names; `godot/data/species_education_v1.json` maps each to an educational entry with kind=group. The exact mappings are:

| Pilot ID | Education group | Consequence for review |
|---|---|---|
| clownfish | clown | Cannot assume a particular Amphiprion species, strain or measured thermal/salinity tolerance. |
| neon_fish | bony_fish | Broad fictional/educational fish entry; do not identify as a particular freshwater or marine neon fish from its common name. |
| seahorse | seahorse | Group-level seahorse entry; do not assign a particular Hippocampus species or calibrated physiology. |

These are simulator identity keys, not taxonomic determinations. Group-based qualitative evidence can justify an explicitly fictional educational proxy; species-specific calibration requires species identification and relevant measurements. No cited publication is a direct independent review of NeonOcean.

| Verified source | Reviewable qualitative claim | Applicability to game coefficients |
|---|---|---|
| [PMID 26085667](https://pubmed.ncbi.nlm.nih.gov/26085667/) | Fish sense the direction and magnitude of osmotic disturbance and respond physiologically. | General mechanism, not pilot-specific numeric limits. |
| [PMID 36548973](https://pubmed.ncbi.nlm.nih.gov/36548973/) | Plastic responses to heat and hypoxia vary by species, exposure and timing. | No universal compensation factor or duration. |
| [PMC4849809](https://pmc.ncbi.nlm.nih.gov/articles/PMC4849809/) | Critical oxygen measurements vary across taxa and biological conditions; Pcrit is not the sole measure of tolerance. | Game index has no physical conversion. |
| [PMID 38941355](https://pubmed.ncbi.nlm.nih.gov/38941355/) | Environmental stressors may alter grouping/social behavior. | No measured graph-affinity multiplier. |
| [PMID 39778711](https://pubmed.ncbi.nlm.nih.gov/39778711/) | Epigenetic variation and hypoxia tolerance are an active research topic. | No support for inheriting game scores. |
| [PMC3894899](https://pmc.ncbi.nlm.nih.gov/articles/PMC3894899/) | Phenotypic plasticity and genetic variation can both influence fish responses. | Distinguish individual response from population evolution. |
| [PMID 33331134](https://pubmed.ncbi.nlm.nih.gov/33331134/) | Zebrafish activity rhythms vary with cues and development. | Other taxon; not calibration for a pilot or universal activity phase. |
| [PMID 40605717](https://pubmed.ncbi.nlm.nih.gov/40605717/) | Gut plasticity is relevant to warming/hypoxia and has research gaps. | No numeric assimilation or reserve coefficient validation. |

Bibliographic check used the public PubMed/PMC records and available abstracts/text, not a new meta-analysis. For review, record applicability and approve/qualify/reject each mechanism, numerical proxy and educational statement. Reviewer must explicitly address whether group-level representations are acceptable for the intended educational use, and whether identification or further calibration is required. Actual reviewer identity, signature, decision and objection resolution: absent. ADAPTATION-010 remains open. Engineering tests and published literature do not constitute independent expert sign-off.

## Batch 38: expanded evolutionary evidence (ADAPTATION-010, 074, 078, 079)

The evidence dossier now covers the genetics/selection half of 001–080 as well as individual plasticity. Public literature consulted on 2026-12-02:

| Source | Supported interpretation | Limit for NeonOcean |
|---|---|---|
| Lande & Arnold (1983), The Measurement of Selection on Correlated Characters, https://doi.org/10.1111/j.1558-5646.1983.tb00236.x | Trait distributions and reproductive success can be associated; correlated traits complicate direct attribution. | Retained child-parent links are incomplete observations, not full relative fitness or a multivariate selection gradient. |
| Measuring Natural Selection on Genotypes and Phenotypes in the Wild, https://pmc.ncbi.nlm.nih.gov/articles/PMC3918505/ | Survival/reproduction comparisons and heritability are different components of evolutionary inference. | Four bounded game coefficients, blending inheritance and mutation are not measured alleles or heritability. No breeder-equation calibration. |
| Phenotypic selection in natural populations: what have we learned in 40 years?, https://academic.oup.com/evolut/article/77/7/1493/7146186 | Within-generation selection and heritable transmission across generations must be distinguished. | Controlled maturation, feeding, initial age and detached sampling do not establish autonomous ecological causality. |
| Plastic and evolutionary responses to climate change in fish, https://doi.org/10.1111/eva.12135 | Individual plasticity and genetic evolution can be difficult to distinguish; controlled designs and temporal evidence are important. | Do not treat reversible adaptation state as inherited or infer species-specific fitness coefficients from group IDs. |

External reviewer must separately approve the educational description of genetics, mutation, drift, migration, retained parent weighting, censored deaths/removals, controlled maturation and age opening, resource units and actual selection claims. Record the exact reviewed revision, source applicability, independent qualifications, objections, dispositions and signed approval. No reviewer has been supplied or approval obtained. The scientific gate is open even when engineering regressions pass.

## Batch 44 evidence boundary for independent review

Full newborn-to-authored-maturity and two complete gestations now have identical Reference/ARM64/x86_64 focused receipts. The age scale is a game policy and resource support is externally accounted. Age-at-death remains controlled. The next matched test varies spatial access to a mate, not its trait; any difference in inherited speed contributions is mediated by the existing nearest eligible partner rule. Do not infer that speed causes mating success, or present that difference as empirical natural selection. Review both treatment assignment and retained parent-link denominator independently before educational presentation. No independent sign-off has been obtained.

## Batch 45 review scope

The controlled size intervention explicitly changes which adult holds a small or large inherited game body-size coefficient while preserving opening trait distribution and stock demand. Existing biomass-based capacity, not a newly authored selection coefficient, mediates the proposed conception difference. Full gestation and actual child links are required by the new test; no empirical fitness, allele frequencies, complete lifetime fitness or independent review claim is authorized. A strict long-run receipt must additionally witness new cross-generation births and death within the actual run; missing lineage is censored, not evidence of no reproduction. Pending execution and external review.
