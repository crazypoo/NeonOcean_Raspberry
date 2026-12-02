# ADAPTATION-001–080 implementation ledger

Baseline cab34fb. Scope is the agreed 001–080; 081–100 not counted. V=executed focused verification, I=implemented awaiting execution/acceptance, P=partial, O=not started. Weighted index (V+I+0.5P)/80. No independent science or release gate certified.

| ID | Task | Status |
|---|---|---|
| ADAPTATION-001 | 科学定义及范围 | I |
| ADAPTATION-002 | 游戏模型与非实证声明 | I |
| ADAPTATION-003 | 状态所有权边界 | I |
| ADAPTATION-004 | 现有生理模型迁移审计 | I |
| ADAPTATION-005 | 低频更新时间与预算 | I |
| ADAPTATION-006 | 有界参数和非有限输入处理 | V |
| ADAPTATION-007 | 物种适用范围与自定义资源隔离 | V |
| ADAPTATION-008 | 独立版本及接口 | I |
| ADAPTATION-009 | 存档与协议迁移设计 | V |
| ADAPTATION-010 | 科学资料与独立审核 | P |
| ADAPTATION-011 | 温度目标算法 | V |
| ADAPTATION-012 | 热驯化形成和衰减 | V |
| ADAPTATION-013 | 冷热双向和阶段限制 | V |
| ADAPTATION-014 | 能量营养健康成本 | V |
| ADAPTATION-015 | 严格模式及极端风险保护 | V |
| ADAPTATION-016 | 盐度压力评估 | V |
| ADAPTATION-017 | 溶氧压力评估 | V |
| ADAPTATION-018 | 盐度生理驯化 | V |
| ADAPTATION-019 | 低氧生理驯化 | V |
| ADAPTATION-020 | 实际生理/Native一致性验收 | V |
| ADAPTATION-021 | 行为可塑性状态 | I |
| ADAPTATION-022 | 现有认知经验只读接口 | I |
| ADAPTATION-023 | 危险区域回避适应 | I |
| ADAPTATION-024 | 觅食策略可塑性 | V |
| ADAPTATION-025 | 活动节律变化 | I |
| ADAPTATION-026 | 社交与探索调整 | P |
| ADAPTATION-027 | 行为适应成本 | V |
| ADAPTATION-028 | 恢复及遗忘 | I |
| ADAPTATION-029 | 决策优先级与预算 | V |
| ADAPTATION-030 | 真实运动场景验收 | V |
| ADAPTATION-031 | 食物可用性暴露 | V |
| ADAPTATION-032 | 营养需求与摄入 | I |
| ADAPTATION-033 | 食谱切换许可 | V |
| ADAPTATION-034 | 消化效率适应 | V |
| ADAPTATION-035 | 饥饿应激 | V |
| ADAPTATION-036 | 储能分配 | V |
| ADAPTATION-037 | 觅食成本 | V |
| ADAPTATION-038 | 食物网权威约束 | V |
| ADAPTATION-039 | 长期营养恢复 | V |
| ADAPTATION-040 | 资源守恒验收 | V |
| ADAPTATION-041 | 压力负荷模型 | I |
| ADAPTATION-042 | 适应形成成本 | V |
| ADAPTATION-043 | 恢复窗口 | V |
| ADAPTATION-044 | 持续应激与急性应激 | V |
| ADAPTATION-045 | 多压力协同 | V |
| ADAPTATION-046 | 年龄阶段差异 | V |
| ADAPTATION-047 | 健康事件来源 | V |
| ADAPTATION-048 | 极端风险与死亡边界 | P |
| ADAPTATION-049 | 宠物/自然模式边界 | I |
| ADAPTATION-050 | 长期压力验收 | P |
| ADAPTATION-051 | 基因型与表现型接口 | P |
| ADAPTATION-052 | 现有遗传字段审计 | P |
| ADAPTATION-053 | 表型修饰有界模型 | I |
| ADAPTATION-054 | 环境诱导表型 | P |
| ADAPTATION-055 | 可逆表型恢复 | I |
| ADAPTATION-056 | 非遗传状态隔离 | I |
| ADAPTATION-057 | 基因型不变检查 | P |
| ADAPTATION-058 | 兼容旧存档 | P |
| ADAPTATION-059 | Native状态所有权 | O |
| ADAPTATION-060 | 表现型回归 | P |
| ADAPTATION-061 | 遗传变异接口 | O |
| ADAPTATION-062 | 出生事务原子性 | O |
| ADAPTATION-063 | 父母基因来源 | O |
| ADAPTATION-064 | 突变与随机数 | O |
| ADAPTATION-065 | 遗传性状范围 | O |
| ADAPTATION-066 | 家系身份与谱系 | O |
| ADAPTATION-067 | 适应状态不随出生复制 | I |
| ADAPTATION-068 | 繁殖与资源约束 | O |
| ADAPTATION-069 | 跨代恢复与OTA | P |
| ADAPTATION-070 | 真实出生死亡双架构验收 | O |
| ADAPTATION-071 | 种群性状分布 | O |
| ADAPTATION-072 | 差异生存统计 | O |
| ADAPTATION-073 | 差异繁殖统计 | O |
| ADAPTATION-074 | 自然选择模型 | O |
| ADAPTATION-075 | 遗传漂变 | O |
| ADAPTATION-076 | 迁移与基因流 | P |
| ADAPTATION-077 | 生态承载与生态位约束 | O |
| ADAPTATION-078 | 多代对照实验 | O |
| ADAPTATION-079 | 多代生态守恒与科学审核 | O |
| ADAPTATION-080 | 正式激活及实机验收 | O |

