import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path
from deployment.boot_guard import check_script, BOOT_PARSE_FAILURE

class BootGuardTests(unittest.TestCase):
    @patch("deployment.boot_guard.subprocess.run")
    def test_success(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "Godot 4.3")
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 0)
        self.assertIn("--check-only", run.call_args.args[0])

    @patch("deployment.boot_guard.subprocess.run")
    def test_parse_error_even_when_exit_zero(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, 'SCRIPT ERROR: Parse Error: Cannot infer the type of "next"')
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), BOOT_PARSE_FAILURE)

    @patch("deployment.boot_guard.subprocess.run")
    def test_transient_failure_not_permanent(self, run):
        run.side_effect = subprocess.TimeoutExpired("godot", 60)
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)
        run.side_effect = FileNotFoundError()
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)

    @patch("deployment.boot_guard.subprocess.run")
    def test_other_nonzero_exit(self, run):
        run.return_value = subprocess.CompletedProcess([], -11, "")
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)

    def test_loaded_scripts_have_no_ambiguous_next_inference(self):
        root=Path(__file__).resolve().parents[1]/"godot"
        for path in root.rglob("*.gd"):
            text=path.read_text(encoding="utf-8")
            self.assertNotRegex(text,r"\bvar\s+next\s*:=",str(path))

    def test_species_definitions_use_shared_read_only_pool(self):
        source=(Path(__file__).resolve().parents[1]/"godot/core/ocean_simulation.gd").read_text(encoding="utf-8")
        catalog=(Path(__file__).resolve().parents[1]/"godot/core/bundled_species_catalog.gd").read_text(encoding="utf-8")
        self.assertIn("var species_spec_pool: Dictionary",source)
        self.assertIn("BundledCatalog.canonical(spec)",source)
        self.assertIn("static var _definition_pool:Dictionary={}",catalog)
        self.assertIn("candidate.erase(\"count\")",catalog)
        self.assertIn("freeze(candidate)",catalog)
        self.assertIn("bundled_region_specs=shared",source)
        self.assertIn("canonicalize_runtime_species",source)
        self.assertIn('profile_key:String=sid+"@"',source)
        self.assertIn("var founder_counts: Dictionary",source)
        self.assertIn('"founder_count": founder_count',source)
        self.assertIn('c.get("founder_count",c.spec.get("count",2))', (Path(__file__).resolve().parents[1]/"godot/core/life_engine.gd").read_text(encoding="utf-8"))

    def test_scale_profile_is_bound_at_world_epoch(self):
        source=(Path(__file__).resolve().parents[1]/"godot/core/ocean_simulation.gd").read_text(encoding="utf-8")
        contract=(Path(__file__).resolve().parents[1]/"godot/core/capacity_contract.gd").read_text(encoding="utf-8")
        native=(Path(__file__).resolve().parents[1]/"native/capacity_limits.h").read_text(encoding="utf-8")
        native_kernel=(Path(__file__).resolve().parents[1]/"native/neon_motion.cpp").read_text(encoding="utf-8")
        native_bridge=(Path(__file__).resolve().parents[1]/"godot/core/native_motion.gd").read_text(encoding="utf-8")
        bootstrap=(Path(__file__).resolve().parents[1]/"godot/core/world_bootstrap.gd").read_text(encoding="utf-8")
        snapshot=(Path(__file__).resolve().parents[1]/"godot/core/world_snapshot.gd").read_text(encoding="utf-8")
        persistence=(Path(__file__).resolve().parents[1]/"godot/core/persistence.gd").read_text(encoding="utf-8")
        self.assertIn("var runtime_capacity_limit:int=Capacity.RELEASE_RESIDENTS",source)
        self.assertIn("runtime_capacity_limit=Capacity.runtime_limit()",source)
        self.assertIn('NEONOCEAN_SCALE_POPULATION',contract)
        self.assertIn('NEONOCEAN_SCALE_POPULATION',native)
        self.assertIn('sim.runtime_capacity_limit=runtime_limit',bootstrap)
        self.assertIn('Capacity.runtime_limit(int(c.worldCapacity))',bootstrap)
        self.assertIn('runtimeCapacity',bootstrap)
        self.assertIn('scale_bind_runtime_limit',native_kernel)
        self.assertIn('bound_runtime_limit',native_kernel)
        self.assertIn('bind_runtime_limit',native_bridge)
        self.assertIn('const Capacity=preload("res://core/capacity_contract.gd")',native_bridge)
        self.assertIn('native_motion.bind_runtime_limit(runtime_capacity_limit)',source)
        self.assertIn('sim.runtime_capacity_limit=candidate.runtime_capacity_limit',snapshot)
        self.assertIn('static func adopt(sim,candidate) -> bool',snapshot)
        self.assertIn('if not Snapshot.adopt(sim,candidate):',persistence)
        self.assertIn('bootstrap_capacity_profile',snapshot)
        self.assertIn('bootstrap_runtime_capacity',snapshot)
        self.assertIn('float(sim.runtime_capacity_limit)',snapshot)

    def test_native_graph_handles_are_bounded_and_invalidated(self):
        source=(Path(__file__).resolve().parents[1]/"native/neon_motion.cpp").read_text(encoding="utf-8")
        self.assertIn("graph_handle_limit=16384",source)
        self.assertIn("graph_collect_handles",source)
        self.assertIn("graph_resolve",source)
        self.assertIn('"fallbackVisitedLimit"',source)
        self.assertIn("graph_handles.clear();",source)
        self.assertIn("!graph_resolve(domain,container,canonical)",source)

    def test_native_graph_consistency_comparison_is_bounded(self):
        source=(Path(__file__).resolve().parents[1]/"native/neon_motion.cpp").read_text(encoding="utf-8")
        self.assertIn("graph_equal_bounded",source)
        self.assertIn(">262144||depth>32",source)
        self.assertIn("!graph_equal_bounded(graph_roots[k],graph_views[k]",source)
        self.assertIn("graph_array_find_bounded",source)
        self.assertIn("graph_shape_bounded",source)
        self.assertIn("if(!graph_shape_bounded(roots))return -1;",source)
        self.assertIn("if(!graph_bind(roots,world_random,life_random))",source)
        self.assertNotIn("graph_roots[k]!=graph_views[k]",source)
