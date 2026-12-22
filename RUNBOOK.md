# Runbook

Everything below runs on your own laptop. Nothing here needs our access, and nothing is pushed anywhere until you do it.

## 0. What you need first

- Git and Python 3.10 or newer. Check with `git --version` and `python3 --version`.
- A GitHub account you can sign in to, which you already have.
- About 40 minutes for the first run, most of it waiting for reviews.

## 1. Put the folder on your machine

Unzip the folder you downloaded. Open a terminal in it, so `ls` shows `README.md`, `run.py`, `score.py`, `runners`, `fixtures` and `tests`.

```
cd path/to/ai-reviewer-benchmark
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Check the harness before touching a real reviewer:

```
python3 -m pytest -q
python3 tools/selftest.py
```

You should see `8 passed` and a small table. Those numbers come from two invented reviewers; they only prove the harness works.

## 2. Create the empty repo on GitHub

1. Go to github.com, click the `+` in the top right, then **New repository**.
2. Name it `ai-reviewer-benchmark`. Keep it **Public**: reviewers read public repos for free, and this is work you want seen.
3. Do not add a README, a .gitignore or a licence. You already have files, and an empty repo avoids a merge on the first push.
4. Click **Create repository**. Copy the URL it shows, it looks like `https://github.com/Neerav02/ai-reviewer-benchmark.git`.

## 3. Push it

In the same terminal, inside the folder:

```
git init
git add .
git commit -m "Benchmark: six fixtures, harness and scoring"
git branch -M main
git remote add origin https://github.com/Neerav02/ai-reviewer-benchmark.git
git push -u origin main
```

If it asks for a password, GitHub wants a personal access token, not your account password: Settings, Developer settings, Personal access tokens, Tokens (classic), Generate new token, tick `repo`, copy it, and paste it where it asks for the password. It is shown once.

Refresh the GitHub page. You should see the files.

## 4. Install Proofline and get the trial

On macOS or Linux:

```
curl -fsSL https://proofline.sh/cli | sh -s -- --setup
```

On Windows, the shell installer refuses Windows (`MINGW`/`MSYS`); install the Windows archive from the `prooflinedev/cli` GitHub release (`proofline-x86_64-pc-windows-msvc.tar.gz`, verified against `SHA256SUMS`), put `proofline.exe` on `PATH` (for example `%USERPROFILE%\.local\bin`), and run:

```
proofline init
```

Approve three things in the browser: GitHub sign-in, the Proofline GitHub App for your account or organisation, and CLI access. When it finishes, check it worked:

```
proofline --help
proofline review --help
```

If `proofline review` needs a repository flag when run inside a local temp directory without an `origin` remote, set `command: "proofline review --json --repo Neerav02/ai-reviewer-benchmark"` in `reviewers.yml`. Nothing else in the code needs to change.

A new organisation gets about **10 hosted reviews**. A run of the six fixtures is six reviews, so the trial covers **one full run plus four spare**. Plan around that.

## 5. Run it

```
python3 run.py --reviewers proofline --runs 1 --allow-paid
python3 score.py
```

The first command prints one line per fixture, then writes `results/raw/proofline/<fixture>/run-1.json`. The second prints the table. Open one of the raw files to see what came back before you trust the table.

For the stability column, three runs is the honest number, but it is 18 reviews:

```
python3 run.py --reviewers proofline --runs 3 --allow-paid
```

### When the trial runs out

Three options, cheapest first:

1. **Narrow the stability test.** `--only pr-01-race-condition --runs 3` costs three reviews. Doing that on two fixtures costs six, and you can report stability on those two and say so.
2. **Use your own model key.** Proofline says you can review on your own key once the trial is used. That bills your provider directly, a few cents per review, and it is your money, so decide before you run.
3. **Score the other reviewers without a CLI.** Use any tool through its web UI on the same diffs, then save its findings as JSON in `results/manual/<tool>/<fixture>/run-1.json` in this shape:

```
[{"file": "app/routes.py", "line": 37, "message": "read-modify-write race on the balance"}]
```

Then `python3 run.py --reviewers manual --runs 1` and score again. The table now has a second column, and the comparison is real.

## 6. Open the pull request

If Proofline's benchmark repo is public and accepts contributions, fork it on GitHub, copy this folder's contents into the fork, commit on a branch called `benchmark/six-defect-classes`, and open a pull request against their default branch. In the description: what the benchmark measures, the table, and the limits paragraph from the README.

If there is no repo to contribute to, the pull request is against your own repo: create a branch, push it, and open a pull request from it into `main` so the change reads as a reviewable PR rather than a dump. Put that link in the email either way.

```
git checkout -b benchmark/six-defect-classes
git add .
git commit -m "Add results table and limits"
git push -u origin benchmark/six-defect-classes
```

GitHub prints a link in the terminal to open the pull request. Use it.

## 7. Record the video and send it

Script is in `VIDEO-SCRIPT.md`. Record it after the real numbers exist, because it quotes one.

Then send the email the posting asks for:

```
To: intern-applicants@proofline.sh
Subject: Software Engineering Intern

Pull request: <link>
Video: <link, unlisted is fine>
GitHub username: Neerav02
Location: Bengaluru, India
Availability: full-time, 3-6 months
```

Plus two or three lines of introduction and anything you want them to know about the work. Keep the email short; the PR is the argument.

## If something breaks

- `proofline: command not found` means the installer did not add it to PATH. Open a new terminal, or run the path it printed.
- `output was not JSON` means the CLI's flags differ from `reviewers.yml`. Run `proofline --help`, fix the command there, run again.
- `git apply` failing means the fixture folder was edited. Delete `fixtures/` and run `python3 tools/build_fixtures.py` to rebuild them exactly.
- `--allow-paid` missing is the harness protecting your quota. It will not spend anything without that flag.
