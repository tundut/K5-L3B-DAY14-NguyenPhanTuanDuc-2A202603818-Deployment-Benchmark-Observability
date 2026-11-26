# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây được đo trực tiếp từ `reports/*.json`, `benchmark-results/*.csv`, log container và screenshot trong `screenshots/`.

**Họ tên:** Nguyen Phan Tuan Duc (MSSV: 2A202603818)  
**Ngày chạy:** 2026-11-26  
**Môi trường:** macOS (Apple Silicon), Docker Desktop 29.7.2 (10 CPU / 8 GB RAM), Python 3.11.17

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
| --- | --- | --- |
| p95 latency `/ask` | < 500 ms | Đảm bảo 95% người dùng nhận phản hồi mượt (< 0.5s), vừa đủ chứa latency cơ bản của mock LLM + retrieval (~190–230ms) nhưng vẫn bắt được khi hệ thống quá tải hoặc tỷ lệ slow request tăng cao |
| Error rate `/ask` | < 2.0 % | Cho phép sai số nhỏ từ lỗi upstream ngẫu nhiên (`MOCK_ERROR_RATE=0.01`), nhưng phát hiện sớm sự cố hàng loạt |
| Accuracy trên golden dataset | ≥ 85 % (mục tiêu sau sửa KB: 100 %) | Chặn merge/deploy nếu chất lượng câu trả lời giảm sút hoặc xuất hiện regression trên 23 câu hỏi chuẩn |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2, 300 requests, `MOCK_SLOW_RATE=0.03`)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 4.23 | 189.6 | 219.9 | 1702.6 | 0.67% | ✅ PASS |
| 10 | 36.43 | 188.6 | 219.6 | 1696.5 | 0.33% | ✅ PASS |
| 50 | 110.21 | 189.2 | 228.1 | 1696.6 | 2.00% | ✅ PASS |
| 100 | 46.10 | 655.0 | 4326.3 | 4764.1 | 0.67% | ❌ FAIL |

**Nhận xét:** RPS **không** tăng tuyến tính mãi theo concurrency. Từ concurrency 1 → 10 → 50, RPS tăng mạnh (4.23 → 36.43 → 110.21 req/s) vì endpoint dùng `async/await` nên nhiều request chờ I/O song song được trên event loop. Tuy nhiên tới concurrency = 100, single-process uvicorn/event loop và connection backlog bắt đầu bão hòa (saturation), request phải xếp hàng chờ → p50 tăng lên 655ms, p95 vọt lên 4326.3ms (vi phạm SLO 500ms) và RPS tụt xuống 46.10 req/s.

### 2.2 Tail latency (agent v2, 300 requests, concurrency = 20)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
| --- | ---: | ---: | ---: |
| 0 | 188.7 | 214.1 | 219.6 |
| 0.03 (mặc định) | 229.6 | 220.3 | 1688.9 |
| 0.1 | 349.9 | 1687.7 | 1705.8 |