Totals: 32 V, 18 I, 12 P, 18 O; weighted index 70%.

Batch 01: pure model extracts the existing thermal policy and reuses ecology's only offset writer and existing Vital/Health costs, finite guards and known-policy fence; strict/custom no tolerance extension, no new persistent state, no per-frame traversal or RNG. Detached salinity/oxygen deficit diagnostic does not change tolerance or health. GDScript targeted fixtures authored, reference and Native CI steps inserted ahead of broad failing regressions. Native test uses existing script-side thermal owner, not a new native physiology field. No new activation switch needed for existing thermal policy; all new salinity/oxygen physiology, behavior changes, genetic modifications and selection remain inactive/unimplemented. No actual new test execution at commit time. Current lifecycle birth/death and regional regressions block cross-generation activation. Existing numerical parameters are gameplay approximations, not empirical species values. 009 partial because no new schema; 010 partial scope statement only; 020 partial reference fixture only; 045 partial existing thermal safety; 051/052/057 partial existing genotype audit and controlled no-write check.

Batch 02: Godot 4.3 parse and ADAPTATION foundation/thermal steps success at 9dcfbce (46843565558); Python 344 tests, 343 pass/1 skip (46843565669). Mark focused thermal/diagnostic tests V; full native and regional life acceptance pending. Implement default-off transient per-world shadow experiment at existing 10-second ecology water boundary, conservative three built-in pilot IDs, exact canonical spec, natural-only, bounded roster, no resident writes, no mutation/selection/feeding/health effect, no new persistence schema. Normalized salt and mild oxygen candidate formation/decay, local cognition danger/food read-only, pressure and nutritional load, detached summaries, cleanup on mode disable/reset/roster update. No actual tolerance or movement changes; 018/019 and behavior stages partial, 022 and 041 implemented (only read-only interface/pressure index, not empirical). Added controlled shadow tests; moved Native adaptation test ahead of expanded rebuild to avoid unrelated gate. New tests not yet executed. Experimental shadow intentionally resets on restart/world adoption and must not be presented as durable physiology. Native birth/death and regional food-web failures still block evolution. Overall 37.5%.

