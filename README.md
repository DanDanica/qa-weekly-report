# QA Weekly Report

The QA team's weekly activity: hours per person and project, testing hours and bug counts, with a day-by-day list of recent activity.

**Site:** https://dandanica.github.io/qa-weekly-report/

## How it works

Each QA runs one file a day on their own computer, using their own ESS login (a `.env` file that never leaves that computer). It reads ESS (read-only), then adds that person's numbers to this repo under `slices/`. Then it rebuilds `data.js` from everyone's numbers, and the site updates about a minute later. Nobody exports, sends or imports files.

Only numbers are published: hours per day and project with generic labels such as "other testing". Task titles, descriptions and ticket numbers never leave the QA's computer.

| Folder / file | What it is |
|---|---|
| `slices/<monday>/<person>.json` | One person's ESS hours for the week (generic labels, no titles) |
| `slices/<monday>/github-<person>.json` | GitHub counts (bugs opened/verified, PRs, reviews) |
| `data.js`, `index.html` | The site. `data.js` is rebuilt on every run, so don't edit it by hand. |

## For Angelica (Windows)

Ask Danica for **`qa-weekly-export.zip`** (it is not stored in this public repo). Then follow `SETUP-WINDOWS.md` inside it. In short:

1. Install Python 3.10+ (tick "Add python.exe to PATH") and Git for Windows.
2. Unzip, open a Command Prompt in the folder, then run:
   ```
   py -m pip install playwright
   py -m playwright install chromium
   copy env.example.txt .env
   notepad .env
   ```
   Put your ESS email and password in `.env`. Never share that file.
3. Accept the collaborator invitation, then get the site copy (a GitHub sign-in opens the first time):
   ```
   git clone https://github.com/DanDanica/qa-weekly-report "%USERPROFILE%\qa-weekly-site"
   git config --global user.name "Angelica"
   git config --global user.email "your GitHub email"
   ```
4. **Every day:** double-click `run-daily.bat`. It ends with `Published: ...`.
5. Optional, to run by itself every weekday at 8 pm:
   ```
   schtasks /Create /TN "QA daily update" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 20:00 /TR "\"%CD%\run-daily.bat\" auto"
   ```

## For Danica (Mac)

Runs by itself every weekday at 8 pm and Saturday at 9 am (`scripts/daily.sh`, installed with `scripts/install_schedule.sh`). To run it now:

```
cd ~/qa-weekly-report && ./scripts/daily.sh
```

It also collects GitHub numbers for both QAs, using the GitHub CLI login on that Mac.

The folder `~/qa-weekly-site` is a dedicated copy of this repo. It is reset to GitHub on every run, so don't keep other work in it.
