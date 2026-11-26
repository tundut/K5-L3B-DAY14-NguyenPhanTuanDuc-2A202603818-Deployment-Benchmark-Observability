# Day 14 Lab — Mission Answers

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secrets trong source code** (dòng 17–18): `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`. Khi push lên GitHub sẽ lộ ngay thông tin nhạy cảm.
2. **In secret ra log bằng `print()`** (dòng 33–38): dùng `print()` thay cho structured logging, thậm chí dòng 34 còn `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` làm rò rỉ API key vào log.
3. **Không có cấu hình tập trung qua biến môi trường** (dòng 21–22): `DEBUG = True`, `MAX_TOKENS = 500` bị gắn cứng, không thể đổi cấu hình theo môi trường dev / staging / production.
4. **Không có endpoint health check (`/health`, `/ready`)**: nền tảng cloud hoặc load balancer không biết container còn sống hay đã sẵn sàng nhận traffic để tự restart hoặc điều phối.
5. **Bind cứng `host="localhost"`, `port=8000` và bật `reload=True`** (dòng 51–53): `localhost` không nhận được kết nối từ bên ngoài container, port cố định xung đột với biến `PORT` do cloud inject, và `reload=True` gây tốn tài nguyên / mất ổn định trên production.
6. **Không có graceful shutdown**: không xử lý `SIGTERM` hay `lifespan`, khi tắt server sẽ cắt ngang các request đang xử lý.

### Exercise 1.2: Kết quả chạy bản develop

Gọi `POST /ask?question=Hello` (bản develop nhận `question` qua query param):

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:10:56 GMT
server: uvicorn
content-length: 95
content-type: application/json

