<div align="center">

<img src="assets/logo.svg" alt="" width="96" height="96">

# mobile-app-monitor

**Monitoring and AI testing of websites and mobile apps, built for companies in Morocco.**

[![Tests](https://github.com/Abdelhamid2007/mobile-app-monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/Abdelhamid2007/mobile-app-monitor/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![iOS + Android](https://img.shields.io/badge/platforms-iOS%20%2B%20Android-blue)
![Web](https://img.shields.io/badge/platforms-Web-blue)

**[Examples](docs/examples.md)** · **[Configuration](docs/configuration.md)** · **[FAQ](docs/faq.md)** · **[Personas](personas.json)** · **[Contributing](CONTRIBUTING.md)**

<sub>English · [Français](README.fr.md)</sub>

</div>

> **Status: in development.** mobile-app-monitor is built on
> [mobile-agent-testers](https://github.com/pierridotite/mobile-agent-testers) by Pierre Raffalli (MIT).
> Today the code does what the original project does: AI testers that use your app on real
> emulators and simulators and report what goes wrong. The goal is a subscription service that
> also watches the availability and performance of websites and mobile apps over time, for
> Moroccan companies, in French, Arabic and English.

## What it does today

No test scripts to write. Each tester is a Claude Code agent with its own iOS
Simulator or Android emulator on GitHub Actions. It plays a persona (iPhone SE
in Swedish at the largest text size, Pixel 7 at 200%, iPad in German, Arabic
right to left...), uses your app like a new user (or runs through the feature you
point it at) and writes a bug report with screenshots. Flutter, React Native, Expo, native Kotlin and Swift, Kotlin
Multiplatform, Capacitor and .NET MAUI.

GitHub's runners are free for public repos. You only pay for the model, with your
Claude subscription or API key: about $0.15 to $0.55 per phone in [these runs](docs/runs/).

## Quick start

First time? Follow the setup guide (in French): [docs/fr/demarrage.md](docs/fr/demarrage.md). It replaces the template's encryption key with yours.

```bash
gh repo fork Abdelhamid2007/mobile-app-monitor --clone --fork-name my-monitor
cd my-monitor && ./setup.sh           # key pair + secrets + Claude token (Windows: .\setup.ps1)
gh workflow run agent-testers.yml     # demo: 2 Android + 2 iOS testers, ~20 min
bash scripts/collect.sh <run id>      # decrypts reports, writes runs/<id>/SUMMARY.md
```

Then on your own app:

```bash
gh workflow run agent-testers.yml -f source_repo=you/app -f app_id=com.you.app \
  -f android_personas=anna,malik -f ios_personas=clara,jonas
```

Moroccan testers: `salma`, `youssef`, `fatima` (Android), `imane` (iOS), `karim`, `nadia` (web), in Moroccan Arabic or French. Add `-f brief=briefs/fr.md` for reports in French.

Every input (builds, briefs, bug reports, cheaper models, build arguments, video) and the supported frameworks: [docs/configuration.md](docs/configuration.md).

<details>
<summary>What the demo run finds</summary>

The demo app has [11 deliberate bugs](demo-app/BUGS.md). In [one run](docs/runs/), the 4 demo testers found 9 of them (2 to 7 minutes per agent, about 21 minutes for the whole run, builds included), plus real issues nobody planted (a button under the Android nav bar, no data kept after a relaunch). Model usage: $0.87 for the 4.

</details>

## Website monitoring

`python3 -m monitor` checks websites every few minutes (HTTP status, response time, expected text, SSL expiry), keeps the history in SQLite with availability over 24 h, 7 days and 30 days, and alerts by e-mail and WhatsApp, in French. Standard library only: [docs/fr/monitoring.md](docs/fr/monitoring.md).

## Web application

`python3 -m webapp serve` opens a web interface built with React and TypeScript: each client company gets its own space (dashboard, response-time and availability charts, incidents, monthly reports, alerts, status page, team) and the owner gets a platform dashboard (clients and plans, monthly revenue, checks per hour, open incidents, AI test campaigns, activity log). Guide in French: [docs/fr/application-web.md](docs/fr/application-web.md).

## The six uses

Each persona explores your app like a new user and reports what gets in the way, with numbered screenshots. A run can also follow one feature end to end, reproduce a bug report, write an improvement report, compare two versions or test a website on phones. One use per run, set with the inputs above.

<details>
<summary>The six uses, one by one</summary>

| Use | What you get |
|---|---|
| **Explore like new users** (default) | Each persona tries to reach its goal and reports what gets in the way, with numbered screenshots. |
| **Run one feature end to end** | Your brief sends every agent through a whole mechanic: taps, swipes, typing, relaunches, deep links. [AnkiDroid's](briefs/ankidroid.md) found the Back field of a new card hidden behind the keyboard. |
| **Reproduce a bug report** | Each phone answers yes, no or unclear, with screenshots ([brief](briefs/reproduce.md)). |
| **Get an improvement report** | Where each persona hesitated, what it expected, what to change first ([brief](briefs/improve.md)). |
| **Compare two versions** | The same personas on two branches or builds, then one table of goals, scores and issues ([how](docs/compare-versions.md)). |
| **Test a website on phones** | The same personas in a phone's browser, on any site or web app. It runs on free Linux runners ([configuration](docs/configuration.md)). |

</details>

Any Anthropic-compatible model works, from Claude Haiku to OpenRouter, DeepSeek, Kimi, GLM, MiniMax or Qwen; findings are only as good as the model's reading of screenshots ([docs/cheaper-models.md](docs/cheaper-models.md)). Maestro or Appium run the tests you write; these agents look for what nobody thought to test ([how it compares](docs/compare.md)).

## See every screen on one map

<img src="assets/dashboard.png" alt="The map of LocalSend: every screen as a card, read left to right from the launch, a colored line for each tester, dashed lines where only the robot went, an overview on the right" width="100%">

Every screen the testers reached, with the path of each one in its own color and a heat map of where they tapped. Pick a device in the Device menu to see the screens in its shape (phone or tablet) and its own heat map. Comment a screen, or turn what is wrong on it into a check.

A live demo of the map is on the [original project's site](https://pierridotite.github.io/mobile-agent-testers/).

On your own run: `python3 scripts/dashboard.py runs/<id>`. It runs on your machine and the results never leave it ([docs/dashboard.md](docs/dashboard.md)).

## Every bug becomes a test

A tester that finds a bug took a path no script would have written. Each Android tester keeps that path as a trace, with each tap named after the element under the finger. With `-f replay_path=true`, the path replays on the same phone right after the agent, with no model. A check added on the map makes the bug part of the test: the replay says `bug` while it is there and `fixed` once it is gone ([docs/replay.md](docs/replay.md)).

The traces follow Explore-Compile-Replay, Pierre Raffalli's open format that compiles an agent's path into a [Maestro](https://maestro.dev) flow. Android only for now; ECR is an early draft.

<p align="center"><a href="https://github.com/pierridotite/explore-compile-replay"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/ecr-button-dark.svg"><img src="assets/ecr-button-light.svg" alt="Explore-Compile-Replay: every bug becomes a test" width="320" height="54"></picture></a></p>

## Real runs

These runs were made by the original project, on open-source apps, with nothing planted. On [LocalSend](https://github.com/localsend/localsend) (Flutter, 100k stars), 20 phones in 14 languages found 46 distinct bugs in 69 minutes, for $4.62 of model usage. One is a blocker: on an iPhone SE in Swedish at the largest text size, you can't send a text message at all.

<details>
<summary>The three runs: LocalSend, AnkiDroid, Flutter's animations sample</summary>

| App | Phones | What the agents found | Time, model usage |
|---|---|---|---|
| [LocalSend](https://github.com/localsend/localsend) (Flutter, 100k stars) | 20: 10 Android, 10 iOS, 14 languages | 46 distinct bugs, 1 blocker: on an iPhone SE in Swedish at the largest text size, you can't send a text message at all | 69 min, $4.62 |
| [AnkiDroid](https://github.com/ankidroid/Anki-Android) (Kotlin, 12k stars, release APK) | 10 Android | 43 distinct issues, among them answer buttons cut in half at 200% font and "Get started" left in English in three languages | under 10 min, $4.69 |
| [Flutter's animations sample](https://github.com/flutter/packages/tree/main/packages/animations/example) | 1 Android, 1 iOS | The same typo, reported by both agents on their own, and an app that ignores dark mode | 19 min, $0.47 |

</details>

34 of LocalSend's 46 bugs had nothing to do with text size or accessibility: broken flows, silent failures, missing translations, tablet layouts. Screenshots, every finding and the commands to run them again: [docs/examples.md](docs/examples.md).

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) says where each part of the code starts and how to test it offline. Open an issue on [this repository](https://github.com/Abdelhamid2007/mobile-app-monitor/issues) for a bug or an idea.

## Credits

mobile-app-monitor is based on [mobile-agent-testers](https://github.com/pierridotite/mobile-agent-testers)
by [Pierre Raffalli](https://github.com/pierridotite), released under the MIT license. Thanks to him and to
[its contributors](https://github.com/pierridotite/mobile-agent-testers/graphs/contributors).

Also built with [Claude Code](https://docs.claude.com/en/docs/claude-code) ·
[AXe](https://github.com/cameroncooke/axe) ·
[android-emulator-runner](https://github.com/ReactiveCircus/android-emulator-runner)

## License

MIT. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Maintained by [Abdelhamid](https://github.com/Abdelhamid2007).
