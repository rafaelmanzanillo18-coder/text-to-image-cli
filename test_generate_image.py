"""Offline tests for generate_image.py; the HTTP call is mocked."""

import base64
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import generate_image

PNG = b"\x89PNG\r\n\x1a\nfake"
JPEG = b"\xff\xd8\xff\xe0fake"


def cf_reply(data=JPEG):
    return {"success": True, "result": {"image": base64.b64encode(data).decode()}}


class FakeResponse:
    def __init__(self, payload, content_type="application/json"):
        self.payload = payload
        self.headers = {"Content-Type": content_type}

    def read(self):
        if isinstance(self.payload, bytes):
            return self.payload
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class GenerateImageTests(unittest.TestCase):
    def test_cloudflare_json_reply(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(cf_reply())
        ) as urlopen, mock.patch("sys.stderr"):
            path = generate_image.generate("a cat", Path(tmp) / "cat.png", api_key="tok",
                                           account_id="acc1")
            self.assertEqual(path, Path(tmp) / "cat.jpg")
            self.assertEqual(path.read_bytes(), JPEG)
            req = urlopen.call_args[0][0]
            self.assertEqual(req.get_header("Authorization"), "Bearer tok")
            self.assertTrue(req.full_url.endswith(
                "/accounts/acc1/ai/run/@cf/black-forest-labs/flux-1-schnell"))
            self.assertEqual(json.loads(req.data), {"prompt": "a cat"})

    def test_cloudflare_raw_image_reply(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(PNG, "image/png")
        ):
            path = generate_image.generate("x", Path(tmp) / "o", account_id="a",
                                           model="@cf/some/sdxl")
            self.assertEqual(path.name, "o.png")

    def test_extension_follows_returned_format(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(cf_reply(JPEG))
        ), mock.patch("sys.stderr"):
            path = generate_image.generate("x", Path(tmp) / "fox.png", account_id="a")
            self.assertEqual(path.suffix, ".jpg")
            self.assertTrue(path.exists())

    def test_main_uses_environment(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "acc1", "CLOUDFLARE_API_TOKEN": "tok"}
        with TemporaryDirectory() as tmp, mock.patch.dict("os.environ", env), \
                mock.patch("urllib.request.urlopen",
                           return_value=FakeResponse(cf_reply())) as urlopen, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            self.assertEqual(generate_image.main(["a cat", "-o", str(Path(tmp) / "cat.png")]), 0)
            req = urlopen.call_args[0][0]
            self.assertIn("api.cloudflare.com", req.full_url)
            self.assertIn("/accounts/acc1/", req.full_url)
            self.assertEqual(req.get_header("Authorization"), "Bearer tok")
            self.assertTrue((Path(tmp) / "cat.jpg").exists())

    def test_cloudflare_sends_steps(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(cf_reply(PNG))
        ) as urlopen:
            generate_image.generate("a cat", Path(tmp) / "cat.png", account_id="acc1", steps=8)
            self.assertEqual(json.loads(urlopen.call_args[0][0].data),
                             {"prompt": "a cat", "steps": 8})

    def test_steps_must_be_positive(self):
        for bad in ("0", "-2", "four"):
            with self.subTest(bad=bad), mock.patch("sys.stderr"), \
                    self.assertRaises(SystemExit):
                generate_image.main(["x", "--steps", bad])

    def test_gemini_options_are_gone(self):
        for args in (["x", "--provider", "gemini"], ["x", "--aspect-ratio", "16:9"]):
            with self.subTest(args=args), mock.patch("sys.stderr"), \
                    self.assertRaises(SystemExit):
                generate_image.main(args)

    def test_empty_prompt_is_rejected_before_any_request(self):
        with mock.patch("urllib.request.urlopen") as urlopen, mock.patch("sys.stderr"):
            for prompt in ("", "   "):
                with self.subTest(prompt=prompt):
                    self.assertEqual(generate_image.main([prompt, "--account-id", "a"]), 1)
            urlopen.assert_not_called()

    def test_needs_account_id(self):
        with self.assertRaisesRegex(generate_image.ImageGenError, "CLOUDFLARE_ACCOUNT_ID"):
            generate_image.generate("x", Path("o.png"))

    def test_cloudflare_error_reply(self):
        payload = {"success": False, "errors": [{"message": "bad model"}]}
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)):
            with self.assertRaisesRegex(generate_image.ImageGenError, "bad model"):
                generate_image.generate("x", Path("o.png"), account_id="a")

    def test_bad_reply_and_write_failure_exit_cleanly(self):
        bad_json = FakeResponse(None)
        bad_json.read = lambda: b"<html>oops</html>"
        cases = [
            mock.patch("urllib.request.urlopen", return_value=FakeResponse(None)),
            mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError("reset")),
            mock.patch("urllib.request.urlopen", return_value=bad_json),
            mock.patch("urllib.request.urlopen", return_value=FakeResponse(
                {"success": True, "result": {"image": "not base64!!"}})),
            mock.patch("urllib.request.urlopen", return_value=FakeResponse(
                {"success": True, "result": {}})),
        ]
        for patch in cases:
            with self.subTest(patch=patch), TemporaryDirectory() as tmp, patch, \
                    mock.patch("sys.stderr"):
                self.assertEqual(generate_image.main(
                    ["x", "--account-id", "a", "-o", str(Path(tmp) / "o.png")]), 1)
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(cf_reply(PNG))
        ), mock.patch("pathlib.Path.write_bytes", side_effect=PermissionError(13, "denied")), \
                mock.patch("sys.stderr"):
            self.assertEqual(generate_image.main(
                ["x", "--account-id", "a", "-o", str(Path(tmp) / "o.png")]), 1)


if __name__ == "__main__":
    unittest.main()
