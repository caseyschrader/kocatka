# Go-live checklist

Things to do before inviting people beyond the friendly testers. Tick them off here as they are done.

## Data safety

- [ ] **Nightly backups.** Not set up on the server yet (only manual copies in `~/kocatka/data/backups`). Follow step 6 of `docs/DEPLOY.md`, then run the test command once and check that a new file appears.
- [ ] **A backup outside the server.** Backups live on the same disk as the database, so losing the VM loses both. Copy them somewhere else now and then (for example a storage bucket or the laptop).

## Test data

- [ ] **Remove the demo profiles** (`[ТЕСТ] ...`) from the live database: `docker compose exec -T bot python -m scripts.seed_demo_profiles --database-url sqlite+aiosqlite:////data/kocatka.db --remove`.

## Legal (needs a local lawyer, see the brief)

- [ ] **Russian data-storage law.** The server is on GCP, outside Russia, and it stores personal data, including chat message text for up to 30 days.
- [ ] **Bans kept after /delete_me.** Only the Telegram id is kept, so a banned person cannot sign up again. Check that this is allowed.
- [ ] **Consent text.** Have the onboarding consent wording (`ASK_CONSENT` in `bot/strings.py`) reviewed.

## Configuration

- [ ] `DEV_USER_ID` is not set in the server's `.env`.
- [ ] `ADMIN_IDS` lists everyone who should get reports and be able to `/ban`.
