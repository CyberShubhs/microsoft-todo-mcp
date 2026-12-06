"""Offline integration checks. Nothing calls a real Microsoft account."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

import server
from auth import SignInError, Tokens
from graph import Graph, GraphError, ROOT, decode_cursor, encode_cursor, segment


class FakeTokens:
    def __init__(self):
        self.calls = []

    def access(self, rejected=None):
        self.calls.append(rejected)
        return "new" if rejected else "initial"


class ServiceTest(unittest.TestCase):
    def service(self, handler):
        token = FakeTokens()
        client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
        self.addCleanup(client.close)
        return Graph(token, client), token

    def test_default_list_and_task_creation_through_graph(self):
        seen = []
        def handler(request):
            seen.append((request.method, request.url.raw_path, request.headers["Authorization"]))
            if request.method == "GET":
                return httpx.Response(200, json={"value": [{"id": "other", "wellknownListName": "none"},
                                                           {"id": "id+=x", "wellknownListName": "defaultList"}]})
            body = json.loads(request.content)
            self.assertEqual(body["dueDateTime"], {"dateTime": "2026-12-08T00:00:00",
                                                   "timeZone": "AUS Eastern Standard Time"})
            self.assertEqual(body["reminderDateTime"]["dateTime"], "2026-12-07T22:00:00")
            self.assertEqual(body["reminderDateTime"]["timeZone"], "UTC")
            self.assertTrue(body["isReminderOn"])
            self.assertEqual(body["body"]["content"], "&lt;hello&gt;<br>Line 2")
            return httpx.Response(201, json={"id": "task-1", **body})
        graph, _ = self.service(handler)
        fields = server.TaskFields(due="2026-12-08", reminder="2026-12-08T09:00+11:00", notes="<hello>\nLine 2")
        with patch.object(server, "graph", graph):
            result = server.todo_create_task("PR paperwork", fields=fields)
        self.assertEqual(result["notes"], "<hello>\nLine 2")
        self.assertEqual(result["list_id"], "id+=x")
        self.assertEqual(seen[-1], ("POST", (ROOT + "/id%2B%3Dx/tasks").encode(), "Bearer initial"))

    def test_patch_changes_only_requested_fields(self):
        def handler(request):
            self.assertEqual(request.method, "PATCH")
            body = json.loads(request.content)
            self.assertEqual(body, {"dueDateTime": None, "recurrence": None, "isReminderOn": False})
            return httpx.Response(200, json={"id": "T", "status": "inProgress", **body})
        graph, _ = self.service(handler)
        with patch.object(server, "graph", graph):
            result = server.todo_update_task("L", "T", server.TaskPatch(due=None, recurrence=None, reminder=None))
        self.assertEqual(result["status"], "inProgress")
        self.assertIsNone(result["dueDateTime"])
        with self.assertRaises(ValueError):
            server.TaskPatch().payload()

    def test_search_pages_and_completion(self):
        def handler(request):
            if request.url.path == ROOT:
                return httpx.Response(200, json={"value": [{"id": "L", "displayName": "Personal"}]})
            if request.url.params.get("$skiptoken"):
                return httpx.Response(200, json={"value": [
                    {"id": "t3", "title": "book it", "status": "notStarted",
                     "body": {"contentType": "html", "content": "<p>Physio</p><script>hidden</script>"}},
                ]})
            return httpx.Response(200, json={"value": [
                {"id": "t1", "title": "Physio", "status": "completed"},
                {"id": "t2", "title": "OTHER", "status": "notStarted"},
            ], "@odata.nextLink": "https://graph.microsoft.com" + ROOT + "/L/tasks?$skiptoken=more"})
        graph, _ = self.service(handler)
        with patch.object(server, "graph", graph):
            result = server.todo_search_tasks("physio")
            truncated = server.todo_search_tasks("Physio", include_completed=True, limit=1)
        self.assertEqual([row["id"] for row in result["items"]], ["t3"])
        self.assertEqual(result["items"][0]["list_name"], "Personal")
        self.assertTrue(result["complete"])
        self.assertFalse(truncated["complete"])

    def test_valid_cursor_only_continues_same_collection(self):
        collection = ROOT + "/L/tasks"
        url = "https://graph.microsoft.com" + collection + "?%24skiptoken=x%2Fb"
        cursor = encode_cursor(url, collection)
        self.assertEqual(decode_cursor(cursor, collection), url)
        for wrong in ("https://example.org" + collection + "?x=y", url.replace("/L/", "/M/")):
            with self.assertRaises(GraphError):
                encode_cursor(wrong, collection)
        for wrong_id in ("..", "ab/123", "abc%2fdef", "https://example.org", "\nL"):
            with self.assertRaises(GraphError):
                segment(wrong_id)

    def test_token_refreshed_once_on_401(self):
        def handler(request):
            if request.headers["authorization"] == "Bearer initial":
                return httpx.Response(401)
            return httpx.Response(200, json={"value": []})
        graph, fake = self.service(handler)
        self.assertEqual(graph.page(ROOT), ([], None))
        self.assertEqual(fake.calls, [None, "initial"])

    def test_no_retry_on_throttling_or_write_timeout(self):
        for outcome, message in (("429", "14 seconds"), ("timeout", "before retrying")):
            with self.subTest(outcome=outcome):
                calls = []
                def handler(request):
                    calls.append(request)
                    if outcome == "429":
                        return httpx.Response(429, headers={"Retry-After": "14"})
                    raise httpx.ReadTimeout("test")
                graph, _ = self.service(handler)
                with self.assertRaisesRegex(GraphError, message):
                    graph.request("POST", ROOT, {"displayName": "example"})
                self.assertEqual(len(calls), 1)

    def test_delete_uses_exact_resource(self):
        def handler(request):
            self.assertEqual((request.method, request.url.path), ("DELETE", ROOT + "/L/tasks/T/checklistItems/S"))
            return httpx.Response(204)
        graph, _ = self.service(handler)
        with patch.object(server, "graph", graph):
            self.assertEqual(server.todo_delete_step("L", "T", "S"), {"deleted": True, "id": "S"})

    def test_dates_and_recurrence(self):
        repeat = server.Recurrence(frequency="weekly", days_of_week=["monday", "thursday"],
                                   start_date="2026-12-07", interval=2, number_of_occurrences=8)
        payload = server.TaskPatch(recurrence=repeat).payload()["recurrence"]
        self.assertEqual(payload["pattern"], {"type": "weekly", "daysOfWeek": ["monday", "thursday"],
                                               "interval": 2, "firstDayOfWeek": "monday"})
        self.assertEqual(payload["range"]["type"], "numbered")
        with self.assertRaises(ValidationError):
            server.Recurrence(frequency="weekly", start_date="2026-12-07")
        with self.assertRaisesRegex(ValueError, "daylight saving"):
            server.TaskFields(reminder="2026-10-04T02:30").payload()
        with self.assertRaises(ValidationError):
            server.TaskFields(reminder="2026-12-04")

    def test_attachment_scrubs_bytes_from_result_and_rejects_paths(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(body["contentBytes"], "aGk=")
            return httpx.Response(201, json={"id": "A", "size": 2, **body})
        graph, _ = self.service(handler)
        with patch.object(server, "graph", graph):
            self.assertEqual(server.todo_add_attachment("L", "T", "hi.txt", "aGk="),
                             {"id": "A", "size": 2, "name": "hi.txt", "contentType": "text/plain"})
            with self.assertRaises(ValueError):
                server.todo_add_attachment("L", "T", "/etc/passwd", "aGk=")


class TokenTest(unittest.TestCase):
    def test_login_and_refresh_cache_is_private(self):
        with tempfile.TemporaryDirectory() as root:
            tokens = Tokens(Path(root) / "todo")
            with tokens.locked():
                tokens.save("client", "common", {"access_token": "old", "refresh_token": "r1", "expires_in": 0})
            with patch("auth.oauth_post", return_value={"access_token": "new", "refresh_token": "r2",
                                                        "expires_in": 3600}) as oauth:
                self.assertEqual(tokens.access(), "new")
                self.assertEqual(tokens.access(), "new")
            self.assertEqual(oauth.call_count, 1)
            self.assertEqual(tokens.read()["refresh"], "r2")
            self.assertEqual(tokens.path.stat().st_mode & 0o777, 0o600)
            tokens.logout()
            with self.assertRaises(SignInError):
                tokens.access()

    def test_rejects_shared_cache(self):
        with tempfile.TemporaryDirectory() as root:
            tokens = Tokens(Path(root) / "todo")
            tokens.directory.mkdir(mode=0o755)
            with self.assertRaisesRegex(SignInError, "private"):
                tokens.access()


class ProtocolTest(unittest.TestCase):
    def test_actual_mcp_stdio_discovery_and_errors(self):
        async def run(root):
            config = StdioServerParameters(command=sys.executable,
                        args=[str(Path(server.__file__).resolve()), "serve"], env={"TODO_CONFIG_DIR": root})
            async with stdio_client(config) as streams:
                async with ClientSession(*streams) as session:
                    hello = await session.initialize()
                    self.assertEqual(hello.serverInfo.name, "Microsoft To Do")
                    tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                    self.assertEqual(len(tools), 22)
                    self.assertTrue(tools["todo_list_lists"].annotations.readOnlyHint)
                    self.assertTrue(tools["todo_delete_list"].annotations.destructiveHint)
                    self.assertFalse(tools["todo_create_task"].annotations.idempotentHint)
                    result = await session.call_tool("todo_update_task", {"list_id": "L", "task_id": "T",
                                                                          "changes": {"not_a_field": "no"}})
                    self.assertTrue(result.isError)
                    result = await session.call_tool("todo_list_lists", {})
                    self.assertTrue(result.isError)
                    self.assertIn("not connected", result.content[0].text)
        with tempfile.TemporaryDirectory() as root:
            asyncio.run(run(root))


if __name__ == "__main__":
    unittest.main()
