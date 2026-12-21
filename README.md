# text-to-image-cli

[![Tests](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml/badge.svg)](https://github.com/rafaelmanzanillo18-coder/text-to-image-cli/actions/workflows/tests.yml)

A small command-line tool that turns a text prompt into an image with [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) and saves it to disk.

- Uses the FLUX.1 schnell model by default.
- Free: the Workers Free plan includes a daily allowance and cannot be billed.
- Only the Python standard library is used, so there is nothing to install. Requires Python 3.9+.

## Setup

1. Copy your **Account ID** from the Cloudflare dashboard. It is shown on the account overview page and in the dashboard URL after `dash.cloudflare.com/`.
2. Create an **API token** with the *Workers AI* permission. Cloudflare's "Workers AI" token template works.
3. Set both as environment variables:

```bash
export CLOUDFLARE_ACCOUNT_ID=your-account-id
export CLOUDFLARE_API_TOKEN=your-token
```

On Windows PowerShell, use `$env:CLOUDFLARE_ACCOUNT_ID="your-account-id"` and `$env:CLOUDFLARE_API_TOKEN="your-token"` instead.

Keep the token out of scripts and repositories. The account ID is not a secret.

## Usage

```bash
python generate_image.py "a watercolor fox reading a book" -o fox.png
```

The tool prints the path of the saved file. If you leave out `-o`, it saves `image.png` in the current folder.

### Examples

```bash
# Save into a folder (it is created if missing)
python generate_image.py "a lighthouse at night, oil painting" -o art/lighthouse.png

# More steps for more detail (FLUX.1 schnell takes 1 to 8, default 4)
python generate_image.py "a detailed city map, isometric" -s 8 -o map.png

# Fewer steps for a quick draft that uses less of the free allowance
python generate_image.py "a red bicycle" -s 2 -o draft.png

# Another Workers AI image model
python generate_image.py "a mountain lake at dawn" -m @cf/some-vendor/some-model -o lake.png

# Pass the account ID on the command line instead of the environment
python generate_image.py "a cup of coffee" --account-id your-account-id
```

FLUX.1 schnell accepts prompts of up to 2,048 characters.

### Options

| Option | Description |
|---|---|
| `-o`, `--out` | Output file (default `image.png`). The extension is changed to match the format the API returns, so `fox.png` may be saved as `fox.jpg`. |
| `-m`, `--model` | Workers AI image model, or set `CLOUDFLARE_IMAGE_MODEL` (default `@cf/black-forest-labs/flux-1-schnell`) |
| `-s`, `--steps` | Diffusion steps, a whole number of 1 or more. FLUX.1 schnell takes 1 to 8, default 4. More steps can improve quality but use more of the free allowance. |
| `--account-id` | Cloudflare account ID (default `CLOUDFLARE_ACCOUNT_ID`) |

## Free daily allowance

Workers AI gives every account 10,000 neurons per day at no charge, and the count resets at 00:00 UTC. Each image uses neurons, and more steps use more. When the allowance is used up, requests fail until the next reset. Check your usage on the [Workers AI dashboard](https://dash.cloudflare.com/?to=/:account/ai/workers-ai).

To go beyond the allowance you would need Cloudflare's paid Workers plan. See [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).

## Troubleshooting

| Message | What it means |
|---|---|
| `HTTP 429: ... you have used up your daily free allocation of 10,000 neurons` | The free allowance is used up. Wait for the reset at 00:00 UTC. |
| `Set CLOUDFLARE_ACCOUNT_ID (or pass --account-id).` | No account ID was given. Set the variable or pass `--account-id`. |
| `Note: CLOUDFLARE_API_TOKEN is not set; sending the request without a key.` | The token variable is missing, so the request is likely to be refused. Set `CLOUDFLARE_API_TOKEN`. You can ignore this note only if a proxy in front of the API adds the token for you. |
| `HTTP 401` or `HTTP 403` | The token is wrong, expired, or lacks the *Workers AI* permission, or the account ID does not match the token. |
| `The prompt is empty; describe the image you want.` | The prompt was empty or only spaces. |
| `argument -s/--steps: must be a whole number of 1 or more` | `--steps` was 0, negative or not a number. |
| `Note: the file extension was changed ...` | The API returned a different image format from the extension you asked for. The file is saved with the matching extension. |

The tool exits with code `0` on success, `1` when generating or saving the image fails, and `2` for an invalid option, so you can use it in scripts.

## Tests

The tests run offline; every HTTP call is mocked.

```bash
python -m unittest -v
```

They also run automatically on every push and pull request through GitHub Actions, on Python 3.9, 3.11 and 3.13.

## Project notes

The history, design decisions, tests, mistakes and lessons learned are in [docs/PROJECT_NOTES.md](docs/PROJECT_NOTES.md), with a system diagram of how the tool works.
