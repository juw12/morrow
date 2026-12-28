# Morrow: web edition

*Formerly The Morning Paper. Same app, shorter name; it now lives at juw12.github.io/morrow/.*

**Live: https://juw12.github.io/morrow/**

A morning newspaper for markets, AI and chips, robotics, space and tech. Hundreds of headlines become one edition: coverage from several outlets is merged, there's an AI brief at the top and a "why it matters" line on every story. A stock desk sits alongside with valuation scores for big US tech and Indonesian blue chips.

## Get it on your device

- **Windows:** [`Morrow-Windows-Setup.exe`](https://github.com/juw12/morrow/releases/download/desktop/Morrow-Windows-Setup.exe) (no admin needed; if Windows says it protected your PC, choose *More info → Run anyway*), or without installing [`Morrow-Windows-Portable.zip`](https://github.com/juw12/morrow/releases/download/desktop/Morrow-Windows-Portable.zip).
- **Mac:** [`Morrow-macOS-AppleSilicon.dmg`](https://github.com/juw12/morrow/releases/download/desktop/Morrow-macOS-AppleSilicon.dmg) (M1 and newer) or [`Morrow-macOS-Intel.dmg`](https://github.com/juw12/morrow/releases/download/desktop/Morrow-macOS-Intel.dmg). The first time, macOS blocks it because it is not notarized: **System Settings → Privacy & Security → Open Anyway**.
- **Android:** [`Morrow-android.apk`](https://github.com/juw12/morrow/releases/download/android/Morrow-android.apk): open the file on the phone and allow your browser to install apps once.
- **iPhone:** open https://juw12.github.io/morrow/ in Safari, tap Share, then **Add to Home Screen**.

The Windows, Mac and Android apps are the web app in its own window ([`desktop/`](desktop/README.md), [`android/`](android/README.md)) and change with it. Each build is opened on GitHub's machines before it is published: on Windows and on a Mac the page loads, the app starts and can store data; on an Android emulator it installs, opens and stays up. They are not code-signed or notarised, and no real phone or PC has run them yet.

## What you get

- **Curated news**: refreshed through the day, with stories you already saw in earlier editions skipped.
- **Stock desk**: forward P/E, quality and valuation scores, and live prices with intraday charts.
- **Your portfolio and price alerts, on every device**: sign in with email + password once, and your holdings and alerts follow you to your phone, laptop and work PC. Alerts cover price above/below, support breaks and SMA-200 crosses.
- **Installable**: add it to your home screen and it behaves like an app (PWA).

## How it works

- This repo only hosts the published page. A private generator builds `index.html` every morning (and every 30 minutes during the day) and pushes it here; GitHub Pages serves it.
- Sign-in and storage use a free Supabase project. Each account is one database row protected by row-level security, so an account can only ever read or write its own data. The key embedded in the page is Supabase's public "anon" key, which is designed to be shipped to browsers.
- Live prices come from a small Supabase edge function, so the page never needs your own API keys.
- `.github/workflows/keepalive.yml` pings the backend daily so the free project never pauses.

## Portfolio briefing waitlist

A planned add-on: last night's US move plus the rupiah, coal, oil and nickel, mapped to the stocks **you** hold, before the IDX opens. It's free to join: [join the waitlist](https://github.com/juw12/morrow/issues/new?template=portfolio-briefing.yml) (a short public form; please don't post your holdings).

- `.github/workflows/waitlist.yml` thanks each sign-up and keeps a live tally issue up to date (`scripts/waitlist_tally.py`, tests in `tests/`).
- Success line: 50 sign-ups between 2026-11-08 and 2026-11-22. 15-49 means rework the pitch; under 15 means stop.

## Bits & Tickers (the morning message)

Called Morrow Brief until 28 December 2026. Morrow is the news page of [Bits & Tickers](https://juw12.github.io/bits-and-tickers/), a daily podcast; the message brings its top 5 stories, the day's episodes and the prices.

The same edition as a page channel: one morning digest, plus a few alerts for stories that three or more outlets report. On Telegram the digest is one message: a cover with the day's pictures from the outlets, the top 5 stories with their outlets as the links, that morning's podcast episodes, the indexes and the price of every stock on the stock desk. Every post carries its outlet count, a link and a card. Telegram is posted to directly; Instagram, Threads and X go through Buffer. A Telegram bot answers section commands and `/find`.

- `.github/workflows/social.yml` ("Morrow Brief") runs the tests on every pull request. On `main` it builds the posts from the published `index.html` and delivers them. When the PC that builds the page stops publishing, the same workflow builds the page itself.
- `.github/workflows/social-bot.yml` ("Morrow Brief bot") manages the bot: run by hand it reports the bot's status, sets its name, descriptions, command menu and profile picture, and hands the bot to the Cloudflare Worker (`bot/worker.js`) that answers each message as it arrives. It can also poll every 5 minutes as a fallback.
- Setup, post formats, failure handling and what is not verified yet: [docs/SOCIAL.md](docs/SOCIAL.md).

Live: the Telegram channel [@morrowbrief](https://t.me/morrowbrief), which gets the digest at 08:00 Jakarta time, and the bot [@Morrow_brief_bot](https://t.me/Morrow_brief_bot). Not live: Instagram, Threads and X. No Buffer account is connected yet, so the publish job builds those posts and cards each day and sends nothing to them.

## Notes

- Built by [Juwen Lie](https://github.com/juw12) as an independent personal project. Still being built, so expect changes.
- Not financial advice.
