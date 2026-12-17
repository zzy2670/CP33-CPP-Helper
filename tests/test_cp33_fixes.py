"""CP33 regression coverage. All HTTP, sessions and purchasing are mocked."""
import contextlib
import importlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch

from utils.ticket import check
from utils.sale_time import BEIJING, parse_beijing_sale_time, sale_timestamp_seconds

resale = importlib.import_module("webui.workers.resale_worker")
presale = importlib.import_module("webui.workers.presale_worker")
ROOT = Path(__file__).resolve().parents[1]
TEMP_ROOT = Path("I:/CP33_Ticket") if Path("I:/CP33_Ticket").exists() else ROOT
LIMIT_BODY = {"isSuccess": False, "errorCode": -99999,
              "message": "通道拥挤，请稍后再试"}


class Finished(BaseException):
    """Leave infinite polling without being swallowed by except Exception."""


def response(code, body):
    result = Mock(status_code=code)
    result.json.return_value = body
    result.raise_for_status.side_effect = AssertionError("must classify before raise_for_status") if code >= 400 else None
    return result


class RateLimitTests(unittest.TestCase):
    def test_real_403_and_429_are_nonblocking(self):
        with patch.object(check.time, "sleep") as sleep:
            for code, body in [(403, LIMIT_BODY), (429, {}), (403, None)]:
                with self.subTest(code=code, body=body):
                    limited, message = check.is_rate_limited(response(code, body), body)
                    self.assertTrue(limited)
                    self.assertTrue(message)
                    self.assertTrue(check.check_ip_blocked(response(code, body), body))
            sleep.assert_not_called()

    def test_message_detection_and_normal_response(self):
        for message in ["通道拥挤", "请求频繁", "稍后再试", "风控", "ACL", "CUSTOM"]:
            self.assertTrue(check.is_rate_limited(response(200, {}), {"message": message})[0])
        self.assertEqual(check.is_rate_limited(response(200, {}), {"ticketTypeList": []}), (False, ""))

    def test_ticket_list_sentinel_including_non_json(self):
        for code, invalid_json in [(403, False), (429, False), (403, True)]:
            with self.subTest(code=code, invalid_json=invalid_json):
                reply = response(code, LIMIT_BODY)
                if invalid_json:
                    reply.json.side_effect = ValueError("HTML gateway response")
                session = Mock()
                session.get.return_value = reply
                with patch.object(check.time, "sleep") as sleep, patch.object(check, "wait_if_ip_blocked") as legacy:
                    result = check.get_ticket_type_list(session, "event-test", 0.1)
                self.assertTrue(result["_rate_limited"])
                self.assertEqual(result["status_code"], code)
                self.assertNotIn("ticketTypeList", result)
                self.assertTrue(result["message"])
                legacy.assert_not_called()
                reply.raise_for_status.assert_not_called()
                self.assertEqual(sleep.call_count, 1, "only the ordinary request pacing delay is allowed")

    def test_normal_ticket_list_preserved(self):
        body = {"ticketTypeList": [{"id": "ticket-test", "remainderNum": 0}]}
        session = Mock()
        session.cookies = {}
        session.get.return_value = response(200, body)
        with patch.object(check.time, "sleep"):
            self.assertEqual(check.get_ticket_type_list(session, "event-test", 0.1), body)


