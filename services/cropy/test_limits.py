"""Public Cropy limits. Uses no model, external network, secrets or real GPU."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time
import unittest
from unittest.mock import Mock, patch

from gpu import GPUBusy, GPUError
from policy import Policy, Rejected
from server import Gateway
from test_gateway import ASK, IP, PROFILE, SCHEMA, answer, tool


class PublicLimits(unittest.TestCase):
    def setUp(self):
        self.now = 100000
        self.policy = Policy(clock=lambda: self.now)
        self.addCleanup(self.policy.db.close)
        self.gpu = Mock()
        self.gpu.chat.return_value = answer("IN")
        self.gateway = Gateway(self.gpu, self.policy, PROFILE, public=True)

    def request(self, data=ASK, ip=IP, session="session", connection=None):
        return self.gateway.request(ip, data, connection, session=session)

    def rejected(self, status, *args, **kwargs):
        with self.assertRaises(Rejected) as err:
            self.request(*args, **kwargs)
        self.assertEqual(err.exception.status, status)
        return err.exception.retry

    def test_fail_closed_without_verified_session(self):
        for session in [None, "", 3, "s"*4097]:
            self.rejected(401, dict(ASK, session="forged"), session=session)
        self.rejected(400, dict(ASK, session="forged"))
        self.gpu.chat.assert_not_called()

    def test_5_per_minute_40_per_hour_per_verified_session(self):
        for i in range(8):
            for j in range(5):
                self.request()
            self.assertEqual(self.rejected(429), 60)
            self.now += 60
        self.assertEqual(self.rejected(429), 3600 - 8*60)
        self.assertEqual(self.gpu.chat.call_count, 80)
        self.request(session="classmate")
        self.now += 3600 - 8*60
        self.request()

    def test_global_limit_before_inference(self):
        for i in range(60):
            self.request(ip=f"192.0.2.{i+1}", session=f"s-{i}")
        self.assertEqual(self.rejected(429, ip="192.0.2.200"), 60)
        self.assertEqual(self.gpu.chat.call_count, 120)

    def test_ban_is_scoped_to_one_session_even_on_the_same_nat(self):
        self.gpu.chat.return_value = answer("OUT")
        for i in range(10):
            self.rejected(422)
            self.now += 15
        self.assertEqual(self.rejected(429), 3600)
        self.gpu.chat.return_value = answer("IN")
        self.assertEqual(self.request(session="classmate"), {"text": "IN"})
        self.now += 3599
        self.assertEqual(self.rejected(429), 1)
        self.assertEqual(self.gpu.chat.call_count, 13)
        self.gpu.chat.return_value = answer("OUT")
        self.now += 1
        self.rejected(422)

    def first_tool(self):
        self.gpu.chat.side_effect = [answer("IN"), tool(intent="inspect")]
        first = self.request(dict(ASK, agent=True, tools=SCHEMA))
        call = first["calls"][0]
        return dict(continuation=first["continuation"], tools=SCHEMA,
                    results=[dict(id=call["id"], name=call["name"], response={"files": []})])

    def test_session_binding_and_single_use_with_busy_retry(self):
        data = self.first_tool()
        self.rejected(409, data, ip="192.0.2.2")
        self.rejected(409, data, session="another")
        self.gpu.chat.side_effect = [GPUBusy(), answer("done")]
        with self.assertRaises(GPUBusy):
            self.request(data)
        self.rejected(400, dict(data, results=[]))
        self.rejected(409, data, session="another")
        self.assertEqual(self.request(data), {"text": "done"})
        self.rejected(409, data)
        self.assertEqual(self.gpu.chat.call_count, 4)
        messages = self.gpu.chat.call_args.args[0]["messages"]
        self.assertEqual(sum(m["role"] == "tool" for m in messages), 1)
        self.assertEqual(self.policy.db.execute("SELECT COUNT(*) FROM admissions").fetchone()[0], 1)

    def test_public_budget_allows_a_turn_just_over_three_minutes(self):
        clock = Mock(monotonic=Mock(return_value=1000))
        def infer(_):
            clock.monotonic.return_value += 65
            return next(answers)
        answers = iter([answer("IN"), tool(intent="inspect"), answer("done")])
        self.gpu.chat.side_effect = infer
        with patch("server.time", clock):
            first = self.request(dict(ASK, agent=True, tools=SCHEMA))
            call = first["calls"][0]
            reply = self.request(dict(continuation=first["continuation"], tools=SCHEMA,
                results=[dict(id=call["id"], name=call["name"], response={})]))
        self.assertEqual(reply, {"text": "done"})

    def test_timeout_cancels_in_flight_and_releases_slot(self):
        cancelled = threading.Event()
        self.gpu.cancel.side_effect = cancelled.set

        def generation(_):
            self.assertTrue(cancelled.wait(2))
            raise GPUError("transport closed")

        self.gpu.chat.side_effect = generation
        with patch("server.TASK_SECONDS", 0.1):
            self.rejected(422, dict(ASK, chat="b"*32))
        self.assertEqual(self.policy.db.execute("SELECT outcome FROM exchanges").fetchone(), ("timeout",))
        self.gpu.cancel.assert_called_once()
        self.assertFalse(self.gateway.slot.locked())
        self.gpu.chat.side_effect = None
        self.request()

    def test_budget_across_tool_steps_and_retries_excludes_tool_runtime(self):
        clock = Mock(monotonic=Mock(return_value=1000))
        def fake_gpu(_):
            clock.monotonic.return_value += 50
            return next(answers)
        answers = iter([answer("IN"), tool(intent="inspect"), answer("done")])
        self.gpu.chat.side_effect = fake_gpu
        with patch("server.time", clock):
            reply = self.request(dict(ASK, agent=True, tools=SCHEMA))
            call = reply["calls"][0]
            body = dict(continuation=reply["continuation"], tools=SCHEMA,
                        results=[dict(id=call["id"], name=call["name"], response={})])
            clock.monotonic.return_value += 200
            def busy(_):
                clock.monotonic.return_value += 70
                raise GPUBusy
            self.gpu.chat.side_effect = busy
            with self.assertRaises(GPUBusy):
                self.request(body)
            self.gpu.chat.side_effect = fake_gpu
            self.rejected(422, body)
            self.rejected(409, body)
        self.assertFalse(self.gateway.turns)

    def test_disconnect_cancels_only_while_active(self):
        disconnected = threading.Event()
        disconnected.set()
        with self.assertRaises(ConnectionAbortedError):
            self.request(connection=disconnected)
        self.gpu.chat.assert_not_called()
        self.gpu.cancel.assert_not_called()
        disconnected.clear()
        cancelled = threading.Event()
        self.gpu.cancel.side_effect = cancelled.set

        def generation(_):
            disconnected.set()
            self.assertTrue(cancelled.wait(2))
            return answer("done")

        self.gpu.chat.side_effect = generation
        with self.assertRaises(ConnectionAbortedError):
            self.request(connection=disconnected)
        self.gpu.cancel.assert_called_once()
        self.assertFalse(self.gateway.slot.locked())

    def wait_for_count(self, count):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            with self.gateway.slot.condition:
                if len(self.gateway.slot.waiting) == count:
                    return
            time.sleep(0.005)
        self.fail(f"Expected {count} queued requests")

    def test_fifo_ten_waiters_on_one_nat_and_one_request_per_session(self):
        entered, release = threading.Event(), threading.Event()
        order = []
        def generate(body):
            if not entered.is_set():
                entered.set()
                self.assertTrue(release.wait(3))
            if body["max_tokens"] != 6:
                order.append(body["messages"][-1]["content"].split()[-1])
            return answer("IN")

        self.gpu.chat.side_effect = generate
        with ThreadPoolExecutor(max_workers=11) as pool:
            tasks = [pool.submit(self.request, dict(ASK, question="Question 0"))]
            try:
                self.assertTrue(entered.wait(2))
                self.rejected(429)
                self.rejected(429, ip="192.0.2.2")
                for i in range(1, 11):
                    tasks.append(pool.submit(self.request, dict(ASK, question=f"Question {i}"),
                                             IP, f"s-{i}"))
                    self.wait_for_count(i)
                    self.assertEqual(self.gateway.position(IP, "session"), 0)
                    self.assertEqual(self.gateway.position(IP, f"s-{i}"), i)
                    self.assertEqual(self.gateway.position(IP, "s-1"), 1)
                    self.assertIsNone(self.gateway.position(IP, "not-queued"))
                    self.assertIsNone(self.gateway.position("192.0.2.99", "s-1"))
                    if i == 1:
                        self.rejected(429, session="s-1", ip="192.0.2.20")
                        self.rejected(429, session="s-1")
                self.assertEqual(self.rejected(503, ip="192.0.2.100", session="beyond"), 5)
            finally:
                release.set()
            for task in tasks:
                task.result(timeout=2)
        self.assertEqual(order, [str(i) for i in range(11)])
        self.assertFalse(self.gateway.slot.waiting)
        self.assertIsNone(self.gateway.position(IP, "session"))
        self.assertIsNone(self.gateway.position(IP, "s-10"))

    def test_positions_advance_on_cancellation_and_dispatch(self):
        slot = self.gateway.slot
        cancelled, active, release = threading.Event(), threading.Event(), threading.Event()

        def hold_second():
            with slot.hold(self.gateway.owner(IP, "second"), None):
                active.set()
                release.wait(2)

        with ThreadPoolExecutor(max_workers=2) as pool:
            with slot.hold(self.gateway.owner(IP, "first"), None):
                skipped = pool.submit(self.request, session="cancelled", connection=cancelled)
                self.wait_for_count(1)
                second = pool.submit(hold_second)
                self.wait_for_count(2)
                self.assertEqual(self.gateway.position(IP, "second"), 2)
                cancelled.set()
                with self.assertRaises(ConnectionAbortedError):
                    skipped.result(timeout=1)
                self.assertIsNone(self.gateway.position(IP, "cancelled"))
                self.assertEqual(self.gateway.position(IP, "second"), 1)
            try:
                self.assertTrue(active.wait(1))
                self.assertEqual(self.gateway.position(IP, "second"), 0)
            finally:
                release.set()
            second.result(timeout=1)
        self.assertIsNone(self.gateway.position(IP, "second"))
        self.gpu.chat.assert_not_called()
        self.gpu.cancel.assert_not_called()

    def test_queue_timeout_and_disconnect_leave_current_owner_alone(self):
        stopped = threading.Event()
        slot = self.gateway.slot
        with slot.hold(("192.0.2.3", b"owner"), None):
            with patch("server.QUEUE_SECONDS", 0.05):
                self.assertEqual(self.rejected(503), 5)
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(self.request, connection=stopped)
                self.wait_for_count(1)
                stopped.set()
                with self.assertRaises(ConnectionAbortedError):
                    future.result(timeout=1)
            self.assertTrue(slot.locked())
            self.assertFalse(slot.waiting)
        self.gpu.cancel.assert_not_called()
        self.gpu.chat.assert_not_called()
        self.assertEqual(self.policy.db.execute("SELECT COUNT(*) FROM admissions").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
