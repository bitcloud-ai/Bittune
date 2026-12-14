"""An accelerator wheel's CLI help can select its documented CPU platform."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from bittune_core.adapters import inspect_image_cli, sglang
from bittune_core.contracts import ContractError

class EngineCliHelpTests(unittest.TestCase):
    def test_sglang_help_fallback_reports_only_skipped_launch_options(self):
        calls = []
        def image(args, **kwargs):
            calls.append(args)
            if "python3" in args:
                return {"exit_code": 127, "stdout": "", "stderr": "python3: not found"}
            return {"exit_code": 0, "stdout": "--model-path --served-model-name --host --port "
                    "--dtype --tp-size --context-length --max-running-requests --mem-fraction-static", "stderr": ""}
        cli = inspect_image_cli("sglang", image, "selected-image")
        self.assertEqual(cli["entrypoint"], "python")
        self.assertEqual(len(calls), 2)
        for args in calls:
            self.assertNotIn("--gpus", args)
            self.assertNotIn("VLLM_TARGET_DEVICE=cpu", args)
        warnings = []
        engine = sglang.compile_engine_args({}, cli["flags"], warnings=warnings)
        self.assertNotIn("--chunked-prefill-size", engine)
        self.assertEqual(len(warnings), 1)
        self.assertIn("chunked_prefill_size=4096", warnings[0])

    def test_device_failure_is_distinct_from_a_missing_entrypoint(self):
        for reason in ("RuntimeError: Failed to infer device type", "vllm: executable file not found"):
            with self.subTest(reason=reason):
                def image(args, **kwargs):
                    return {"exit_code": 1, "stdout": "", "stderr": reason}
                with self.assertRaises(ContractError) as raised:
                    inspect_image_cli("vllm", image, "selected-image")
                error = raised.exception
                self.assertEqual(error.code, "runtime_cli_unavailable")
                self.assertEqual(error.details["exit_code"], 1)
                self.assertIn(reason, error.details["diagnostics"])
                self.assertEqual("设备" in error.message, "device type" in reason)
                if "device type" in reason:
                    self.assertIn("VLLM_TARGET_DEVICE=cpu", error.remediation)

    def test_device_independent_help_and_fallback_do_not_start_a_model(self):
        calls = []
        def image(args, **kwargs):
            calls.append(args)
            cpu = '--env' in args and args[args.index('--env') + 1] == 'VLLM_TARGET_DEVICE=cpu'
            # Older engine CLIs can lack --help=all; the fallback needs CPU too.
            success = cpu and args[-1] == '--help'
            return {'exit_code': 0 if success else 1,
                    'stdout': '--model --served-model-name --host --port' if success else '',
                    'stderr': '' if success else 'Failed to infer device type'}
        result = inspect_image_cli('vllm', image, 'selected-image@sha256:test')
        self.assertIn('--model', result['flags'])
        self.assertEqual(len(calls), 2)
        for args in calls:
            self.assertNotIn('--gpus', args)
            self.assertNotIn('-d', args)
            self.assertNotIn('-v', args)
            self.assertIn('--network=none', args)
