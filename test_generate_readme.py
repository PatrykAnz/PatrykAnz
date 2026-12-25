import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from xml.etree import ElementTree

import generate_readme as g

GITHUB = {"data": {"user": {
    "repositories": {"totalCount": 5},
    "contributionsCollection": {"contributionCalendar": {"totalContributions": 1794}},
}}}


def monkeytype(rows, rank=5, count=1000):
    return {"data": {
        "personalBests": {"time": {"60": rows}},
        "allTimeLbs": {"time": {"60": {"english": {"rank": rank, "count": count}}}},
    }}


def row(wpm, language="english", punctuation=False, numbers=False):
    return {"wpm": wpm, "language": language, "punctuation": punctuation, "numbers": numbers}


def failure(code):
    return HTTPError("https://api.github.com/graphql", code, "error", {}, None)


def reply(data):
    return io.BytesIO(json.dumps(data).encode())


@patch("generate_readme.time.sleep")
@patch("generate_readme.urlopen")
class ProfileTests(unittest.TestCase):
    def test_svg_shows_each_number_next_to_its_label(self, urlopen, sleep):
        urlopen.side_effect = [reply(GITHUB), reply(monkeytype([row(90), row(124.4), row(150, "polish")]))]
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "neofetch.svg"
            g.generate_neofetch_svg(svg, github_token="token", today=date(2026, 12, 25))
            texts = [e.text for e in ElementTree.parse(svg).iter("{http://www.w3.org/2000/svg}text")]
            self.assertEqual(list(Path(directory).iterdir()), [svg])
        self.assertEqual(texts[texts.index("Repositories:") + 1], "5 public")
        self.assertEqual(texts[texts.index("Contributions:") + 1], "1,794 in the last year")
        self.assertEqual(texts[texts.index("Uptime:") + 1], "22 years")
        self.assertIn("Typing (MT: 124WPM, Top 1%) • Cycling (PB 150km in 1 day) • Gym", texts)
        request = urlopen.call_args_list[0].args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer token")
        self.assertEqual(json.loads(request.data)["variables"], {"login": "PatrykAnz"})

    def test_failures_keep_the_previous_svg(self, urlopen, sleep):
        cases = {
            "no token": ("", []),
            "expired token": ("token", [failure(401)]),
            "outage": ("token", [failure(502)] * 3),
            "graphql error": ("token", [reply({"data": {"user": None}, "errors": [{}]})]),
        }
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "neofetch.svg"
            svg.write_text("previous stats")
            for name, (token, replies) in cases.items():
                with self.subTest(name):
                    urlopen.side_effect = replies
                    with self.assertRaises((OSError, ValueError)):
                        g.generate_neofetch_svg(svg, github_token=token)
                    self.assertEqual(svg.read_text(), "previous stats")

    def test_retries_only_temporary_errors(self, urlopen, sleep):
        urlopen.side_effect = [failure(503), TimeoutError(), reply({"ok": True})]
        self.assertEqual(g.fetch_json("https://example.com"), {"ok": True})
        urlopen.reset_mock()
        urlopen.side_effect = failure(404)
        with self.assertRaises(HTTPError):
            g.fetch_json("https://example.com")
        self.assertEqual(urlopen.call_count, 1)

    def test_monkeytype_counts_only_plain_english(self, urlopen, sleep):
        for rows in ([row(150, "polish")], [row(150, punctuation=True)], [row(150, numbers=True)], []):
            with self.subTest(rows=rows):
                urlopen.side_effect = [reply(monkeytype(rows))]
                self.assertIsNone(g.get_monkeytype_stats("PatrykAnz"))
        urlopen.side_effect = [reply(monkeytype([row(100)], rank=60, count=1000))]
        self.assertEqual(g.get_monkeytype_stats("PatrykAnz"), {"wpm": 100, "top_percent": 6})

    def test_age(self, urlopen, sleep):
        born = date(2004, 1, 28)
        self.assertEqual(g.calculate_age(born, date(2027, 1, 27)), 22)
        self.assertEqual(g.calculate_age(born, date(2027, 1, 28)), 23)


if __name__ == "__main__":
    unittest.main()
