# text-to-image-cli: Project Notes

What we did, why, and what we learned. Written 2026-12-21.

- **Repository:** `rafaelmanzanillo18-coder/text-to-image-cli`
- **State on `main`:** `6ba5198`. All 11 tests pass. A real image was generated in the cloud session and on your Windows PC.

---

## 1. Goal and result

**Goal:** a free, simple command-line tool that turns a text prompt into an image file.

**What we did:**

| Done | How |
|---|---|
| Free image generation | Cloudflare Workers AI (FLUX.1 schnell), using the free daily allowance |
| One provider only | Removed Gemini, a paid API, so Cloudflare is the only option |
| Nothing to install | Python standard library only, Python 3.9 or newer |
| Safer input | Empty prompts and bad `--steps` values are stopped before any request is sent |
| Tested | 11 unit tests, run on Python 3.9, 3.11 and 3.13 in GitHub Actions |
| Documented | README covers setup, examples, the free allowance, troubleshooting and exit codes |
| Proven for real | Generated fox, lighthouse, city and cat images in the cloud session and on Windows |

---

## 2. Timeline

| # | Phase | Outcome |
|---|---|---|
| 1 | Use the Gemini skills zip for image generation? | **Cancelled.** Gemini image generation is a paid API, and you already had a free option. |
| 2 | Log in to Semgrep | **Skipped.** The cloud container has no browser for the login. The Semgrep hosts were removed and the plugin was turned off. |
| 3 | Review the repo | Found small issues: no `--steps` option, empty prompts were sent, the Gemini model was out of date |
| 4 | Fix the small issues | Added `--steps` and the empty-prompt check |
| 5 | Remove Gemini | Cloudflare became the only provider. Code, tests and README were rewritten. |
| 6 | Pull request #1 | CI failed on Python 3.9, which was fixed. Squash-merged as `bf70f1e`. |
| 7 | Live test | First try: HTTP 429 (the free allowance was used up). After the 00:00 UTC reset: success (`fox.jpg`). |
| 8 | Expand the README | Pull request #2, squash-merged as `6ba5198` |
| 9 | "No signature" experiment | Tried 2 wordings on 5 images. The signature appeared every time, so the change was **dropped**. |
| 10 | Your own test on Windows | Images and all 11 tests worked on your PC |

---

## 3. The plan we followed

1. **Read first:** review the code, tests, CI and README before changing anything.
2. **Small fixes:** fix the clear problems with small, tested changes.
3. **Simplify:** remove the paid provider so there is only one way to run the tool.
4. **Prove with CI:** open a pull request, let GitHub Actions run every Python version, and fix failures.
5. **Merge, then clean up:** squash-merge, then delete the working branch.
6. **Document:** update the README with what was actually tested, including real error messages and exit codes.
7. **Test for real:** wait for the free allowance to reset, then generate a real image.
8. **Experiment carefully:** try a change, measure it on real images, and keep it only if it works.

---

## 4. Architecture

### System diagram

GitHub draws the diagram below. The same diagram is also saved as a picture: [system-diagram.png](system-diagram.png).

```mermaid
flowchart LR
    U([You]) -->|"prompt + options"| CLI

    subgraph Local["Your computer"]
        ENV[["Environment variables<br/>CLOUDFLARE_ACCOUNT_ID<br/>CLOUDFLARE_API_TOKEN<br/>CLOUDFLARE_IMAGE_MODEL (optional)"]]
        CLI["generate_image.py<br/>main()"]
        VAL{"Check input<br/>prompt not empty?<br/>steps ≥ 1?<br/>account ID set?"}
        REQ["call_cloudflare()<br/>build JSON body,<br/>POST over HTTPS"]
        PARSE{"What came back?"}
        SAVE["save_image()<br/>fix extension<br/>(.png → .jpg)"]
        FILE[("Image file<br/>fox.jpg")]
        ERR["Error message<br/>exit code 1"]
        EXIT2["argparse error<br/>exit code 2"]
    end

    subgraph CF["Cloudflare Workers AI"]
        API["/accounts/{id}/ai/run/{model}"]
        MODEL["FLUX.1 schnell<br/>(free 10,000 neurons/day)"]
    end

    ENV --> CLI
    CLI --> VAL
    VAL -->|"bad option"| EXIT2
    VAL -->|"bad input"| ERR
    VAL -->|ok| REQ
    REQ -->|"Bearer token"| API --> MODEL
    MODEL --> API -->|reply| PARSE
    PARSE -->|"JSON with base64 image"| SAVE
    PARSE -->|"raw image bytes"| SAVE
    PARSE -->|"HTTP error / no image"| ERR
    SAVE --> FILE
    FILE -->|"prints path, exit code 0"| U
```