class WorkerTests(unittest.TestCase):
    def run_resale(self, replies, jitter=0):
        with tempfile.TemporaryDirectory(prefix="cp33-test-", dir=TEMP_ROOT) as directory:
            folder = Path(directory)
            env = folder / "mock-env.json"
            env.write_text("{}", encoding="utf-8")
            notifier = Mock(enabled=False)
            config = {"env_file": str(env), "event_id": "event-test", "ticket_id": "ticket-test",
                      "refresh_delay": 0.5, "proxy_type": "none"}
            waits = []
            poll_index = [0]
            def poll(*args, **kwargs):
                index = poll_index[0]
                if index == len(replies):
                    raise Finished()
                poll_index[0] += 1
                return replies[index]
            def sleep(seconds):
                waits.append((poll_index[0], seconds))
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(resale, "__file__", str(folder / "webui/workers/resale_worker.py")))
                stack.enter_context(patch.object(resale, "env_to_request_session", return_value=Mock()))
                stack.enter_context(patch.object(resale, "create_notifier_from_config", return_value=notifier))
                stack.enter_context(patch("utils.config.get_current_proxy_config", return_value={"type": "none"}))
                stack.enter_context(patch.object(resale, "get_ticket_type_list", side_effect=poll))
                stack.enter_context(patch.object(resale, "submit_ticket_order_with_details", side_effect=AssertionError("no stock")))
                stack.enter_context(patch.object(resale.random, "uniform", return_value=jitter))
                stack.enter_context(patch.object(resale.time, "sleep", side_effect=sleep))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                with self.assertRaises(Finished):
                    resale.resale_worker(config, "offline")
            logs = (folder / "webui/logs/resale_offline.log").read_text(encoding="utf-8")
            return waits, logs

    @staticmethod
    def limited(code=403):
        return {"_rate_limited": True, "status_code": code, "message": LIMIT_BODY["message"]}

    def test_backoff_cap_recovery_and_counter_reset(self):
        normal = {"ticketTypeList": [{"id": "ticket-test", "remainderNum": 0}]}
        replies = [self.limited(), self.limited(429), self.limited(), self.limited(),
                   self.limited(), self.limited(), normal, self.limited(), normal]
        waits, logs = self.run_resale(replies)
        for index, expected in [(1, 15), (2, 30), (3, 60), (4, 120), (5, 180), (6, 180), (8, 15)]:
            chunks = [seconds for poll, seconds in waits if poll == index]
            self.assertAlmostEqual(sum(chunks), expected)
            self.assertTrue(all(0 < seconds <= 1 for seconds in chunks))
        self.assertEqual(logs.count("[限流退避]"), 7)
        self.assertEqual(logs.count("[限流恢复]"), 2)
        self.assertIn("HTTP 429", logs)
        self.assertIn("连续第 6 次", logs)
        self.assertIn("[频率提示]", logs)
        self.assertIn("继续检测余票", logs)

    def test_backoff_jitter_is_added(self):
        waits, logs = self.run_resale([self.limited()], jitter=2.5)
        self.assertAlmostEqual(sum(seconds for _, seconds in waits), 17.5)
        self.assertTrue(all(seconds <= 1 for _, seconds in waits))
        self.assertIn("17.5s", logs)

    def test_wrapped_success_recovers_but_failed_envelope_does_not(self):
        normal = {"ticketTypeList": []}
        replies = [self.limited(), {"isSuccess": False, "ticketTypeList": []},
                   {"isSuccess": True, "result": normal}]
        waits, logs = self.run_resale(replies)
        self.assertAlmostEqual(sum(seconds for poll, seconds in waits if poll == 2), 3)
        self.assertEqual(logs.count("[限流恢复]"), 1)
        self.assertIn("[检测警告]", logs)

    def test_none_responses_have_bounded_backoff_and_visible_warning(self):
        waits, logs = self.run_resale([None] * 11)
        for index in range(1, 12):
            self.assertAlmostEqual(sum(seconds for poll, seconds in waits if poll == index), min(30, 3 * index))
        self.assertRegex(logs, "(?i)(异常|失败|警告|无效|为空|未获得|未返回)")
        self.assertGreaterEqual(len(re.findall("(?:3[.]0|30[.]0|3秒|30秒|3s|30s)", logs)), 1)

    def test_chunk_sleep_interrupts_at_first_signal(self):
        with patch.object(resale.time, "sleep", side_effect=KeyboardInterrupt) as sleep:
            with self.assertRaises(KeyboardInterrupt):
                resale.sleep_in_chunks(180)
        sleep.assert_called_once_with(1.0)


