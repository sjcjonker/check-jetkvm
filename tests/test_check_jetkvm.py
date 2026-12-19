import importlib.machinery
import importlib.util
import json
import ssl
from urllib.error import URLError
import unittest
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("check_jetkvm", "check-jetkvm")
spec = importlib.util.spec_from_loader(loader.name, loader)
plugin = importlib.util.module_from_spec(spec)
loader.exec_module(plugin)


class Checks(unittest.TestCase):
    def test_health_mini_and_original(self):
        for obj in ({"isSetup": True, "sku": "jetkvm-mini-ethernet", "factoryResetPending": False},
                    {"isSetup": True, "sku": "jetkvm-v2"}):
            self.assertEqual(plugin.health(json.dumps(obj))[0], plugin.OK)

    def test_health_invalid_unconfigured_and_reset(self):
        for obj in ({"isSetup": False}, {"isSetup": True, "factoryResetPending": True}):
            self.assertEqual(plugin.health(json.dumps(obj))[0], plugin.CRITICAL)
        for obj in ({}, {"isSetup": "true"}, {"isSetup": True, "factoryResetPending": 0}):
            with self.assertRaises(plugin.CheckError):
                plugin.health(json.dumps(obj))

    def test_cloud_registration(self):
        for expected, body, result in (
            ("disconnected", '{"connected":false}', plugin.OK),
            ("disconnected", '{"connected":true,"online":false}', plugin.CRITICAL),
            ("connected", '{"connected":true}', plugin.OK),
            ("connected", '{"connected":false}', plugin.CRITICAL),
            ("online", '{"connected":true}', plugin.UNKNOWN),
            ("online", '{"connected":true,"online":false}', plugin.CRITICAL),
            ("online", '{"connected":true,"online":true}', plugin.OK),
        ):
            self.assertEqual(plugin.cloud(body, expected)[0], result)

    def test_cloud_invalid_and_rpc(self):
        for body in ('{"connected":0}', '{}', '{"connected":false,"online":true}'):
            with self.assertRaises(plugin.CheckError):
                plugin.cloud(body, "disconnected")
        body = '{"jsonrpc":"2.0","id":1,"result":{"connected":false,"online":false}}'
        self.assertEqual(plugin.cloud(body, "disconnected", rpc=True)[0], plugin.OK)
        with self.assertRaises(plugin.CheckError):
            plugin.cloud('{"jsonrpc":"2.0","id":1,"error":{}}', "any", rpc=True)

    def test_metrics(self):
        body = (
            'jetkvm_build_info{version="0.5.11"} 1\n'
            'process_start_time_seconds 100\n'
            'process_resident_memory_bytes 10000\n'
            'jetkvm_timesync_status 1\n'
            'jetkvm_config_last_reload_successful 1\n'
        )
        with patch.object(plugin.time, "time", return_value=200):
            result = plugin.metrics(body)
        self.assertEqual(result[0], plugin.OK)
        self.assertIn("process_uptime=100s", result[2])
        self.assertIn("rss_bytes=10000B", result[2])
        self.assertEqual(plugin.metrics("jetkvm_timesync_status 0\n")[0], plugin.WARNING)
        self.assertEqual(plugin.metrics("jetkvm_config_last_reload_successful 0\n")[0], plugin.CRITICAL)
        for body in ("<html>not metrics</html>", "go_goroutines NaN\n",
                     "go_goroutines 2\ngo_goroutines 3\n"):
            with self.assertRaises(plugin.CheckError):
                plugin.metrics(body)

    def test_plain_http_credential_rejected(self):
        parser = plugin.args_parser()
        for opts in ([], ["--allow-http", "-m", "cloud", "--token-file", "secret"]):
            with self.assertRaises(plugin.CheckError):
                plugin.validate(parser.parse_args(["-H", "http://example.test"] + opts))

    def test_legacy_ca_relaxes_only_strict_validation(self):
        ctx = ssl.create_default_context()
        ctx.verify_flags |= ssl.VERIFY_X509_STRICT
        original = ctx.verify_flags
        with patch.object(plugin.ssl, "create_default_context", return_value=ctx):
            self.assertEqual(plugin.tls_context().verify_flags, original)
            relaxed = plugin.tls_context(True)
        self.assertEqual(relaxed.verify_flags, original & ~ssl.VERIFY_X509_STRICT)
        self.assertEqual(relaxed.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(relaxed.check_hostname)

    def test_certificate_error_reports_cause(self):
        args = plugin.args_parser().parse_args(["-H", "https://example.test"])
        cert_error = ssl.SSLCertVerificationError(1, "certificate verify failed")
        cert_error.verify_code = 89
        cert_error.verify_message = "Basic Constraints of CA cert not marked critical"
        with patch.object(plugin, "build_opener") as opener:
            opener.return_value.open.side_effect = URLError(cert_error)
            with self.assertRaisesRegex(plugin.CheckError, "Basic Constraints.*--allow-legacy-ca"):
                plugin.request(args.host, "/device/status", args)

    def test_exactly_one_cloud_request(self):
        args = plugin.args_parser().parse_args(
            ["-H", "https://example.test", "-m", "cloud", "--expect-cloud", "disconnected"])
        with patch.object(plugin, "request", return_value='{"connected":false}') as request:
            self.assertEqual(plugin.run(args)[0], plugin.OK)
            request.assert_called_once()
            self.assertEqual(request.call_args.args[1], "/cloud/state")


    def test_exactly_one_authenticated_cloud_rpc(self):
        args = plugin.args_parser().parse_args([
            "-H", "https://example.test", "-m", "cloud",
            "--expect-cloud", "disconnected", "--token-file", "test-token"
        ])
        body = '{"jsonrpc":"2.0","id":1,"result":{"connected":false}}'
        with patch.object(plugin, "read_secret", return_value="example-token"), \
             patch.object(plugin, "request", return_value=body) as request:
            self.assertEqual(plugin.run(args)[0], plugin.OK)
            request.assert_called_once()
            self.assertEqual(request.call_args.args[1], "/api/rpc")
            self.assertEqual(json.loads(request.call_args.args[3])["method"], "getCloudState")
            self.assertEqual(request.call_args.args[4]["Authorization"], "Bearer example-token")


if __name__ == "__main__":
    unittest.main()
