# Deployment Information

## Public URL
> **TODO (bước cuối trên tài khoản cloud cá nhân):** Deploy thư mục `06-lab-complete/` lên Railway hoặc Render, gắn Redis add-on và thay URL public của bạn vào đây.

`https://<your-agent-service>.up.railway.app`

## Platform
Railway (hoặc Render — cả `06-lab-complete/railway.toml` và `06-lab-complete/render.yaml` đã được cấu hình sẵn và đạt `PASS 12/12`).

## Hướng dẫn Deploy nhanh (Railway)

```bash
cd 06-lab-complete
npm i -g @railway/cli
railway login
railway init
# Tạo Redis database trên Railway Dashboard và copy REDIS_URL
railway variables set ENVIRONMENT=production AGENT_API_KEY=<your-strong-key> REDIS_URL=<railway-redis-url> RATE_LIMIT_PER_MINUTE=10 DAILY_BUDGET_USD=1.0
railway up
railway domain
```

## Test Commands (4 lệnh tự kiểm tra CP6)

Đặt `BASE` là URL public và `AGENT_API_KEY` là key đã cấu hình trên nền tảng:

```bash
export BASE="https://<your-agent-service>.up.railway.app"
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

## Environment Variables Set (trên nền tảng, không commit vào Git)
- `PORT` (nền tảng tự inject, Dockerfile lắng nghe `${PORT:-8000}`)
- `ENVIRONMENT=production`
- `REDIS_URL` (trỏ tới Redis service trên cloud)
- `AGENT_API_KEY` (khởi tạo trực tiếp trên Dashboard / CLI)
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `MONTHLY_BUDGET_USD=10.0`
- `LOG_LEVEL=INFO`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png) *(chụp sau khi deploy trên Railway/Render)*
- [Service running](screenshots/running.png) *(chụp log/status service đang chạy)*
- [Test results](screenshots/test.png) *(chụp kết quả 4 lệnh curl trả 200 / 200 / 401 / 200)*
