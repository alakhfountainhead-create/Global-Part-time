# Global Part-Time Jobs Bot

Telegram MVP for a global part-time jobs marketplace.

## Features
- Worker and employer registration (admin verification)
- Employer job submission (admin approval)
- Browse approved jobs and apply
- Employer accepts/rejects applicants
- Contact details are shared only after acceptance
- PostgreSQL support; SQLite is used locally by default

## Deploy on Railway
1. Push these files to a private GitHub repository.
2. In Railway, create a project from that GitHub repository.
3. Add a PostgreSQL service.
4. In the bot service Variables, set:
   - `TELEGRAM_BOT_TOKEN` = your BotFather token
   - `ADMIN_IDS` = `8164597454`
   - `DATABASE_URL` = reference Railway's PostgreSQL `DATABASE_URL`, converting it to the async driver form if needed:
     `postgresql+asyncpg://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}`
5. Deploy. Check deployment logs for errors.
6. Open Telegram and send `/start` to `@GlobalPartTimeJobsBot`.

## Admin commands
- `/pending` - list pending user registrations
- `/approve TELEGRAM_USER_ID` - approve a user
- `/jobapprove JOB_ID` - approve a submitted job

## User commands
- `/register`
- `/postjob`
- `/jobs`
- `/applicants JOB_ID` (employer)
- `/myapps` (worker)

## Important
This is an MVP starter, not a production-hardened recruitment platform. Before public launch, add stronger moderation, rate limiting, audit logs, backups, privacy/legal review for each operating country, and secure operational monitoring. Never commit bot tokens or passwords to GitHub. Store secrets only in Railway Variables.