Batch 03: Batch 02 Godot parse and foundation/thermal/controlled shadow step passed at f1c07fc (46844073876); both Native architecture adaptation steps success (46844073815), full jobs still running when checked. Python 343 pass/1 skip (46844073801). Added optional exact binary64 version-1 adaptation snapshot envelope through actual WorldSnapshot capture/restore and Python WorldStore validation; legacy missing section valid, disabled restore validates then discards, invalid owner/field rejects candidate. World-local candidate rows removed on death/removal and atomic migration, never inherited by children or transferred between worlds. Separate default-off NEONOCEAN_ADAPTATION_MOTION flag permits only bounded 0–8% discretionary cruise throttle after survival/goal exclusions; no salinity/oxygen tolerance, actual energy accounting, feeding, genetic or reproductive changes. Real water-update/renderer snapshot, invalid candidate/legacy, disabled and motion-factor fixtures, real SQLite save rejection/migration helper tests authored, not yet executed. No full runtime motion A/B, independent scientific review, Native state ownership, real migration/OTA rollback qualification or Pi tests yet. New optional schema must not be interpreted as permission to activate; older software can lose these optional experimental rows. 018/019 remain partial, actual acclimation effects inactive; evolution remains blocked by lifecycle and regional failures. Overall 49.375% weighted engineering estimate.

Batch 04: c79a494 Python 345 tests, 344 passed/1 skip (46844626815), including actual WorldStore adaptation wire save/atomic rejection. Godot parse success, ADAPTATION focused steps failed on reference and both Native architectures (46844626920, 46844626838); detailed job logs unavailable while jobs running. No claim of root cause or resolution. Added ordinary snapshot baseline, region membership synchronization, restore diagnostic reason, guarded missing-row path and exact orphan rejection reason. Keep independent cognition OTA step running after adaptation failure. Optional default-off cost settlement via canonical Vitals writer at existing water cadence, only new positive candidate growth, no double charge during decay/restore and survival floors. No tolerance effect, mass creation, reproduction or genome writes. Controlled cost tests authored, not executed yet. Downgrade 009/058 I→P pending actual renderer restore success; 042 remains partial (candidate vital-index costs, no physical energy budget). Overall 48.125% engineering estimate.

Batch 05: complete c79a494 logs from 46844626920/46844626838 show the only focused ADAPTATION error on all three backends is "actual snapshot carries exact scores"; other focused assertions did not report errors. Subsequent e671ecc still fails focused steps; logs not yet complete. Python 345 tests (344 pass, 1 skip, 46845321546); independent cognition OTA and reference 200-resident steps success; previous Native 200-resident smoke steps both passed, broad birth/death and regional regressions remain. Correct the JSON envelope comparison by accepting integral version 1 as int or float while requiring exact owner/key sets, valid binary64 strings and byte-identical score payloads; add changed-score negative test. This is a targeted diagnosis, not confirmed new pass. Add optional paid mild hypoxia injury attenuation (at most 10%, game approximation) to existing ecological health settlement; requires all experiment/cost/physiology flags, canonical pilot, natural/free or fantasy, prior score, mild isolated hypoxia, sufficient resources, no air risk. Existing canonical stress/risk/refuge/oxygen thresholds remain unchanged; no salinity relief, no oxygen generation, no health healing. Maintenance costs through Vitals, effect receipt transient. Controlled tests authored; actual effect and integration not yet verified. 019/042/047 remain P; 009/058 remain P until focused restore success. No task promotion on unexecuted patch. Overall 48.125%.