### How one run works

1. **`main()`** reads the options and the environment variables.
2. **`generate()`** stops an empty prompt or a missing account ID.
3. **`call_cloudflare()`** sends `{"prompt": ..., "steps": ...}` to Cloudflare.
4. Cloudflare replies in one of two shapes:
   - FLUX models send **JSON** with a base64 image, which the tool decodes.
   - Some other models send **raw image bytes**, which the tool uses as they are.
5. **`sniff_mime()`** reads the first bytes to find the real format (PNG, JPEG or WebP).
6. **`save_image()`** writes the file and changes the extension if needed (`fox.png` becomes `fox.jpg`).
7. The tool prints the saved path and exits with code 0.

### Files

| File | What it does |
|---|---|
| `generate_image.py` | The whole tool, about 195 lines |
| `test_generate_image.py` | 11 unit tests. The network is mocked, so the tests make no real calls. |
| `.github/workflows/tests.yml` | CI: Python 3.9 (Ubuntu 24.04), 3.11 and 3.13 (latest Ubuntu) |
| `README.md` | Setup, usage, options, free allowance, troubleshooting |

### Functions

| Function | Job |
|---|---|
| `main()` | Read options, run, print the path, return an exit code |
| `generate()` | Check the input, then call the API, then save |
| `call_cloudflare()` | Build the request and handle both reply shapes |
| `post_json()` | Send the HTTP request and turn HTTP errors into clear messages |
| `parse_json()` | Make sure the reply is a JSON object |
| `sniff_mime()` | Find the image format from its first bytes |
| `output_path()` / `save_image()` | Choose the right extension and write the file |
| `positive_int()` | Check `--steps` |
| `ImageGenError` | One error type for every expected failure |

### Exit codes