**Nhận xét:** **p99** (và **p95** khi tỷ lệ chậm vượt 5%) là chỉ số nhạy nhất với request chậm:
- Khi `MOCK_SLOW_RATE` tăng từ `0` → `0.03`, `avg` chỉ tăng nhẹ từ `188.7ms` lên `229.6ms` (+40.9ms), nhưng `p99` nhảy vọt gần 8 lần từ `219.6ms` lên `1688.9ms`.
- Khi `MOCK_SLOW_RATE = 0.1` (> 5% request chậm), `avg` mới là `349.9ms` (vẫn dưới 500ms), nhưng `p95` đã vọt lên `1687.7ms` (vi phạm SLO).
- Vì vậy **SLO không nên đặt theo average**: trung bình cộng bị kéo xuống bởi đa số request nhanh và che giấu hoàn toàn trải nghiệm tệ của nhóm tail users.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 (`eval_v1.json`) | Agent v2 (`eval_v2.json`) | Agent v2 sau sửa KB (`eval_v2_fixed.json`) |
| --- | ---: | ---: | ---: |
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 57.9 | 108.8 | 113.7 |
| Tổng cost (USD) | $0.000415 | $0.000757 | $0.000790 |
| Cost / câu đúng (USD) | $0.00041535 | $0.00003607 | $0.00003436 |
| Quality gate | ❌ FAIL | ✅ PASS (≥ 80%, 0 regression) | ✅ PASS (≥ 100%, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách sửa (trong `utils/mock_llm.py`, giữ nguyên `golden_dataset.jsonl`):**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
| --- | --- | --- |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry `["jwt"]` vào `KNOWLEDGE_BASE` giải thích sự khác biệt giữa API key và JWT (token có chữ ký số, chứa thông tin user và thời điểm hết hạn) |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry `["hpa", "kubernetes", "autoscal"]` vào `KNOWLEDGE_BASE` mô tả Kubernetes HPA scale pod dựa trên CPU, memory hoặc custom metrics |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
- Agent v2 bổ sung bước retrieval (RAG) nên prompt dài hơn → `avg tokens/câu` tăng gần gấp đôi (`57.9` → `108.8` → `113.7`), `tổng cost` tăng ~1.9× (`$0.000415` → `$0.000790`) và latency p95 tăng thêm ~20–27ms cho bước tìm tài liệu.
- Đổi lại, accuracy tăng vọt từ `4.3%` lên `91.3%` (và `100%` sau khi bổ sung KB). Xét trên **cost / câu trả lời đúng**, v2 (`$0.00003436`) **rẻ hơn ~12 lần** so với v1 (`$0.00041535`), chứng minh trade-off RAG hoàn toàn xứng đáng.

**Quality gate trong CI (Exercise 7.3):**
- Đã cấu hình workflow [.github/workflows/eval.yml](.github/workflows/eval.yml) chạy tự động trên mỗi `pull_request`.
- `eval/run_eval.py --min-accuracy 0.85` trả về **exit code `0`** khi đạt ngưỡng và không có regression, hoặc **exit code `1`** khi không đạt. GitHub Actions coi bước trả exit code khác 0 là **FAIL**, qua đó tự động chặn merge PR khi chất lượng agent đi xuống.

---

## 4. Observability stack (production)

### 4.1 Screenshot & Exercise 7.4

- [x] Dashboard Grafana khi đang có tải: [screenshots/grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger: [screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger: [screenshots/jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ≥ 2 alert đang **firing**: [screenshots/prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png)

**Trả lời Exercise 7.4:**
1. **Khoảng cách giữa `avg` và `p95`/`p99` trên Grafana:** Khi chạy tải ổn định (`MOCK_SLOW_RATE=0.03`), `p50` ~190ms, `avg` ~220–240ms, `p95` ~230ms nhưng `p99` lên tới ~1.7–1.8s. Khoảng cách lớn giữa `avg` và `p99` phản ánh rõ hiện tượng tail latency (~3% request bị chậm thêm 1500ms).
2. **Phân phối traffic theo instance:** Nginx dùng `server agent:8000 resolve;` kết hợp Docker DNS nên tự động phát hiện các replica và chia đều tải round-robin giữa các instance.
3. **Vì sao `input tokens/s` lớn hơn `output tokens/s`?** Với agent v2 (RAG), mỗi prompt gửi lên LLM bao gồm `SYSTEM_PROMPT` + tài liệu context đã retrieve + câu hỏi người dùng (trung bình ~75–81 input tokens), trong khi câu trả lời ngắn gọn chỉ ~35–46 output tokens.
4. **`curl http://localhost:8080/metrics` trả về gì và vì sao?** Trả về **`HTTP 404 Not Found`** vì trong `nginx/nginx.conf` có rule `location = /metrics { return 404; }`. `/metrics` chỉ được Prometheus scrape trong mạng Docker nội bộ (`obs_net`), không public ra ngoài để tránh lộ thông tin nội bộ (route, lưu lượng, phiên bản, chi phí).

### 4.2 Thí nghiệm "phá hệ thống"

*(Đã chạy unit test alert rules bằng `promtool test rules /p/alert_rules_test.yml` — PASS trước khi chạy chaos).*

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| --- | --- | --- | --- | --- |
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | **~90 giây** (`for: 1m` + chu kỳ scrape/eval 15s) | Error rate (Golden Signals) & Requests/s theo status code (503) |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | **~135 giây** (`for: 2m` + chu kỳ eval 15s; chuyển `pending` ngay sau ~15s) | Latency p95 (Golden Signals) & Latency /ask p50/p95/p99 |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` | **~10 giây** (khi đang có tải trước đó vượt ngưỡng `$2/giờ`, rule `for: 2m` đã tích lũy đủ) | Cost burn rate (USD/giờ) & LLM latency p95 theo model |
| D | `docker pause` 1 instance (`agent-2`) | `AgentInstanceDown` | **~50 giây** (`for: 30s` + chu kỳ scrape/eval) | Instances up (Golden Signals) & Requests/s theo instance |
| E | `AGENT_VERSION=v1` | Không có alert nào firing | N/A | Retrieval hit ratio giảm về 0, Tokens/s giảm, bảng `agent_info` đổi sang `v1` |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**
- Các alert hạ tầng (error rate, latency, CPU, instance up) vẫn hoàn toàn xanh khi đổi sang `v1` vì HTTP vẫn trả `200` và thậm chí còn nhanh hơn, rẻ hơn.
- Để phát hiện suy giảm chất lượng trên production cần: (1) **CI quality gate** chạy golden dataset eval trước mỗi lần deploy, (2) **Online eval / LLM-as-judge** chấm mẫu định kỳ trên traffic thật, (3) **Alert trên business/RAG metrics** (vd `retrieval_hit_ratio` tụt đột ngột về 0 hoặc feedback tiêu cực từ người dùng tăng).

**Phân tích thêm về thí nghiệm D (`docker pause`):**
- Dùng `docker pause` thay vì `docker stop` vì Prometheus discovery qua DNS (`dns_sd_configs`): container bị `stop` biến mất khỏi DNS nên Prometheus không báo `up == 0`, còn container bị `pause` vẫn có DNS record nhưng không phản hồi scrape → `up == 0` và kích hoạt `AgentInstanceDown`.
- Lỗi `504 Gateway Timeout` khi Nginx chờ instance bị pause quá `proxy_read_timeout` không xuất hiện trên metric error rate của agent vì request chưa bao giờ được agent xử lý xong; do đó production cần giám sát thêm ở tầng Nginx/LB hoặc synthetic probe từ bên ngoài.

### 4.3 Debug bằng trace

Trace chậm được chọn từ Jaeger ([screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)):

- `trace_id`: `a5e8516ff0c052f4fba8198b616356c8`
- Tổng thời gian: `1721.3 ms` (~`1.7s` trên Jaeger UI; `agent.retrieve_context` chỉ mất `24.1 ms`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (`1694.9 ms`, `98.5%` tổng thời gian request)
- Dòng log tương ứng (grep từ `docker compose -p k5-day14-observability logs agent | grep a5e8516ff0c052f4fba8198b616356c8`):

```json
{"ts": "2026-11-26T10:55:40.700092+00:00", "level": "INFO", "service": "observable-agent", "instance": "de71f9297c2d", "event": "llm_call", "trace_id": "a5e8516ff0c052f4fba8198b616356c8", "span_id": "c9105d65bd1654a4", "request_id": "34d5ca023712", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 76, "output_tokens": 39, "cost_usd": 3.5e-05, "llm_ms": 1694.9}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu trích trực tiếp từ [benchmark-results/scale_1_stats.csv](benchmark-results/scale_1_stats.csv) và [benchmark-results/scale_3_stats.csv](benchmark-results/scale_3_stats.csv) (dòng `POST /ask`; trong ngoặc là `Aggregated` gồm cả `GET /health`):

| Số instance | RPS (`POST /ask`) | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 59.86 (Agg: 65.66) | 190 | 230 | 1700 | 71 / 7142 (0.99%) |
| 3 | 59.25 (Agg: 65.49) | 200 | 230 | 1700 | 58 / 7072 (0.82%) |

**Giải thích kết quả:** Scale từ 1 lên 3 instance gần như **không làm thay đổi RPS (~59–60 req/s) hay p95 (230ms) / p99 (1700ms)** vì:
1. Ở mức 100 Locust user có `wait_time = between(0.5, 2.0)` (~1.25s nghỉ giữa các request), tốc độ sinh tải của client chỉ vào khoảng ~60–65 req/s — 1 instance async FastAPI đã đủ sức xử lý mà chưa bị nghẽn CPU.
2. **Nút thắt latency nằm ở upstream LLM (`chat mock-llm-small`)**: mỗi lời gọi LLM tốn cố định ~120–180ms + tail latency 1500ms (~3% request), chiếm > 95% thời gian xử lý. Tăng số container agent giúp tăng khả năng chịu tải đồng thời (horizontal capacity) và tính sẵn sàng (HA khi 1 instance lỗi), nhưng **không thể giảm latency của chính upstream LLM** — để giảm latency LLM cần caching (semantic cache), chọn model nhanh hơn, streaming hoặc giảm độ dài prompt.

---

## 6. Kết luận

- **3 điều học được về benchmark & observability:**
  1. **Percentile quan trọng hơn average:** Chỉ số trung bình che giấu tail latency; SLO phải đặt theo p95/p99 và error rate.
  2. **Chất lượng phải được đo tự động bằng eval & quality gate:** Metric hạ tầng xanh không đồng nghĩa agent trả lời đúng — cần golden dataset + so sánh baseline trong CI để chặn regression và tối ưu `cost / câu đúng`.
  3. **Liên kết 3 trụ cột Metrics – Traces – Logs:** Dashboard Grafana phát hiện bất thường → Jaeger khoanh vùng đúng span gây chậm/lỗi → `trace_id` truy ngược dòng log JSON chi tiết trong vài giây.
- **Metric / alert cần thêm khi đưa agent lên production thật:**
  - **TTFT (Time To First Token)** và **tokens/giây** khi dùng streaming để đo trải nghiệm cảm nhận thực tế.
  - **Retrieval hit ratio** & **online quality score (LLM-as-judge / user thumbs-down rate)** để cảnh báo sớm lỗi chất lượng như thí nghiệm E.
  - **Nginx / Load Balancer 5xx & 504 rate** kết hợp **synthetic health check** từ bên ngoài để phát hiện trường hợp instance treo mà metric nội bộ không ghi nhận được.
  - **Redis latency & rate-limit 429 / cost-guard 402 rate** để phát hiện sớm hành vi lạm dụng hoặc người dùng chạm trần ngân sách.
