"""Offline tests for generate_image.py; the HTTP call is mocked."""

import base64
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import generate_image

PNG = b"\x89PNG\r\n\x1a\nfake"


def reply(*parts):
    return {"candidates": [{"content": {"parts": list(parts)}}]}


def image_part(data=PNG, mime="image/png"):
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}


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
    def test_request_body(self):
        body = generate_image.build_request("a cat", "16:9")
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "a cat")
        self.assertIn("IMAGE", body["generationConfig"]["responseModalities"])
        self.assertEqual(body["generationConfig"]["imageConfig"]["aspectRatio"], "16:9")

    def test_saves_image_and_sends_key_header(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(reply({"text": "hi"}, image_part()))
        ) as urlopen:
            paths = generate_image.generate("a cat", Path(tmp) / "cat", api_key="k123",
                                            provider="gemini")
            self.assertEqual(paths, [Path(tmp) / "cat.png"])
            self.assertEqual(paths[0].read_bytes(), PNG)
            req = urlopen.call_args[0][0]
            self.assertEqual(req.get_header("X-goog-api-key"), "k123")
            self.assertIn("gemini-nano-banana-2.1:generateContent", req.full_url)

    def test_several_images_get_numbered(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(reply(image_part(), image_part()))
        ):
            paths = generate_image.generate("x", Path(tmp) / "out.png", api_key="k",
                                            provider="gemini")
            self.assertEqual([p.name for p in paths], ["out-1.png", "out-2.png"])

    def test_no_image_raises(self):
        resp = {"promptFeedback": {"blockReason": "SAFETY"}}
        with self.assertRaisesRegex(generate_image.ImageGenError, "SAFETY"):
            generate_image.extract_images(resp)

    def test_extension_follows_returned_format(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(reply(image_part(mime="image/jpeg")))
        ):
            paths = generate_image.generate("x", Path(tmp) / "fox.png", api_key="k",
                                            provider="gemini")
            self.assertEqual(paths[0].suffix, ".jpg")
            self.assertTrue(paths[0].exists())

    def test_bad_reply_and_write_failure_exit_cleanly(self):
        cases = [
            mock.patch("urllib.request.urlopen", return_value=FakeResponse(None)),
            mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError("reset")),
        ]
        bad_json = FakeResponse(None)
        bad_json.read = lambda: b"<html>oops</html>"
        cases.append(mock.patch("urllib.request.urlopen", return_value=bad_json))
        cases.append(mock.patch("urllib.request.urlopen", return_value=FakeResponse(
            reply({"inlineData": {"mimeType": "image/png", "data": "not base64!!"}}))))
        for patch in cases:
            with self.subTest(patch=patch), TemporaryDirectory() as tmp, patch, \
                    mock.patch("sys.stderr"):
                self.assertEqual(generate_image.main(["x", "-p", "gemini", "-o", str(Path(tmp) / "o.png")]), 1)
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(reply(image_part()))
        ), mock.patch("pathlib.Path.write_bytes", side_effect=PermissionError(13, "denied")), \
                mock.patch("sys.stderr"):
            self.assertEqual(generate_image.main(["x", "-p", "gemini", "-o", str(Path(tmp) / "o.png")]), 1)

    def test_cloudflare_json_reply(self):
        jpeg = b"\xff\xd8\xff\xe0fake"
        payload = {"success": True, "result": {"image": base64.b64encode(jpeg).decode()}}
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(payload)
        ) as urlopen:
            paths = generate_image.generate("a cat", Path(tmp) / "cat.png", api_key="tok",
                                          provider="cloudflare", account_id="acc1")
            self.assertEqual(paths, [Path(tmp) / "cat.jpg"])
            self.assertEqual(paths[0].read_bytes(), jpeg)
            req = urlopen.call_args[0][0]
            self.assertEqual(req.get_header("Authorization"), "Bearer tok")
            self.assertTrue(req.full_url.endswith(
                "/accounts/acc1/ai/run/@cf/black-forest-labs/flux-1-schnell"))
            self.assertEqual(json.loads(req.data), {"prompt": "a cat"})

    def test_cloudflare_raw_image_reply(self):
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(PNG, "image/png")
        ):
            paths = generate_image.generate("x", Path(tmp) / "o", provider="cloudflare",
                                          account_id="a", model="@cf/some/sdxl")
            self.assertEqual(paths[0].name, "o.png")

    def test_cloudflare_is_the_default_provider(self):
        jpeg = b"\xff\xd8\xff\xe0fake"
        payload = {"success": True, "result": {"image": base64.b64encode(jpeg).decode()}}
        env = {"CLOUDFLARE_ACCOUNT_ID": "acc1", "CLOUDFLARE_API_TOKEN": "tok"}
        with TemporaryDirectory() as tmp, mock.patch.dict("os.environ", env) as environ, \
                mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)) as urlopen, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            environ.pop("IMAGE_PROVIDER", None)
            self.assertEqual(generate_image.main(["a cat", "-o", str(Path(tmp) / "cat.png")]), 0)
            self.assertIn("api.cloudflare.com", urlopen.call_args[0][0].full_url)
            self.assertTrue((Path(tmp) / "cat.jpg").exists())

    def test_cloudflare_sends_steps(self):
        payload = {"success": True, "result": {"image": base64.b64encode(PNG).decode()}}
        with TemporaryDirectory() as tmp, mock.patch(
            "urllib.request.urlopen", return_value=FakeResponse(payload)
        ) as urlopen:
            generate_image.generate("a cat", Path(tmp) / "cat.png", provider="cloudflare",
                                    account_id="acc1", steps=8)
            self.assertEqual(json.loads(urlopen.call_args[0][0].data),
                             {"prompt": "a cat", "steps": 8})

    def test_steps_only_for_cloudflare_and_must_be_positive(self):
        with self.assertRaisesRegex(generate_image.ImageGenError, "steps"):
            generate_image.generate("x", Path("o.png"), provider="gemini", steps=4)
        for bad in ("0", "-2", "four"):
            with self.subTest(bad=bad), mock.patch("sys.stderr"), \
                    self.assertRaises(SystemExit):
                generate_image.main(["x", "--steps", bad])

    def test_empty_prompt_is_rejected_before_any_request(self):
        with mock.patch("urllib.request.urlopen") as urlopen, mock.patch("sys.stderr"):
            for prompt in ("", "   "):
                with self.subTest(prompt=prompt):
                    self.assertEqual(generate_image.main([prompt, "--account-id", "a"]), 1)
            urlopen.assert_not_called()

    def test_cloudflare_needs_account_and_no_aspect_ratio(self):
        with self.assertRaisesRegex(generate_image.ImageGenError, "CLOUDFLARE_ACCOUNT_ID"):
            generate_image.generate("x", Path("o.png"), provider="cloudflare")
        with self.assertRaisesRegex(generate_image.ImageGenError, "aspect"):
            generate_image.generate("x", Path("o.png"), provider="cloudflare",
                                  account_id="a", aspect_ratio="16:9")


if __name__ == "__main__":
    unittest.main()