Batch 06 (001–050 only): at 2d0572a, focused ADAPTATION steps passed on Godot reference and both Native architectures (46845813285/46845814734), confirming exact V1 restoration, controlled formation cost and paid hypoxia factor; Python 345 tests, 344 pass/1 skip (46845813308). 009 V for focused existing restore/SQLite validation; 058 outside this batch unchanged pending wider compatibility. V2 adds exact directional salt score to prevent opposite exposure inheriting relief; V1 validates but resets ambiguous salt candidate, preserves remaining scores. Separate paid mild salt injury factor uses existing health settlement, no change in canonical threshold, risk, refuge, habitat, oxygen or mass. Stage-authorized stock supply is read-only and changes only nutritional pressure score; no feeding, digest, resource or diet write. Added V1/V2 migration, directional reversal, wrong-direction/no-stock checks and SQLite V2 rejection fixtures; new code not yet executed. 018/019 I for limited paid injury feedback, not full biological acclimation or verified integration; 042 I for controlled vital-index cost, not physical energy budget; 031 I for read-only stock exposure; 038 P for existing diet constraint. No change 051–080, independent scientific review, native ownership or evolution activation. All flags remain off by default. 001–050 68%, overall 52.5%.

Batch 07 (001–050 only): actual 5474ebd focused ADAPTATION PASS in reference, ARM64 and x86_64 (46846445272, 46846445313), including directional controlled injury factors, exact V2, V1 migration, nutrition exposure and formation costs; Python 345 tests 344 passed/1 skipped (46846445327), actual SQLite V2 invalid-direction rejection. All three 200-resident cognition focused steps passed; broad regional/native lifecycle still fails. 031/042 V for focused exposure/cost verification only. Add optional default-off feeding adaptation at the existing natural ecology stock feeding transaction. The plan redistributes at most 20% of equal demand based on prior nutrition pressure, age capacity and current legal stock encounter rates; unchanged total request, no new diet, no new prey or food mass, no assimilation coefficient changes, no RNG. Canonical stage-authorized options, natural/free or fantasy, healthy/nonurgent resident, existing stock/digest/waste and vital writers; energy cost limited to successful shifted intake. 024/037/038 I for this narrow implemented stock-allocation behavior and constraints; 032/033/040 P (no novel diet, complete assimilation or sustained mass certification). Actual single resident stock/debit/digest/waste/energy/six-pool test authored on all existing backends, not yet executed. New feature flag NEONOCEAN_ADAPTATION_FEEDING requires experiment and cost, all default off. 034/036 remain open; 020,030,050 require real longer runtime tests. 051–080 unchanged. 001–050 75%, overall 56.875% engineering index, not release acceptance.

Batch 08 (001–050 only): at 018902f, all three ADAPTATION focused steps and all three 200-resident cognition smoke steps success (46847847780/46847847689); raw reference and x86_64 feeding receipts identical taken 0.451785714285714, cost 0.000821428571428556, six-pool residual 0, passed=true. ARM64 focused success, raw log fetch unavailable. Python 345 tests 344 pass/1 skipped (46847847880). 024/037/038 V for focused actual stock-allocation, cost and legal diet constraints; 040 remains P pending sustained integration. Add default-off ALLOCATION flag (requires experiment+cost), existing stock feed only bounded 0–5% relative assimilation enhancement paid from energy and actual ingested mass, remaining mass directed to existing waste settlement; no changes to native digest ABI, species definition or mass budget. Positive net digest nutrition only may shift at most 10% to game energy credit when reserves are low but survival needs met; no new mass or claim of physical energy conservation. Default-off SOCIAL flag adds only bounded read-only penalty to existing eligible explore/peer-play candidate utility based on pressure and remembered danger; no new search, candidate, forced group, parent guidance alteration or additional memory. New actual feed mass/energy/six-pool and controlled credit/social fence tests authored, pending execution; reserve life-step effect and actual social motion A/B still pending. 026 P; 032/034/036 I for implemented narrow model only. All 50 tasks now started, independent science and sustained live 020/030/040/050 gates outstanding; 051–080 unchanged. Overall 60.62499999999999%, first 50 81%.