class PresaleTests(unittest.TestCase):
    def test_beijing_epoch_independent_of_host(self):
        from datetime import datetime
        expected = 1797505200000
        beijing_wall_time = datetime.fromtimestamp(expected / 1000, BEIJING).strftime("%Y-%m-%d %H:%M:%S")
        self.assertEqual(beijing_wall_time, "2026-12-17 19:00:00")
        self.assertEqual(parse_beijing_sale_time(beijing_wall_time), expected / 1000)
        self.assertEqual(sale_timestamp_seconds(expected), expected / 1000)
        for invalid in [None, True, 0, float("nan"), "not-a-date"]:
            with self.assertRaises(ValueError):
                sale_timestamp_seconds(invalid)

    def run_presale_until_wait(self, data, fallback=None):
        with tempfile.TemporaryDirectory(prefix="cp33-presale-", dir=TEMP_ROOT) as directory:
            folder = Path(directory)
            env = folder / "mock-env.json"
            env.write_text("{}", encoding="utf-8")
            config = {"env_file": str(env), "event_id": "event-test", "ticket_id": "ticket-test",
                      "sell_start_time_ms": fallback, "time_offset": 0}
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(presale, "__file__", str(folder / "webui/workers/presale_worker.py")))
                stack.enter_context(patch.object(presale, "env_to_request_session", return_value=Mock()))
                stack.enter_context(patch.object(presale, "create_notifier_from_config", return_value=Mock(enabled=False)))
                stack.enter_context(patch("utils.config.get_current_proxy_config", return_value={"type": "none"}))
                fetch = stack.enter_context(patch.object(presale, "get_ticket_info", return_value=data))
                wait = stack.enter_context(patch.object(presale, "wait_for_sale_start", side_effect=Finished))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                with self.assertRaises(Finished):
                    presale.presale_worker(config, "offline")
                return fetch.call_args, wait.call_args

    def test_event_id_lookup_selects_target_ticket(self):
        fetch, wait = self.run_presale_until_wait({"ticketTypeList": [
            {"id": "other-ticket", "sellStartTime": 1797400000000},
            {"id": "ticket-test", "sellStartTime": 1797505200000}]})
        self.assertEqual(fetch.args[1], "event-test")
        self.assertEqual(wait.args[:2], (1797505200000, 0))

    def test_event_lookup_http_parameters(self):
        session = Mock()
        session.cookies = {}
        body = {"ticketTypeList": [{"id": "ticket-test", "sellStartTime": 1797505200000}]}
        session.get.return_value = response(200, body)
        with patch.object(check.time, "sleep"):
            self.assertEqual(presale.get_ticket_info(session, "event-test", Mock()), body)
        self.assertEqual(session.get.call_args.kwargs["params"], {"eventMainId": "event-test"})
        self.assertNotIn("{", session.get.call_args.args[0])

    def test_no_match_does_not_use_envelope_sale_time(self):
        _, wait = self.run_presale_until_wait({"sellStartTime": 1797400000000,
            "ticketTypeList": [{"id": "other-ticket", "sellStartTime": 1797400000000}]},
            fallback=1797505200000)
        self.assertEqual(wait.args[0], 1797505200000)

    def test_no_match_without_fallback_is_invalid(self):
        _, wait = self.run_presale_until_wait({"sellStartTime": 1797400000000,
            "ticketTypeList": [{"id": "other-ticket", "sellStartTime": 1797400000000}]})
        with self.assertRaises(ValueError):
            sale_timestamp_seconds(wait.args[0])

    def test_optional_explicit_sale_time_survives_lookup_failure(self):
        _, wait = self.run_presale_until_wait(None, fallback=1797505200000)
        self.assertEqual(wait.args[0], 1797505200000)


class DependencyTests(unittest.TestCase):
    def test_brotli_requirement_and_import(self):
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?im)^brotli\s*>=\s*1\.1\.0\s*$")
        brotli = importlib.import_module("brotli")
        self.assertEqual(brotli.decompress(brotli.compress(b"offline-check")), b"offline-check")


class PaymentHandoffTests(unittest.TestCase):
    def test_disabled_converter_has_no_network_or_payload_output(self):
        converter = importlib.import_module("utils.payment.alipay_convert")
        fake_payload = "fake-payment-payload-for-offline-regression"
        output = io.StringIO()
        with patch("socket.socket", side_effect=AssertionError("network forbidden")), \
             patch("requests.sessions.Session.request", side_effect=AssertionError("HTTP forbidden")), \
             contextlib.redirect_stdout(output), contextlib.redirect_stderr(output), \
             self.assertLogs(converter.__name__, level="WARNING") as messages:
            self.assertIsNone(converter.AiliPay().convert_alipay_to_h5(fake_payload))
        combined = output.getvalue() + "\n".join(messages.output)
        self.assertNotIn(fake_payload, combined)
        self.assertIn("[支付提示]", combined)
        self.assertIn("CPP App", combined)

    def test_disabled_converter_does_not_inspect_payload(self):
        converter = importlib.import_module("utils.payment.alipay_convert")
        class OpaquePayload:
            def __str__(self):
                raise AssertionError("payload must never be rendered")
            def __repr__(self):
                raise AssertionError("payload must never be rendered")
        with self.assertLogs(converter.__name__, level="WARNING"):
            self.assertIsNone(converter.AiliPay().convert_alipay_to_h5(OpaquePayload()))


if __name__ == "__main__":
    unittest.main()
