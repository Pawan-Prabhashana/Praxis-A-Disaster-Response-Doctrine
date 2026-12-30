# Deployment

The production stack is three containers: PostGIS, the API, and nginx serving the web app and proxying
`/api`. You need Docker and [just](https://github.com/casey/just).

```bash
cp .env.prod.example .env.prod     # set POSTGRES_PASSWORD
just prod-up                       # build and start; migrations run on start
just prod-data-load                # load every scenario, 5 to 15 minutes the first time
just prod-demo-seed                # two example plans per event
```

Open http://localhost:8080. Other recipes: `just prod-logs`, `just prod-down` (keeps the data).

## Settings (`.env.prod`)

| Variable | Default | |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | none | Required. Letters and digits only. |
| `WEB_PORT` | 8080 | Port on the host |
| `PRAXIS_EDIT_KEY` | empty | When set, saving and deleting need this key |
| `PRAXIS_LLM_*` | off | Optional wording for briefs, see [Brief](BRIEF.md) |

## Putting it on the internet

1. **Set `PRAXIS_EDIT_KEY`.** Without it, any visitor can change or delete plans. With it, visitors can
   still explore, preview scores and search for plans; the app asks for the key when someone saves. It is
   one shared secret, not user accounts.
2. **Terminate HTTPS in front of nginx**, for example with Caddy, Cloudflare or your host's load
   balancer. The offline app also requires HTTPS.
3. **Behind another proxy, all visitors share its address** for rate limiting. Configure nginx's
   `real_ip` module with your proxy's address range.
4. **Back up the `praxis-prod_db-data` volume** if people will save plans.

Already in place: security headers with a content security policy, rate limits (20 requests a second per
address, 12 plan searches a minute), a read-only API container running as an ordinary user, and health
checks on every service.

One small server is enough: 2 CPUs, 4 GB of memory and 10 GB of disk.

## If the API does not start

`just prod-logs` shows why. The usual cause is `password authentication failed`: Postgres reads
`POSTGRES_PASSWORD` only when its volume is first created, so changing it in `.env.prod` later has no
effect on the database. Either put the old password back, or change it inside the database:

```bash
docker compose -p praxis-prod -f docker-compose.prod.yml --env-file .env.prod \
  exec db psql -U praxis -c "ALTER USER praxis PASSWORD 'the-new-password'"
just prod-up
```