Batch 09 (001–050 only): 0d0e6b1 all three focused ADAPTATION steps success (46848695074/46848695146). Identical real stock-feed receipts all backends: taken 0.766304347826087, additional retained mass 0.0143682065217388, six-pool residual 4.54747350886464e-13, passed=true; 034 V for focused assimilation. Reserve-credit and social utility tests pass only at factor/proposal level; life-step/real movement evidence remains pending. Python 345 tests 344 pass/1 skipped (46848695196). Add bounded acute and compound pressure profile and recovery gate based on current viability and danger, using existing V2 pressure score; no new injury, healing, tolerance or schema. Canonical policy/spec fence on discretionary motion, reject non-stage-authorized options before stock debit. Controlled matched-seed water-phase A/B fixture uses actual resident, existing health history, water update, resource/vital/graph gates; 3600 seconds mild exposure, one acute salt shock, 21600 seconds recovery. Opening adaptation score warmed through owner observations, not live full-life simulation; no claim of full motion, multiday ecology, physical Pi or real science certification. Test authored not executed yet. 043/044/045/047 I narrow implemented recovery/pressure/source logic, 020/040/050 remain P. 051–080 unchanged. Broad regional/native lifecycle failures remain. Overall 63.125%, first 50 85%.

Batch 10 (001–050 only): 94798f4 all three focused adaptation steps passed (46850686774/46850686629). Identical controlled water A/B: 3600s mild salt, damage 10.8 vs 10.26, 360 applied vs zero, maintenance energy 0.18, identical acute injury 0.09; after 21600s recovery pressure 0, six pool residual 0. 018/043/044/045/047 V for focused salt/pressure/recovery/cause gates, not full-life certification. Python 344 pass/1 skip (46850686682); broader regional and native lifecycle still fail. Implement acute hunger accumulation and gated nutritional recovery (known authorized supply >=0.75, satiety >=70, viable recovery window); cap discretionary cruise by age capacity; clear adaptation owner even on view-mode early-return tick. New matched actual 120-tick motion A/B and one canonical digest/life reserve step A/B plus nutrition window fixtures authored, pending execution; no fabricated receipts or physical energy assertion. 035/039/046 I for narrow model, 020/030/040/050 remain P pending broader real motion, sustained combined ecology and independent validation. No 051–080 change. Overall 65%, first 50 88%.

Batch 11 (001–050 only): a4a266c focused PASS on reference/ARM64/x86_64 (46853229712/46853229645), actual 120 committed cruise ticks distance 260.461005806923 vs 245.731343746185, both six pool residual zero; canonical one life step reserve credit 0.011375, energy delta -0.04 vs -0.028625, satiety delta 0.2275 vs 0.216125, combined vital-index yield equal, zero residual. Nutrition recovery controlled checks passed; 35/36/39 V narrow focused evidence, 46 V existing age capacity and bounded factor tests (not longitudinal stage change). 25 I for pressure-dependent activity intensity, not validated circadian rhythm. Add existing candidate/retained optional exploration and peer-play risk veto for canonical pilot and high learned avoidance, no new candidates/scan or forced social ability (pilot profiles do not currently allow reciprocal peer play; 026 P). Paid actual moving cruise regulation uses Vitals gateway after integration, only when both existing motion+cost flags enabled, no stalled/wrap/urgent charge, no new persistent data. Existing motion test now checks cost over actual four seconds; added controlled veto/fence and real refuge/view tick tests, not run yet. 23/27/29 I narrow implementation, 30/40/50 P for longer combined motion/eco acceptance, 20/48 P broader physiology/lifecycle. Python 344 pass/1 skip (46853229805), native death/birth and regional failures persist. 051–080 unchanged; independent science and Pi unverified. Overall 67.5%, first 50 92%.