| Code | Meaning |
|---|---|
| `0` | The image was saved |
| `1` | Generating or saving failed (API error, no image, file couldn't be written, network) |
| `2` | Invalid option, such as `--steps 0` or an unknown flag |

---

## 5. Design decisions

| Decision | Why | What we didn't do |
|---|---|---|
| Cloudflare only | It's free, so there's no surprise bill. One provider means simpler code. | Keep Gemini (paid) |
| Standard library only | Nothing to install, and it works anywhere Python 3.9+ runs | `requests`, `Pillow` |
| Token from an environment variable | Keeps the secret out of code, scripts and shell history | A `--token` option, or a token in a file |
| The account ID can be an option | It isn't secret, so `--account-id` is fine | — |
| Check input before any request | No wasted free allowance on bad input | Let the API reject it |
| Handle JSON and raw-bytes replies | Different Workers AI models reply in different shapes | Support FLUX only |
| Fix the file extension from the real bytes | Cloudflare returns JPEG even when you ask for `.png` | Save JPEG bytes as `.png` |
| One error type (`ImageGenError`) | `main()` catches one type and prints a clean message, with no stack trace | Let exceptions crash |
| Prompt sent exactly as written | Adding "no signature" words didn't work (see section 8) | Automatic prompt suffix |
| Python 3.9 tested on Ubuntu 24.04 | The newest Ubuntu runner has no Python 3.9 build | Drop Python 3.9 support |
| Squash-merge pull requests | Keeps one clean commit per change on `main` | Merge commits |

---

## 6. Patterns used

- **Validate early (fail fast):** bad input is stopped before the network call.
- **One error boundary:** all expected failures become `ImageGenError`, which is caught once in `main()`.
- **Configuration from the environment:** credentials and defaults come from environment variables, and options can override them.
- **Accept both reply shapes:** check the `Content-Type` first, then decide how to read the body.
- **Detect the format from content:** trust the image bytes, not the file name.
- **Mock the network in tests:** `urllib.request.urlopen` is replaced, so tests are fast, free and offline.
- **Test on a CI matrix:** the oldest and newest supported Python versions are tested on every push.
- **Small pull requests:** one purpose each. #1 was code, #2 was docs.

---

## 7. Tests

### Unit tests (11, all passing)

| Test | Checks that... |
|---|---|
| `test_cloudflare_json_reply` | A JSON reply with a base64 image is decoded and saved |
| `test_cloudflare_raw_image_reply` | A raw image reply is saved |
| `test_extension_follows_returned_format` | Asking for `.png` and getting JPEG saves `.jpg` |
| `test_main_uses_environment` | The account ID and token are read from the environment |
| `test_cloudflare_sends_steps` | `--steps` reaches the request body |
| `test_steps_must_be_positive` | `--steps 0` or a non-number is rejected |
| `test_gemini_options_are_gone` | `--provider` and `--aspect-ratio` no longer exist |
| `test_empty_prompt_is_rejected_before_any_request` | `""` and `"   "` never reach the network |
| `test_needs_account_id` | A missing account ID gives a clear error |
| `test_cloudflare_error_reply` | A Cloudflare error message is shown clearly |
| `test_bad_reply_and_write_failure_exit_cleanly` | A broken reply or an unwritable folder gives exit code 1, not a crash |

### Where the tests ran

| Where | Result |
|---|---|
| Cloud session, Python 3.13 and 3.9 | Pass |
| GitHub Actions: 3.9 (Ubuntu 24.04), 3.11, 3.13 | Pass |
| Your Windows PC | Pass (11 tests, OK) |

### Live tests (real images)

| Image | Where | Result |
|---|---|---|
| Watercolor fox | Cloud session | HTTP 429 at first (allowance used up), then success after the reset |
| Oil-painting lighthouse | Cloud session | Success |
| Fox, neon city (`-s 8`), cartoon cat (`-s 2`) | Your Windows PC | All succeeded |

---

## 8. Mistakes and fixes

| What went wrong | Why | Fix / lesson |
|---|---|---|
| CI failed on Python 3.9 | `ubuntu-latest` moved to 26.04, which has no Python 3.9 | Run 3.9 on `ubuntu-24.04` |
| The first live test got HTTP 429 | The day's free 10,000 neurons were used up | Wait for the 00:00 UTC reset |
| The first README draft said "exit 1 on errors" | Invalid options actually exit with **2** (argparse) | Run the tool and check before documenting |
| One real request went out by accident while checking exit codes | `CLOUDFLARE_ACCOUNT_ID` was set in the environment | It got a 429, so there was no cost. Unset the variables when testing errors. |
| Couldn't delete branches from the cloud session | The GitHub permissions here don't allow deleting branches | You deleted them on GitHub |
| A test failed while adding the `--allow-text` test | The test used `io` without importing it | Added the import. Run the tests before every commit. |
| The "no signature" prompt suffix didn't work | FLUX.1 schnell has no negative-prompt input, and "no X" can even suggest X | Measured on 5 images, then dropped the change |
| Gemini key form and Semgrep login were blocked | The secure form was declined, and the container has no browser | Use environment settings or tokens. Skip what isn't needed. |

---

## 9. Lessons learned (quick review)

1. **Free first.** Check whether a service costs money before building on it.
2. **Fewer options, less code.** One provider was easier to test and document than two.
3. **Secrets go in environment variables,** never in code, chat or files you commit.
4. **Check input before calling a paid or limited API.**
5. **Trust the bytes, not the file name.** APIs may send a different format than you asked for.
6. **Mock the network in tests.** They become fast, free and repeatable.
7. **Test the oldest Python you support.** CI runners change under you.
8. **Run it before you document it.** Real output beats assumptions (the exit code 2 lesson).
9. **Know your quota.** Free tiers run out. Learn the reset time (00:00 UTC here).
10. **Measure prompt tricks on several images.** One image proves nothing, and words like "no text" don't reliably work.
11. **Small, single-purpose pull requests** are easy to review and merge.
12. **Drop what doesn't work.** Reverting a failed experiment is a good outcome.

---

## 10. Quick reference

```powershell
# Windows PowerShell, each new window (or use setx once)
$env:CLOUDFLARE_ACCOUNT_ID = "your-account-id"
$env:CLOUDFLARE_API_TOKEN  = "your-token"

python generate_image.py "a red fox in a snowy forest" -o fox.png
python generate_image.py "a city at night" -s 8 -o city.png   # more detail
python generate_image.py "a cartoon cat"  -s 2 -o cat.png      # quick draft
python generate_image.py --help
python -m unittest -v                                           # run the tests
```

| Problem | Fix |
|---|---|
| HTTP 401/403 | Token not set or wrong |
| HTTP 429 | Free allowance used up. It resets at 00:00 UTC. |
| `Set CLOUDFLARE_ACCOUNT_ID` | Set the account ID |
| Signature painted in the corner | A known model habit. Crop it, or try again. |
