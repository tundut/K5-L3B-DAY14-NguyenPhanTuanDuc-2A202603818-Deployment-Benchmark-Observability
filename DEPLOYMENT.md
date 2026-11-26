# Deployment Information

## Public URL
> **TODO:** Thay bằng URL Render của bạn sau khi deploy xong (dạng `https://day14-production-agent.onrender.com`).

`https://<your-service>.onrender.com`

## Platform
Render (Web Service `runtime: docker` + Render Key Value / Redis, cấu hình trong `06-lab-complete/render.yaml`).

## Test Commands (4 lệnh tự kiểm tra CP6)

Đặt `BASE` là URL public của Render và `AGENT_API_KEY` là key đã đặt trong Environment Variables trên Render Dashboard:

```bash
export BASE="https://<your-service>.onrender.com"
export AGENT_API_KEY="<your-key>"

# 1. Liveness check (Expected: 200)
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"

# 2. Readiness check với Redis (Expected: 200)
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"

# 3. Gọi /ask không có API key (Expected: 401)
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -d '{"question":"Hello"}'

# 4. Gọi /ask có API key hợp lệ (Expected: 200)
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'
```

## Environment Variables Set (trên Render Dashboard, không commit vào Git)
- `PORT` (Render tự inject, Dockerfile lắng nghe `${PORT:-8000}`)
- `ENVIRONMENT=production`
- `REDIS_URL` (Internal Connection String từ Render Key Value)
- `AGENT_API_KEY` (khởi tạo trực tiếp trên Render Dashboard)
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `MONTHLY_BUDGET_USD=10.0`
- `LOG_LEVEL=INFO`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
