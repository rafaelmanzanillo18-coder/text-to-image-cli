#!/usr/bin/env python3
"""Generate an image from a text prompt and save it to disk.

Two providers are supported:

* cloudflare (default): Cloudflare Workers AI. The Workers Free plan includes a
  free daily allowance and cannot be billed, so it never costs anything.
* gemini: the Gemini API. Image models need paid credits.

Usage:
    export CLOUDFLARE_ACCOUNT_ID=your-account-id CLOUDFLARE_API_TOKEN=your-token
    python generate_image.py "a watercolor fox reading a book" -o fox.png

    export GEMINI_API_KEY=your-key
    python generate_image.py "a watercolor fox reading a book" --provider gemini

Only the Python standard library is used, so there is nothing to install.

Keys: Gemini reads GEMINI_API_KEY (or GOOGLE_API_KEY) and sends it in the
x-goog-api-key header; Cloudflare reads CLOUDFLARE_API_TOKEN and sends it as a
Bearer token. If the key is not set, the request is sent without it, which only
works when a proxy in front of the API adds the header.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import http.client
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-2.1")
CF_API_BASE = "https://api.cloudflare.com/client/v4"
CF_DEFAULT_MODEL = os.environ.get("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
PROVIDERS = ("cloudflare", "gemini")
DEFAULT_PROVIDER = "cloudflare"
ASPECT_RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]


class ImageGenError(RuntimeError):
    """Raised when an API returns an error or no image, or saving fails."""


GeminiError = ImageGenError  # old name, kept for compatibility


def build_request(prompt: str, aspect_ratio: str | None = None) -> dict:
    """Build the generateContent request body asking for text and image output."""
    config: dict = {"responseModalities": ["TEXT", "IMAGE"]}
    if aspect_ratio:
        config["imageConfig"] = {"aspectRatio": aspect_ratio}
    return {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config}


def post_json(url: str, body: dict, headers: dict, timeout: float = 120) -> tuple[str, bytes]:
    """POST a JSON body and return (content_type, raw_reply_bytes)."""
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")
        try:
            reply = json.loads(detail)
            if isinstance(reply.get("error"), dict):  # Gemini
                detail = reply["error"]["message"]
            elif reply.get("errors"):  # Cloudflare
                detail = "; ".join(e.get("message", str(e)) for e in reply["errors"])
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        raise ImageGenError(f"API returned HTTP {err.code}: {detail}") from None
    except http.client.HTTPException as err:
        raise ImageGenError(f"Reading the API reply failed: {err!r}") from None


def parse_json(raw: bytes) -> dict:
    """Decode a JSON object reply or raise ImageGenError."""
    try:
        reply = json.loads(raw.decode("utf-8"))
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise ImageGenError("API reply was not a JSON object.")
    return reply


def call_gemini(body: dict, model: str, api_key: str | None, timeout: float = 120) -> dict:
    """POST the body to models/{model}:generateContent and return the JSON reply."""
    headers = {"x-goog-api-key": api_key} if api_key else {}
    _, raw = post_json(f"{API_BASE}/models/{model}:generateContent", body, headers, timeout)
    return parse_json(raw)


def sniff_mime(data: bytes) -> str:
    """Guess an image MIME type from its first bytes."""
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def call_cloudflare(prompt: str, model: str, account_id: str, api_token: str | None,
                    timeout: float = 120, steps: int | None = None) -> list[tuple[bytes, str]]:
    """Run a Workers AI text-to-image model and return [(image_bytes, mime_type)].

    FLUX models reply with JSON holding a base64 image; Stable Diffusion models
    reply with the raw image bytes. Both are handled. ``steps`` is sent as the
    model's ``steps`` input (FLUX.1 schnell accepts 1 to 8, default 4).
    """
    headers = {"Authorization": f"Bearer {api_token}"} if api_token else {}
    url = f"{CF_API_BASE}/accounts/{account_id}/ai/run/{model}"
    body: dict = {"prompt": prompt}
    if steps is not None:
        body["steps"] = steps
    ctype, raw = post_json(url, body, headers, timeout)
    if ctype.startswith("image/"):
        return [(raw, ctype.split(";")[0])]
    reply = parse_json(raw)
    if not reply.get("success", True):
        errors = "; ".join(e.get("message", str(e)) for e in reply.get("errors", []))
        raise ImageGenError(f"Cloudflare returned an error: {errors or reply}")
    result = reply.get("result")
    image = result.get("image") if isinstance(result, dict) else None
    if not image:
        raise ImageGenError("No image in the Cloudflare reply.")
    try:
        data = base64.b64decode(image, validate=True)
    except (binascii.Error, ValueError):
        raise ImageGenError("Cloudflare returned image data that is not valid base64.") from None
    return [(data, sniff_mime(data))]


def extract_images(response: dict) -> tuple[list[tuple[bytes, str]], list[str]]:
    """Return ([(image_bytes, mime_type), ...], [text, ...]) from a response."""
    images, texts = [], []
    for candidate in response.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                try:
                    data = base64.b64decode(inline["data"], validate=True)
                except (binascii.Error, ValueError):
                    raise ImageGenError("Gemini API returned image data that is not valid base64.") from None
                images.append((data, mime))
            elif part.get("text"):
                texts.append(part["text"])
    if not images:
        reason = response.get("promptFeedback", {}).get("blockReason")
        if not reason and response.get("candidates"):
            reason = response["candidates"][0].get("finishReason")
        extra = f" (reason: {reason})" if reason else ""
        message = " ".join(texts).strip()
        raise ImageGenError(f"No image in the response{extra}. {message}".strip())
    return images, texts


def output_paths(out: Path, count: int, mime: str) -> list[Path]:
    """One path per image: out.png, or out-1.png, out-2.png ... for several.

    The extension always matches the image format the API returned, so asking
    for fox.png and getting JPEG bytes back saves fox.jpg.
    """
    if not out.suffix or mimetypes.guess_type(out.name)[0] != mime:
        out = out.with_suffix(mimetypes.guess_extension(mime) or ".png")
    if count == 1:
        return [out]
    return [out.with_name(f"{out.stem}-{i}{out.suffix}") for i in range(1, count + 1)]


def generate(prompt: str, out: Path, model: str | None = None,
             aspect_ratio: str | None = None, api_key: str | None = None,
             provider: str = DEFAULT_PROVIDER, account_id: str | None = None,
             steps: int | None = None) -> list[Path]:
    """Generate image(s) for the prompt, write them, and return the saved paths."""
    if not prompt.strip():
        raise ImageGenError("The prompt is empty; describe the image you want.")
    if provider == "cloudflare":
        if aspect_ratio:
            raise ImageGenError("--aspect-ratio is only supported with the gemini provider.")
        if not account_id:
            raise ImageGenError("Set CLOUDFLARE_ACCOUNT_ID (or pass --account-id) for Cloudflare.")
        images = call_cloudflare(prompt, model or CF_DEFAULT_MODEL, account_id, api_key,
                                 steps=steps)
    else:
        if steps is not None:
            raise ImageGenError("--steps is only supported with the cloudflare provider.")
        response = call_gemini(build_request(prompt, aspect_ratio), model or DEFAULT_MODEL,
                               api_key)
        images, texts = extract_images(response)
        for text in texts:
            print(text.strip(), file=sys.stderr)
    return save_images(images, out)


def save_images(images: list[tuple[bytes, str]], out: Path) -> list[Path]:
    """Write each image, with an extension matching its format; return the paths."""
    saved = []
    for (data, mime), path in zip(images, output_paths(out, len(images), images[0][1])):
        path = path.with_suffix(output_paths(path, 1, mime)[0].suffix)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError as err:
            done = f" Saved before the failure: {', '.join(map(str, saved))}." if saved else ""
            raise ImageGenError(f"Could not write {path}: {err.strerror or err}.{done}") from None
        saved.append(path)
    if out.suffix and any(p.suffix != out.suffix for p in saved):
        print("Note: the file extension was changed to match the image format the API returned.",
              file=sys.stderr)
    return saved


def positive_int(value: str) -> int:
    """argparse type for a whole number of at least 1."""
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of 1 or more, not {value!r}")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate an image with Cloudflare Workers AI (free) or the Gemini API.")
    parser.add_argument("prompt", help="text describing the image")
    parser.add_argument("-o", "--out", default="image.png",
                        help="output file (default: image.png)")
    parser.add_argument("-p", "--provider", choices=PROVIDERS,
                        default=os.environ.get("IMAGE_PROVIDER", DEFAULT_PROVIDER),
                        help="cloudflare (default, free daily allowance) or gemini (paid); "
                             "or set $IMAGE_PROVIDER")
    parser.add_argument("-m", "--model",
                        help=f"image model (default: {CF_DEFAULT_MODEL} for cloudflare, "
                             f"{DEFAULT_MODEL} for gemini)")
    parser.add_argument("-a", "--aspect-ratio", choices=ASPECT_RATIOS,
                        help="aspect ratio of the image, such as 16:9 (gemini only)")
    parser.add_argument("-s", "--steps", type=positive_int,
                        help="diffusion steps (cloudflare only; FLUX.1 schnell takes 1-8, "
                             "default 4). More steps can improve quality but use more of "
                             "the free allowance")
    parser.add_argument("--account-id", default=os.environ.get("CLOUDFLARE_ACCOUNT_ID"),
                        help="Cloudflare account ID (default: $CLOUDFLARE_ACCOUNT_ID)")
    args = parser.parse_args(argv)

    if args.provider == "cloudflare":
        key_name, api_key = "CLOUDFLARE_API_TOKEN", os.environ.get("CLOUDFLARE_API_TOKEN")
    else:
        key_name = "GEMINI_API_KEY"
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print(f"Note: {key_name} is not set; sending the request without a key.",
              file=sys.stderr)
    try:
        paths = generate(args.prompt, Path(args.out), args.model, args.aspect_ratio, api_key,
                         args.provider, args.account_id, args.steps)
    except (ImageGenError, OSError) as err:  # URLError and TimeoutError are OSErrors
        print(f"Error: {err}", file=sys.stderr)
        return 1
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