{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

### Exercise 1.3: So sánh `develop` và `production`

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` & `config.py`) | Tại sao quan trọng? |
| --- | --- | --- | --- |
| **Config & Secrets** | Hardcode trực tiếp (`OPENAI_API_KEY`, `DATABASE_URL`, `port=8000`) ở dòng 17–22, 52 | Đọc toàn bộ từ biến môi trường qua dataclass `Settings` (`os.getenv`) trong `config.py` (dòng 14–50), có `validate()` fail-fast | Tuân thủ 12-Factor: không commit secret lên Git, dùng chung một artifact/image cho dev, staging và production |
| **Health & Readiness** | Không có | Có `GET /health` (liveness, dòng 135–149) và `GET /ready` (readiness, trả 503 khi `is_ready=False`, dòng 152–161) | Cloud/orchestrator biết khi nào cần restart container (`/health`) và load balancer biết khi nào được route traffic (`/ready`) |
| **Logging** | Dùng `print()` dạng text thuần, in cả API key (dòng 33–38) | Structured JSON logging qua `logging` (dòng 28–32, 111–122), chỉ log metadata (`question_length`, `client_ip`), không log secret | Dễ parse, tìm kiếm, lọc và tổng hợp trên các hệ thống log tập trung (Loki, Datadog, Cloud Logging) |
| **Shutdown** | Tắt đột ngột | Có `lifespan` context manager (dòng 39–67) chuyển `is_ready = False`, chờ request in-flight xong rồi mới thoát + đăng ký `SIGTERM` (dòng 180–189) | Tránh rớt kết nối, mất dữ liệu khi rolling deploy hoặc scale down |
| **Network & Runtime** | `host="localhost"`, `port=8000`, `reload=True` (dòng 51–53) | `host="0.0.0.0"`, `port=settings.port`, `reload=settings.debug` (dòng 194–199) + cấu hình CORS (dòng 77–82) | Container nhận được traffic từ ngoài, tương thích port động của cloud và an toàn khi chạy thật |

---

## Part 2: Docker Containerization

### Exercise 2.1: Trả lời 4 câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image là gì?** `python:3.11` (bản đầy đủ gồm Debian + toàn bộ công cụ biên dịch và Python 3.11, dung lượng lớn).
2. **Working directory là gì?** `/app` (`WORKDIR /app`), là thư mục làm việc mặc định cho mọi lệnh `COPY`, `RUN`, `CMD` phía sau trong container.
3. **Tại sao `COPY requirements.txt` đứng trước `COPY app.py`?** Để tận dụng cơ chế Docker layer cache. Dependencies ít thay đổi hơn source code; khi chỉ sửa `app.py`, Docker tái sử dụng cache của layer `pip install`, giúp rebuild nhanh hơn rất nhiều.
4. **`CMD` khác `ENTRYPOINT` thế nào?** `ENTRYPOINT` định nghĩa tiến trình chính cố định của container, còn `CMD` cung cấp lệnh mặc định hoặc tham số mặc định cho `ENTRYPOINT` và có thể dễ dàng ghi đè khi chạy `docker run <image> <command>`.

### Exercise 2.2: Build và chạy container `my-agent:develop`

Lệnh build từ gốc repo:
```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --rm -p 8000:8000 my-agent:develop
curl -sS -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
```

Kết quả trả về:
```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:27:35 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3: Multi-stage build & so sánh kích thước image

- **Stage 1 (`builder`)**: dùng `python:3.11-slim`, cài các build tools (`gcc`, `libpq-dev`) và chạy `pip install --no-cache-dir --user -r requirements.txt` vào `/root/.local`.
- **Stage 2 (`runtime`)**: dùng `python:3.11-slim` sạch, tạo non-root user `appuser`, chỉ `COPY --from=builder /root/.local /home/appuser/.local` cùng source code, khai báo `HEALTHCHECK` và chạy `uvicorn` bằng `USER appuser`.
- **Tại sao image nhỏ hơn?** Loại bỏ hoàn toàn base image đầy đủ (`python:3.11`), trình biên dịch (`gcc`), headers (`libpq-dev`), apt cache và các file trung gian không cần thiết lúc runtime; đồng thời giảm bề mặt tấn công (attack surface).

**Kết quả đo thực tế bằng `docker images my-agent`:**

| Image | Tag | Kích thước đo được |
| --- | --- | ---: |
| `my-agent` | `develop` | **1.67 GB** (1670 MB) |
| `my-agent` | `advanced` | **265 MB** |
| **Chênh lệch** | | **Giảm 84.1%** (nhỏ hơn ~6.3 lần) |

### Exercise 2.4: Docker Compose stack (`02-docker/production/`)

**Sơ đồ kiến trúc các service:**

```text
Client
  │  HTTP :80
  ▼
Nginx (nginx:alpine, reverse proxy & load balancer)
  │  internal bridge network
  ▼
Agent (FastAPI + uvicorn :8000, không expose port ra host)
  ├──▶ Redis (redis:7-alpine :6379, session cache & rate limiting, volume redis_data)
  └──▶ Qdrant (qdrant/qdrant:v1.9.0 :6333, vector DB cho RAG, volume qdrant_data)
```

Các service giao tiếp qua mạng Docker bridge nội bộ `internal` theo tên service (`redis://redis:6379/0`, `http://qdrant:6333`); chỉ Nginx mở cổng `80` ra bên ngoài.

**Kết quả test thực tế qua Nginx (`http://localhost`):**

```http
-- GET http://localhost/health --
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":5.4,"version":"2.0.0","timestamp":"2026-11-26T08:28:08.853380"}

-- POST http://localhost/ask --
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
```

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 & So sánh `railway.toml` vs `render.yaml`

- **Public URL:** Xem chi tiết cấu hình, lệnh kiểm tra và ảnh chụp trong [DEPLOYMENT.md](DEPLOYMENT.md) *(cập nhật URL public sau khi kết nối tài khoản Railway/Render và deploy thư mục `06-lab-complete/`)*.

**So sánh `railway.toml` và `render.yaml`:**

| Tiêu chí | `railway.toml` (Railway) | `render.yaml` (Render Blueprint) |
| --- | --- | --- |
| **Định dạng & phạm vi** | TOML, cấu hình cho **1 service** (cách build, start command, healthcheck, restart policy) | YAML (Infrastructure as Code / Blueprint), khai báo được **cả stack nhiều service** (web service + Redis add-on) trong một file |
| **Cách build** | Chọn `builder = "DOCKERFILE"` hoặc `"NIXPACKS"`, trỏ `dockerfilePath` | Khai báo `runtime: docker` (hoặc `python`), `dockerfilePath`, `buildCommand` |
| **Biến môi trường & Secret** | Thường đặt qua Railway Dashboard hoặc CLI (`railway variables set`), không khai báo danh sách env trong `railway.toml` | Khai báo trực tiếp trong mục `envVars:` của `render.yaml`; hỗ trợ `generateValue: true` (tự sinh secret) và `sync: false` (nhập thủ công trên Dashboard) |
| **Region & Plan** | Cấu hình trên project/service settings của Dashboard | Khai báo tường minh `region`, `plan: free/starter`, `autoDeploy: true` trong file YAML |
| **Healthcheck & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries` | `healthCheckPath: /health` (Render tự quản lý restart khi healthcheck fail) |

### Exercise 3.3: Mô tả CI/CD pipeline GCP Cloud Run (`cloudbuild.yaml` & `service.yaml`)

Pipeline trong `03-cloud-deployment/production-cloud-run/cloudbuild.yaml` gồm 4 bước tuần tự (`waitFor`) khi push lên nhánh `main`:
1. **`test`**: chạy container `python:3.11-slim`, cài `requirements.txt` + `pytest` và chạy `pytest tests/`; nếu fail thì dừng pipeline.
2. **`build`**: build Docker image với layer cache (`--cache-from`) và gắn 2 tag `$COMMIT_SHA` và `latest`.
3. **`push`**: đẩy image đã gắn tag lên Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy`**: chạy `gcloud run deploy` triển khai image `$COMMIT_SHA` lên Cloud Run (`asia-southeast1`, `min-instances=1` tránh cold start, `max-instances=10`, 512Mi RAM / 1 CPU, nạp secret từ Secret Manager). File `service.yaml` là bản IaC (Knative Serving) mô tả cấu hình tương đương kèm `containerConcurrency: 80`, `livenessProbe` (`/health`) và `startupProbe` (`/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **Kiểm tra ở đâu?** Hàm dependency `verify_api_key` dùng `APIKeyHeader(name="X-API-Key", auto_error=False)` và được gắn vào `/ask` qua `Depends(verify_api_key)`.
- **Sai hoặc thiếu key:** thiếu header trả `401 Unauthorized`, sai key trả `403 Forbidden` (ở Part 6 chuẩn hóa cả hai trả `401`).
- **Rotate key:** đọc key từ biến môi trường (`AGENT_API_KEY`); để rotate không downtime, hỗ trợ danh sách key cũ + key mới trong thời gian chuyển tiếp rồi thu hồi key cũ.

**Output `curl -i` thực tế (Exercise 4.1):**

```http
-- Không có API key --
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

-- Có API key hợp lệ --
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

- **Algorithm trong `rate_limiter.py`:** Sliding Window Counter (dùng `deque` lưu timestamp của các request trong cửa sổ `window_seconds = 60`, loại bỏ timestamp cũ hơn `now - 60`).
- **Giới hạn:** `rate_limiter_user` = **10 requests/phút** (tài khoản `student`), `rate_limiter_admin` = **100 requests/phút** (tài khoản `admin` có giới hạn cao hơn dựa vào `role` trong JWT payload).

**Output `curl -i` thực tế với JWT token của `student` (đã che token):**

```http
-- Request 1 (Authorization: Bearer <REDACTED_JWT>) --
HTTP/1.1 200 OK
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY

{"question":"Explain JWT","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}

-- Vòng lặp gọi liên tiếp: Req 2..10 → HTTP 200, Req 11 → HTTP 429 --
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795680723
retry-after: 59
content-type: application/json

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

### Exercise 4.4: Cost Guard Implementation

- **Tại sao cần cả Rate Limit và Cost Guard?** Rate limit bảo vệ **tốc độ** (số request/phút để chống spam/DDoS), nhưng một request LLM có prompt/output rất dài vẫn có thể tốn rất nhiều tiền. Cost guard bảo vệ **ngân sách (tiền)** theo tổng chi phí token tích lũy.
- **Cách triển khai với Redis (đã áp dụng ở Part 6 `app/cost_guard.py`):**
  1. Dùng key Redis theo chu kỳ ngày/tháng (vd `cost:daily:YYYY-MM-DD` hoặc `budget:{user_id}:{YYYY-MM}`).
  2. Trước khi gọi LLM (`check_budget`): đọc tổng chi phí hiện tại từ Redis; nếu `>= budget` thì chặn ngay bằng HTTP `402 Payment Required`.
  3. Sau khi gọi LLM (`record_cost`): tính chi phí `(input_tokens / 1000) * PRICE_INPUT_PER_1K + (output_tokens / 1000) * PRICE_OUTPUT_PER_1K`, cộng dồn nguyên tử bằng `INCRBYFLOAT` và đặt `EXPIRE` để tự dọn key khi sang chu kỳ mới.

---

## Part 5: Scaling & Reliability

### Exercise 5.1 & 5.2: Health Checks & Graceful Shutdown (`05-scaling-reliability/develop/app.py`)

- **Liveness (`/health`) vs Readiness (`/ready`):**
  - `/health` kiểm tra process còn sống hay không (luôn trả `200` khi process hoạt động, không phụ thuộc Redis). Nếu fail → orchestrator **restart** container.
  - `/ready` kiểm tra instance đã sẵn sàng nhận traffic chưa (đã khởi động xong, không đang shutdown, kết nối được Redis/DB). Nếu fail → trả `503` để load balancer **tạm ngưng route traffic** tới instance này nhưng không restart.
- **Graceful shutdown:** khi nhận `SIGTERM`, chuyển cờ `_is_ready = False`, dừng nhận kết nối mới, đợi các request in-flight hoàn thành (tối đa `timeout_graceful_shutdown`), đóng kết nối Redis/DB rồi thoát với exit code `0`.

### Exercise 5.3 – 5.5: Stateless Design & Load Balancing (`05-scaling-reliability/production/`)

- **Tại sao state trong RAM bị hỏng khi scale ngang?** Mỗi container instance có bộ nhớ RAM riêng. Khi chạy 3 instance sau Nginx round-robin, request 1 vào `instance-1` lưu session vào RAM của `instance-1`, request 2 vào `instance-2` sẽ không thấy lịch sử hội thoại.
- **Giải pháp:** chuyển toàn bộ session/history sang **Redis** dùng chung (`session:{session_id}` với TTL 3600s).

**Kết quả chạy thực tế `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py`:**

```text
Session ID: 866ff23f-f23a-4bbe-8c9a-7a7dbf494784

Request 1: [instance-91e9eb]  Q: What is Docker?
Request 2: [instance-a44b1d]  Q: Why do we need containers?
Request 3: [instance-2a69f7]  Q: What is Kubernetes?
Request 4: [instance-91e9eb]  Q: How does load balancing work?
Request 5: [instance-a44b1d]  Q: What is Redis used for?

Total requests: 5
Instances used: {'instance-2a69f7', 'instance-a44b1d', 'instance-91e9eb'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

Nginx đã phân tán 5 request đều qua cả 3 instance (`instance-91e9eb`, `instance-a44b1d`, `instance-2a69f7`), và toàn bộ 10 message (5 lượt hỏi–đáp) vẫn giữ nguyên vẹn nhờ lưu trong Redis.

---

## Part 6: Final Project (`06-lab-complete/`)

Kết quả chạy `python check_production_ready.py` (chế độ đầy đủ, có Docker) trong thư mục `06-lab-complete/`:

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

Một số thông số đo được từ script chấm:
- Docker image size: **68 MB** (< 500 MB, multi-stage `python:3.11-slim`, user non-root `appuser`).
- Rate limiting: trả `429` sau đúng 5 request thành công (`RATE_LIMIT_PER_MINUTE=5`) và vẫn giữ trạng thái `429` sau khi restart agent (state lưu trong Redis).
- Readiness: `/ready` trả `200` khi có Redis và trả `503` khi mất kết nối Redis (trong khi `/health` vẫn `200`).
- Graceful shutdown: nhận `SIGTERM` khi đang có request in-flight → request vẫn trả `200`, process thoát với exit code `0`; `docker stop` hoàn tất trong **0.6s** (< 10s).

---

## AI Log

| Thời điểm | Hỏi AI việc gì | Nhận được gì | Cách tự sửa & tự kiểm tra |
| --- | --- | --- | --- |
| Part 1–5 | Giải thích yêu cầu từng bài tập, cách chạy ví dụ trên macOS và cấu trúc câu trả lời | Hướng dẫn lệnh chạy cụ thể theo lưu ý K5 (`-p` cho docker compose, `/auth/token`, query param cho bản develop) | Tự chạy toàn bộ server local, `docker build`, `docker compose`, `curl -i`, `test_stateless.py` trên máy và ghi lại số liệu thật (1.67 GB vs 265 MB, output 401/200/429, 3 instance ID) |
| Part 6 | Gợi ý hoàn thiện các `TODO` trong `06-lab-complete/` (`config.py`, `auth.py`, `rate_limiter.py`, `cost_guard.py`, `redis_client.py`, `main.py`, `Dockerfile`, `docker-compose.yml`, `railway.toml`, `render.yaml`) | Thiết kế sliding window Redis sorted set, cost guard `INCRBYFLOAT`, `JsonFormatter`, `SIGTERM` chaining, Dockerfile multi-stage non-root | Tự chạy `python check_production_ready.py` chế độ đầy đủ có Docker và xác minh đạt `PASS 12/12 · 43/43 checks passed` (image 68 MB, `docker stop` 0.6s) |
| Part 7 | Hỗ trợ viết metric `agent_question_length_chars`, bổ sung 2 entry `KNOWLEDGE_BASE` (`hpa`, `jwt`), viết GitHub Actions CI job `.github/workflows/eval.yml`, và tổng hợp báo cáo | Đoạn code Histogram metric, 2 entry KB cho `scaling-03` và `security-02`, cấu trúc workflow CI | Tự chạy toàn bộ `load_test.py`, `eval/run_eval.py` (đạt 23/23, 0 regression), `promtool test rules`, Locust headless scale 1 vs 3, thí nghiệm alert firing, và đối chiếu toàn bộ số trong `BENCHMARK_REPORT.md` khớp 100% file JSON/CSV |
