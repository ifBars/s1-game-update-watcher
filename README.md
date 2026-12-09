# Schedule I game update watcher

A GitHub Action that tells you what in your Schedule I mod probably needs fixing when the game updates.

Once a day it checks the decompiled game archive for new builds and diffs every changed game type member by member. Then it matches those changes against how your mod's source uses each type, and keeps **one issue per game version** up to date. When 0.4.8f4, f5 and f6 come out, they all land in the same "Game update 0.4.8" issue as comments instead of four separate issues.

S1API and S1DedicatedServers both run on this action. Here's what the issues look like:

- S1API: [ifBars/S1API#454](https://github.com/ifBars/S1API/issues/454)
- S1DedicatedServers: [ifBars/S1DedicatedServers#87](https://github.com/ifBars/S1DedicatedServers/issues/87)

No game install, secrets or webhooks needed. It runs on the free GitHub Actions runners with the default `GITHUB_TOKEN`.

## What you get

Each version issue has:

- the whole-version report, from the last build of the previous version to the newest build
- a table of every build with per-build counts and diff links
- your port branch and its PR, if you use one
- focus areas you configure, with their own manual checks
- a checklist and a "Port notes" section, which both survive the automatic rewrites

Findings are sorted by how likely they are to break you:

| | Meaning |
|---|---|
| 🔴 Likely needs changes | A member your mod patches, reflects on or references directly was removed or changed, a new overload makes a name-only Harmony target or reflection lookup ambiguous, or a type you use is gone. |
| 🟠 Needs review | A type you patch changed somewhere else, or a changed member's name shows up as a string or member access in a file that uses the type. |
| 🟡 Low risk | A type you reference changed, but not in members you're known to use. |

Each new build also gets a comment with just its own changes. A closed issue only reopens when a new build has 🔴 items, so you can close it once you've shipped the port and it'll stay quiet unless something actually breaks.

## What it picks up

It reads your C# source as text, so it doesn't care how your project is built or which runtimes you target. It understands:

- Harmony patches: `[HarmonyPatch(typeof(X), "Name")]`, `nameof(X.Name)`, argument type lists, and `___field` injections
- reflection on a known type: `AccessTools.Method/Field/Property(typeof(X), "Name")`, `typeof(X).GetMethod("Name")` and friends
- direct access like `X.Member`, through plain `using` imports, `using Alias = ...;`, `global using` (in any file) and `using static`
- both `ScheduleOne.*` and `Il2CppScheduleOne.*` names, including the usual `#if MONO / #else` import blocks
- fully qualified names, including type names inside strings
- your own by-name helpers (`SetField(obj, "name")`, `ReadMember(...)` and so on) once you list them in `by_name_reflection_calls`

If your mod only goes through S1API and never touches game types directly, this won't find much. Follow [S1API's game update issues](https://github.com/ifBars/S1API/issues?q=label%3A%22game+update%22) instead, since S1API absorbs those changes for you.

## Setup

1. Copy two files into your mod's repo:
   - [`examples/game-update-watch.yml`](examples/game-update-watch.yml) → `.github/workflows/game-update-watch.yml`
   - [`examples/game-update-watch.json`](examples/game-update-watch.json) → `.github/game-update-watch.json`
2. Edit `.github/game-update-watch.json`. At minimum set `project`, `marker_prefix` and `mod_sources` (see [Configuration](#configuration)).
3. Go to **Actions → Track Game Updates → Run workflow** and run it with **dry run** ticked. That writes nothing. Check the step summary, or download the `game-update-reports` artifact to see the full report.
4. When the dry run looks right, run it again with dry run unticked, or just wait for the daily schedule.

The workflow uses `ifBars/s1-game-update-watcher@v1`. The `v1` tag moves with fixes, so you get them without touching your repo. If you'd rather review every change yourself, pin a full commit SHA instead and bump it when you want.

Heads up: the baselines in the config are the last 0.4.7 builds on both archive branches. So the first live run opens a 0.4.8 issue covering every 0.4.8 build so far, which is probably what you want right now. If you only want builds from here on, set each branch's `baseline` to that branch's latest commit in the [archive](https://github.com/k073l/s1-codearchiver) before the first live run.

## Configuration

Everything project-specific lives in `.github/game-update-watch.json`. If you keep it somewhere else, pass its path as the action's `config` input.

| Key | What it does |
|---|---|
| `project` | Your mod's name, used in titles and report text. |
| `marker_prefix` | Prefix for the hidden markers the watcher uses to find its own issues and comments. Make it unique to your project, for example `moredrugs-game-update`. |
| `mod_sources` | Folders to index, relative to the repo root. `"."` indexes every `.cs` file in the repo (except `bin/` and `obj/`). Narrow it down, for example `["src"]`, if tests, samples or vendored code cause noise. |
| `by_name_reflection_calls` | Names of your own helper methods that take a member name as a string, like `TryGetFieldOrProperty(obj, "name")`. The receiver's type can't be known statically, so those names count as uses of every game type that file references. |
| `branches.<name>.baseline` | Last archive commit already accounted for on that branch. The watcher replays everything after it, so missed runs lose nothing. |
| `branches.<name>.channel` | `default` marks the live game branch (`alternate`). The first build there adds a "time to release" reminder. Use `beta` for the others. |
| `branches.<name>.mod_ref` | Optional. A branch of your repo to analyse for that archive branch, for example `beta`. Leave it out to analyse the commit the workflow runs on. |
| `port_branch` | Optional. Your port branch pattern, where `{series}` becomes the version (`game/{series}` → `game/0.4.8`). When that branch exists, it's linked with its PR and per-build comments analyse it instead. |
| `focus_areas` | Game folders you care about, with notes and manual checks. They show up in the report whenever their files change. Paths support `*`. |
| `checklist` | The issue's checklist. `{series}` and `{port_branch}` get substituted. |
| `labels`, `breaking_label` | Labels added to version issues. The breaking label is only added when there are 🔴 items. Labels are created the first time they're needed. |
| `reopen_on_breaking` | Whether a closed issue reopens for a build with 🔴 items. |
| `trusted_authors` | Only issues and comments by these accounts count as the watcher's own, so nobody can spoof its markers. Leave it as `github-actions[bot]` unless you run it with another token. |
| `repository`, `archive_root`, `game_namespace`, `il2cpp_prefix` | Where the archive lives and how game types are named. You shouldn't need to change these. |

Once you've dealt with a version, bump the baselines to its latest builds in a PR. Don't bump them just to make a build you haven't looked at go away. Bumping never duplicates or closes an issue, since the watcher finds issues by their markers.

## Running it manually

Manual runs default to a dry run. The other inputs:

- `branch`: only look at one archive branch.
- `from_revision` (dry runs only, needs `branch`): replay from an older archive commit as if no issue existed. Handy for testing your config against a past update.
- `mod_ref` (dry runs only): analyse another branch of your repo, for example to see what's left on your port branch.
- `refresh`: re-render existing issues against your current source without commenting. New builds wait for the next normal run.

The issue body gets rewritten on every update. Checked checklist items and anything between the port notes markers are kept. Everything else you edit in the body gets replaced, so put discussion in comments. Don't delete the hidden markers at the top either. If the state marker goes missing, the watcher stops with an error instead of reposting every build.

## Limits

This is triage, not a compatibility check. Take it as a list of places to look first.

- The archive is stripped Mono declarations, so it can't see method bodies, assets or IL2CPP-only behaviour. A method whose body changed but whose signature didn't won't show up, and neither will IL2CPP issues like identical-code folding.
- Usage matching is static and heuristic. Lookups built from runtime strings won't be found, and a member name shared by unrelated types can cause some 🟠 noise.
- It only knows about game types in the `ScheduleOne` namespace, including their `Il2CppScheduleOne` twins.

## Working on the watcher

The whole thing is one Python file with no dependencies, [`src/game_update_watch.py`](src/game_update_watch.py). To run the tests:

```sh
python -m unittest discover -s tests
```

The tests include S1API's and S1DedicatedServers' own suites, run against copies of their configs in `tests/fixtures`. A change that breaks either project fails here first. CI also runs the action in dry-run mode against a small sample mod.

To try it on a mod locally, run it from the mod's repo root with the [GitHub CLI](https://cli.github.com) logged in:

```sh
GH_REPO=you/your-mod WATCH_DRY_RUN=true WATCH_REPORT_DIR=reports python path/to/src/game_update_watch.py
```

## Credits

The game archive is [k073l/s1-codearchiver](https://github.com/k073l/s1-codearchiver). This watcher wouldn't exist without it.

Issues and PRs are welcome.

## License

[MIT](LICENSE)
