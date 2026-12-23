# Stage D2 – Cloud Deployment Checklist (Ubuntu ARM64)

## 1. Pre-Deployment Server Prep
- [ ] Provision Ubuntu 24.04 LTS ARM64 VM (`VM.Standard.A1.Flex`, 2–4 OCPUs, 6–12 GiB RAM, 50 GiB disk).
- [ ] Install Docker Engine & Docker Compose plugin (`docker compose version`).
- [ ] Open TCP ports `22` (SSH), `80` (HTTP/ACME), and `443` (HTTPS) in Oracle Cloud Security List and `ufw`.
- [ ] Point domain DNS `A` record to the VM public IP.

## 2. Repository & Environment Setup
- [ ] Clone repository: `git clone <repo-url> && cd PS10-BusArrival`
- [ ] Create `.env.prod` from `.env.prod.example` and set:
  - `NEXT_PUBLIC_API_URL=https://<your-domain>`
  - `CORS_ORIGINS=https://<your-domain>`
  - `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, `ENVIRONMENT=production`
  - Strong random `POSTGRES_PASSWORD`, `JWT_SECRET_KEY` (64-char hex), `SEED_ADMIN_PASSWORD`, `SEED_PARENT_PASSWORD`.
- [ ] Update `server_name` and `/etc/letsencrypt/live/<your-domain>/` paths in `infrastructure/nginx/ps10.conf`.

## 3. TLS Certificate Bootstrap & Renewal
- [ ] Obtain initial Let's Encrypt certificate (e.g. standalone `certbot certonly --standalone -d <your-domain>` before starting Nginx, copying/linking into `./infrastructure/nginx/certs`).
- [ ] Schedule periodic renewal (`certbot renew --webroot -w ./infrastructure/nginx/certbot` + `docker exec ps10-prod-nginx nginx -s reload`).

## 4. Isolated Smoke Test / Production Launch
- [ ] Build & start all 7 services:
  `docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d`
- [ ] Apply database migrations & seed synthetic demo data:
  `docker exec ps10-prod-backend alembic upgrade head`
  `docker exec ps10-prod-backend python -m app.core.seed`
- [ ] *(Optional)* Register `ModelVersion` & `SegmentStatistic` rows in PostgreSQL.
- [ ] Verify readiness & pretrained LightGBM V2:
  `curl -fsS https://<your-domain>/api/v1/health/ready` (`ml_model: up`, `v2.0.0-e1.1`).
- [ ] Verify admin login, 5-bus simulator start, parent login, and SSE live map updates over HTTPS.

## 5. Backup & Rollback
- [ ] Verify PostgreSQL dump: `docker exec ps10-prod-postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > backup.dump`
- [ ] Confirm rollback procedure: `git checkout <prev-commit>` + `docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d`.
