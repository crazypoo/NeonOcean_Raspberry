# ADAPTATION-010 evidence dossier and independent-review checklist

Scope: actual implemented ADAPTATION-001–050; not genetic selection. Sources reviewed at abstract level 2026-12-02. This is a developer evidence dossier, NOT independent expert approval or calibration of game coefficients.

| Mechanism | External evidence | Model limitation |
|---|---|---|
| Directional osmotic acclimation | Physiological mechanisms used by fish to cope with salinity stress, PMID 26085667, https://pubmed.ncbi.nlm.nih.gov/26085667/ | Direction and magnitude of salinity change are physiologically relevant; no evidence for the exact 2 PSU, 10% injury attenuation, or 24 h formation thresholds in the three pilot species. |
| Combined heat and oxygen stress | Hypoxia and High Temperature as Interacting Stressors: Will Plasticity Promote Resilience of Fishes in a Changing World?, PMID 36548973, https://pubmed.ncbi.nlm.nih.gov/36548973/ | Partial compensation is plausible; joint stress responses vary and evidence is limited. No validation for the model's normalized pressure formula or acute/chronic timescales. |
| Species and context-specific hypoxia | A new analysis of hypoxia tolerance in fishes using a database of critical oxygen level (Pcrit), https://pmc.ncbi.nlm.nih.gov/articles/PMC4849809/ | Physical oxygen tolerance varies with species, temperature, body mass and salinity. The game oxygen index is not Pcrit, dissolved oxygen mg/L or saturation. |
| Social grouping | Impacts of climate-related stressors on social group cohesion and individual sociability in fish, PMID 38941355, https://pubmed.ncbi.nlm.nih.gov/38941355/ | Review reports some evidence of reduced cohesion at low oxygen. The 20% reduction in game school-affinity increments is a deliberately bounded proxy, not an empirically estimated effect or a prediction of schooling geometry. |
| Genetic vs acquired phenotype | Fish models to explore epigenetic determinants of hypoxia-tolerance, PMID 39778711, https://pubmed.ncbi.nlm.nih.gov/39778711/ | Individual acclimation must not be presented as a genetic adaptation. No claim about inheritance, epigenetic memory or multigeneration calibration. |

## Required external review (not yet performed)

An independent fish ecophysiology/ecology reviewer must assess: species identity and applicability; temperature/salinity/oxygen baselines; interaction of stressors; age and developmental stage; nutrition/assimilation and energy units; time scales; social proxy; limits and welfare of educational interpretation. Record reviewer identity/qualification, reviewed commit, date, objections, proposed corrections, and disposition. No auto-approval. The existing game numerical parameters and code-level conservation are not biological measurements. Keep the user-directed default-on settings with explicit supported-mode and safety fences. The independent review remains an open acceptance gate.