Batch 12 (001–050): 7ece104 focused ADAPTATION and isolated 200-resident cognition steps passed on reference, ARM64 and x86_64 (46855609091/46855608851); full jobs still in progress when checked, raw numeric logs not yet available. Python 344 pass/1 skip (46855608866), regional failure. 027/029 V for focused committed cruise costs and refuge/budget fences; not full real-world certification. USER DEFAULT-ON POLICY: all seven ADAPTATION controls now ON when environment is unset, explicit 0 opt-out; cost dependencies, strict policy, natural/pet/view boundaries, canonical three pilot IDs, existing survival and resource fences preserved. Snapshot emits only in enabled natural/environment-active runtime, validates incoming data then discards out-of-mode owners. Repository AGENTS.md records persistent user development preference. No arbitrary enablement of unrelated incompatible/debug/benchmark flags or unimplemented evolution. Added unconfigured default flag/dependency test and actual 900 committed ticks, three pilot species, resource/graph and cognition budget checks, exact adaptation wire restore; no prior score or mass seeded. Existing A/B fixture suite uses explicit baseline flags so default change cannot silently change comparison. New default-on combined smoke not executed at commit; 020/030/040/050 remain P, 026 actual supported social behavior still incomplete, 033 diet switching and 048 life transactions still incomplete, 010 independent scientific review absent. 051–080 unchanged. Weighted development index 92% for first 50, 67.5% overall. Default-on activation itself is not a task promotion or release certification.

Batch 13 (001–050): e7d309f ADAPTATION focused steps PASS on reference and both Native arches (46856239854/46856240040); reference unconfigured default-on runtime 900 ticks, all three owners, life clock 30, ecology clock 29.8, residual 4.54747350886464e-13 and exact wire restore. Native raw combined receipts unavailable at observation, step success confirmed. Python 344 pass/1 skip (46856239896); regional full regression remains red and Native full lifecycle outstanding. Extend default-on actual combined fixture to 18000 ticks/600 simulated seconds, checks every 300 ticks, clocks and identity gates; authored actual paid mild hypoxia water A/B with real oxygen ledger and unbuffered acute shock; no full-day or actual physical oxygen claim. Reserve maximum planned feeding cost while assimilation is settling, to prevent separate individually legal debits crossing shared survival floor. Add stage-specific stale adult/duplicate diet rejection checks. Purge adaptation state after successful death transaction (including capture), never on refused transaction. No changes to native death transaction itself; broad birth/death blocker remains. All seven defaults stay ON. New tests not yet run. 020/026/030/033/040/048/050 remain P; independent scientific review 010 remains P. No unsupported promotion: first 50 92%, overall 67.5%. 100% engineering or full acceptance cannot be claimed until remaining evidence exists.

Batch 14 (001–050): a130764 focused ADAPTATION PASS on reference/ARM64/x86_64 (46857094252/46857093470); all three default-on 18000 ticks/600 s, 60 periodic gates, exact restore, max residual 3.63797880709171e-12. Identical real hypoxia water A/B damage 13.5675791227783 vs 12.8859110590466, 360 feedback receipts, acute injury 0.150187719785507 both, zero residual; juvenile/duplicate/stale stock fences passed. 019/020 V for controlled actual salinity/hypoxia backend parity; 030/040 V for stated 10-minute controlled combined runtime and resource acceptance, not physical Pi, multiday or full ecology; 033 V for canonical stage-authorized diet switch constraints. Python 344 pass/1 skip (46857093556). Full Native life and regional regressions remain failed. Identified invalid historical life fixture isolation: direct truncation of creatures after setup retained native members/vitals/resource state. Replace with empty setup plus normal registration, canonical vital writes, preserve existing assertions; this addresses a concrete fixture defect, not a proven production fix. Add actual severe salt injury to death transaction, memorial cause, adaptation removal and six-pool gate across all backends; new tests pending. 010 independent science, 026 actual social integration, 048 extreme death, 050 longer pressure recovery remain P. All seven default-on unchanged; 051–080 unchanged. First 50 96%, overall 70%. No full release certification.
