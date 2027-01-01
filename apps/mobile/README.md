# TripMind AI mobile app

The iOS and Android app for travelers, built with Expo (SDK 58) and Expo Router from one
TypeScript codebase. It talks to the FastAPI backend in `services/api`.

Version 1.0 covers what travelers use most: browsing places and the map, sign-up and sign-in,
AI questions, the AI trip planner, trips (stops, weather, sharing, offline copy), opening a shared
trip, account deletion and the legal pages. Guide tools, the data portal, trip budgets and partner
links stay on the web app for now.

## Run it

```bash
npm ci
cp .env.example .env.local
npm run web
```

`npm run web` opens the app in a browser; it needs the API to allow the origin
`http://localhost:8081` in `CORS_ORIGINS`. For a phone or emulator, create a development build
(`npx eas-cli@latest build --profile development`) and run `npm start`. Native projects are
generated at build time, so there is no `ios/` or `android/` folder to edit; native settings live
in `app.config.ts`.

Nothing is installed globally: Expo and EAS commands run through `npx`.

## Checks

| Command | Checks |
| --- | --- |
| `npm run typecheck` | TypeScript, strict |
| `npm test` | Formatting, validation, map page safety and the store rules (Node's test runner) |
| `npm run check:store` | The resolved native config and required features against what the store listings declare |
| `npm run check:store -- --release` | The same, and fails while a value only the publisher can supply is missing |
| `npx expo-doctor@latest` | Dependency and config health |

## Layout

- `src/app/`: screens, one file per route. `(tabs)/` holds the four tabs.
- `src/components/`: shared UI. Files ending in `.web.tsx` replace a native component in the browser.
- `src/lib/`: API client, session, formatting, validation, legal text, map page.
- `scripts/`: the store readiness check and its tests.

`src/lib/legal.ts` is copied byte for byte to `apps/web/src/lib/legal.ts`, so the policy in the
app and on the website cannot drift apart; `npm run check:store` fails when they differ.

`src/lib/vietnamMap.ts` is the same file as `apps/web/src/lib/vietnamMap.ts`: Hoàng Sa, Trường Sa
and the Vietnamese names of the base map. `npm test` fails when they differ. The map page embeds
MapLibre; run `npm run build:map` after changing its version.

## Releasing

See [STORE_SUBMISSION.md](STORE_SUBMISSION.md) (Vietnamese) for developer accounts, store
requirements, build and submit commands, and the answers for both store listings.
