# text-to-image-cli

[![Tests](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml/badge.svg)](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml)

A small command-line tool that turns a text prompt into an image with [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) and saves it to disk.

It uses the FLUX.1 schnell model by default. The Workers Free plan includes a free daily allowance and cannot be billed, so it never costs anything. When the allowance is used up, requests fail until it resets at midnight UTC.

Only the Python standard library is used, so there is nothing to install. Requires Python 3.9+.

## Usage

1. Copy your **Account ID** from the Cloudflare dashboard.
2. Create an **API token** with the *Workers AI* permission (Cloudflare's "Workers AI" token template works).

```bash
export CLOUDFLARE_ACCOUNT_ID=your-account-id
export CLOUDFLARE_API_TOKEN=your-token
python generate_image.py "a watercolor fox reading a book" -o fox.png
```

On Windows PowerShell, set the variables with `$env:CLOUDFLARE_ACCOUNT_ID="your-account-id"` instead of `export`.

### Options

| Option | Description |
|---|---|
| `-o`, `--out` | Output file (default `image.png`). The extension is changed to match the format the API returns. |
| `-m`, `--model` | Workers AI image model, or set `CLOUDFLARE_IMAGE_MODEL` (default `@cf/black-forest-labs/flux-1-schnell`) |
| `-s`, `--steps` | Diffusion steps. FLUX.1 schnell takes 1 to 8, default 4; more steps can improve quality but use more of the free allowance |
| `--account-id` | Cloudflare account ID (default `CLOUDFLARE_ACCOUNT_ID`) |

## Tests

The tests run offline; every HTTP call is mocked.

```bash
python -m unittest -v
```

They also run automatically on every push and pull request through GitHub Actions.
