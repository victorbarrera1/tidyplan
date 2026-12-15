import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from tidyplan.models import (
    BuiltinModel,
    ModelError,
    OllamaModel,
    OpenAIModel,
    Sample,
    extract_json,
    get_model,
)


def sample(name):
    return Sample(name, 2048, 3.0)


class BuiltinTests(unittest.TestCase):
    def test_topic_rules_come_before_type_rules(self):
        rules = BuiltinModel().propose_rules([sample(n) for n in ["factura-11.pdf", "paper.pdf", "Screenshot 1.png",
                                                                  "cat.jpg", "setup.exe"]])
        names = [r.name for r in rules]
        self.assertLess(names.index("Invoices and receipts"), names.index("PDFs"))
        self.assertLess(names.index("Screenshots"), names.index("Images"))
        self.assertIn("Installers", names)
        self.assertNotIn("Audio", names)  # only categories that are present

    def test_classify_knows_types_and_admits_ignorance(self):
        guesses = BuiltinModel().classify([sample("a.flac"), sample("b.weird"), sample("Makefile")], [])
        self.assertEqual((guesses[0].dest, guesses[0].confidence), ("Audio", 0.9))
        self.assertIsNone(guesses[1].dest)
        self.assertIsNone(guesses[2].dest)


class ExtractJsonTests(unittest.TestCase):
    def test_accepts_fences_and_chatter(self):
        self.assertEqual(extract_json('Sure!\n```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(extract_json('Here: {"a": {"b": 2}} done'), {"a": {"b": 2}})

    def test_rejects_garbage(self):
        for bad in ["no json here", "{broken", "[1, 2]"]:
            with self.subTest(bad=bad), self.assertRaises(ModelError):
                extract_json(bad)


class FakeServer:
    """A tiny HTTP server that answers like Ollama or an OpenAI-compatible API."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                outer.requests.append((self.path, dict(self.headers), json.loads(self.rfile.read(length))))
                status, body = outer.answers.pop(0)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def ollama(content):
    return 200, {"message": {"role": "assistant", "content": content}}


def openai(content):
    return 200, {"choices": [{"message": {"role": "assistant", "content": content}}]}


class ChatModelTests(unittest.TestCase):
    def test_ollama_rules_are_validated(self):
        rules = {"rules": [
            {"name": "Uni", "dest": "Uni/{year}", "extensions": ["pdf"], "name_contains": ["paper"]},
            {"name": "Escape", "dest": "../../etc", "extensions": ["pdf"]},
            {"name": "Everything", "dest": "All"},
            {"name": "uni", "dest": "Dup", "extensions": ["txt"]},
            "nonsense",
        ]}
        server = FakeServer([ollama(json.dumps(rules))])
        try:
            got = OllamaModel("qwen2.5:3b", host=server.url).propose_rules([sample("paper.pdf")])
        finally:
            server.close()
        self.assertEqual([r.name for r in got], ["Uni"])
        path, _, body = server.requests[0]
        self.assertEqual(path, "/api/chat")
        self.assertEqual(body["model"], "qwen2.5:3b")
        self.assertIn("paper.pdf", body["messages"][0]["content"])

    def test_no_usable_rule_is_an_error(self):
        server = FakeServer([ollama('{"rules": [{"name": "x", "dest": "/abs", "extensions": ["a"]}]}')])
        try:
            with self.assertRaisesRegex(ModelError, "usable"):
                OllamaModel("m", host=server.url).propose_rules([sample("a.a")])
        finally:
            server.close()

    def test_openai_classify_batches_and_checks_answers(self):
        first = {"files": [
            {"name": "a.pdf", "folder": "Documents/Uni", "confidence": 0.95, "reason": "lecture notes"},
            {"name": "b.bin", "folder": None, "confidence": 0.2},
        ]}
        second = {"files": [{"name": "c.txt", "folder": "C:/Windows", "confidence": 0.99}]}
        server = FakeServer([openai(json.dumps(first)), openai(json.dumps(second))])
        try:
            model = OpenAIModel("gpt-test", base_url=server.url, api_key="sk-test")
            model.batch = 2
            got = model.classify([sample("a.pdf"), sample("b.bin"), sample("c.txt"), sample("d.md")], ["Documents"])
        finally:
            server.close()
        self.assertEqual(len(server.requests), 2)
        self.assertEqual(server.requests[0][0], "/chat/completions")
        self.assertEqual(server.requests[0][1]["Authorization"], "Bearer sk-test")
        self.assertEqual((got[0].dest, got[0].confidence), ("Documents/Uni", 0.95))
        self.assertIsNone(got[1].dest)
        self.assertIsNone(got[2].dest)
        self.assertIn("unsafe", got[2].reason)
        self.assertIn("skipped", got[3].reason)

    def test_http_errors_are_explained(self):
        server = FakeServer([(401, {"error": "bad key"})])
        try:
            with self.assertRaisesRegex(ModelError, "HTTP 401"):
                OpenAIModel("m", base_url=server.url).chat("hi")
        finally:
            server.close()

    def test_unreachable_server(self):
        with self.assertRaisesRegex(ModelError, "could not reach"):
            OllamaModel("m", host="http://127.0.0.1:9", timeout=2).chat("hi")


class GetModelTests(unittest.TestCase):
    def test_specs(self):
        self.assertEqual(get_model(None).name, "builtin")
        self.assertEqual(get_model("ollama:llama3.2:3b").name, "ollama:llama3.2:3b")
        self.assertEqual(get_model("openai:gpt-x").name, "openai:gpt-x")
        with mock.patch.dict(os.environ, {"TIDYPLAN_MODEL": "ollama:qwen"}):
            self.assertEqual(get_model(None).name, "ollama:qwen")
        with self.assertRaises(ModelError):
            get_model("claude")

    def test_ollama_host_without_scheme(self):
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "0.0.0.0:11434"}):
            self.assertEqual(OllamaModel("m").host, "http://0.0.0.0:11434")


if __name__ == "__main__":
    unittest.main()
