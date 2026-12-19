# text-to-image-cli

[![Tests](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml/badge.svg)](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml)

A small command-line tool that turns a text prompt into an image and saves it to disk.

It supports two providers:

| Provider | Cost | Notes |
|---|---|---|
| `cloudflare` (default) | Free daily allowance | Cloudflare Workers AI, FLUX.1 schnell by default |
| `gemini` | Paid credits | Google Gemini API (`gemini-nano-banana-2.1` by default), supports aspect ratios |

Only the Python standard library is used, so there is nothing to install. Requires Python 3.9+.

## Usage

### Cloudflare Workers AI (free, default)

1. Copy your **Account ID** from the Cloudflare dashboard.
2. Create an **API token** with the *Workers AI* permission (Cloudflare's "Workers AI" token template works).

```bash
export CLOUDFLARE_ACCOUNT_ID=your-account-id
export CLOUDFLARE_API_TOKEN=your-token
python generate_image.py "a watercolor fox reading a book" -o fox.png
```

On Windows PowerShell, set the variables with `$env:CLOUDFLARE_ACCOUNT_ID="your-account-id"` instead of `export`.

### Gemini (paid)

```bash
export GEMINI_API_KEY=your-key
python generate_image.py "a mountain lake at dawn" --provider gemini -a 16:9 -o lake.png
```

### Options

| Option | Description |
|---|---|
| `-o`, `--out` | Output file (default `image.png`). The extension is changed to match the format the API returns. |
| `-p`, `--provider` | `cloudflare` (default) or `gemini`, or set `IMAGE_PROVIDER` |
| `-m`, `--model` | Override the model, or set `CLOUDFLARE_IMAGE_MODEL` / `GEMINI_IMAGE_MODEL` |
| `-a`, `--aspect-ratio` | e.g. `1:1`, `16:9`, `9:16` (Gemini only) |
| `-s`, `--steps` | Diffusion steps (Cloudflare only). FLUX.1 schnell takes 1 to 8, default 4; more steps can improve quality but use more of the free allowance |
| `--account-id` | Cloudflare account ID (default `CLOUDFLARE_ACCOUNT_ID`) |

If a response contains several images, they are saved as `out-1.png`, `out-2.png`, and so on.

## Tests

The tests run offline; every HTTP call is mocked.

```bash
python -m unittest -v
```

They also run automatically on every push and pull request through GitHub Actions.
