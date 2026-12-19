#!/usr/bin/env python3
"""Generate an image from a text prompt with Cloudflare Workers AI and save it.

The Workers Free plan includes a free daily allowance and cannot be billed, so
it never costs anything.

Usage:
    export CLOUDFLARE_ACCOUNT_ID=your-account-id CLOUDFLARE_API_TOKEN=your-token
    python generate_image.py "a watercolor fox reading a book" -o fox.png

Only the Python standard library is used, so there is nothing to install.

The token is read from CLOUDFLARE_API_TOKEN and sent as a Bearer token. If it is
not set, the request is sent without it, which only works when a proxy in front
of the API adds the header.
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

CF_API_BASE = "https://api.cloudflare.com/client/v4"
CF_DEFAULT_MODEL = os.environ.get("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")


class ImageGenError(RuntimeError):
    """Raised when the API returns an error or no image, or saving fails."""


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
            if reply.get("errors"):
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
                    timeout: float = 120, steps: int | None = None) -> tuple[bytes, str]:
    """Run a Workers AI text-to-image model and return (image_bytes, mime_type).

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
        return raw, ctype.split(";")[0]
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
    return data, sniff_mime(data)


def output_path(out: Path, mime: str) -> Path:
    """Return out with an extension that matches the returned image format.

    Asking for fox.png and getting JPEG bytes back saves fox.jpg.
    """
    if not out.suffix or mimetypes.guess_type(out.name)[0] != mime:
        out = out.with_suffix(mimetypes.guess_extension(mime) or ".png")
    return out


def save_image(data: bytes, mime: str, out: Path) -> Path:
    """Write the image with an extension matching its format; return the path."""
    path = output_path(out, mime)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError as err:
        raise ImageGenError(f"Could not write {path}: {err.strerror or err}.") from None
    if out.suffix and path.suffix != out.suffix:
        print("Note: the file extension was changed to match the image format the API returned.",
              file=sys.stderr)
    return path


def generate(prompt: str, out: Path, model: str | None = None, api_key: str | None = None,
             account_id: str | None = None, steps: int | None = None) -> Path:
    """Generate an image for the prompt, write it, and return the saved path."""
    if not prompt.strip():
        raise ImageGenError("The prompt is empty; describe the image you want.")
    if not account_id:
        raise ImageGenError("Set CLOUDFLARE_ACCOUNT_ID (or pass --account-id).")
    data, mime = call_cloudflare(prompt, model or CF_DEFAULT_MODEL, account_id, api_key,
                                 steps=steps)
    return save_image(data, mime, out)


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
        description="Generate an image with Cloudflare Workers AI (free daily allowance).")
    parser.add_argument("prompt", help="text describing the image")
    parser.add_argument("-o", "--out", default="image.png",
                        help="output file (default: image.png)")
    parser.add_argument("-m", "--model",
                        help=f"Workers AI image model (default: {CF_DEFAULT_MODEL}, "
                             "or set $CLOUDFLARE_IMAGE_MODEL)")
    parser.add_argument("-s", "--steps", type=positive_int,
                        help="diffusion steps (FLUX.1 schnell takes 1-8, default 4). More "
                             "steps can improve quality but use more of the free allowance")
    parser.add_argument("--account-id", default=os.environ.get("CLOUDFLARE_ACCOUNT_ID"),
                        help="Cloudflare account ID (default: $CLOUDFLARE_ACCOUNT_ID)")
    args = parser.parse_args(argv)

    api_key = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not api_key:
        print("Note: CLOUDFLARE_API_TOKEN is not set; sending the request without a key.",
              file=sys.stderr)
    try:
        path = generate(args.prompt, Path(args.out), args.model, api_key, args.account_id,
                        args.steps)
    except (ImageGenError, OSError) as err:  # URLError and TimeoutError are OSErrors
        print(f"Error: {err}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
