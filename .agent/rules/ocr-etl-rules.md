---
trigger: always_on
---

# Quy tắc cho AI Agent: ocr-etl-pipeline

Quy tắc này áp dụng cho Kiro IDE, Google Antigravity và mọi AI agent. Khi xung đột, quy tắc ở đây ưu tiên hơn tài liệu cũ hoặc thói quen cá nhân của agent.

## 1. Kiến trúc Client–Server & Backend 4 tầng (Layered Architecture)
- **Backend 4 tầng (`src/`)**: Luồng phụ thuộc một chiều `presentation` -> `application` -> `domain` <- `infrastructure` (nối qua composition root `src/bootstrap.py`).
- **UI Client độc lập (`ui/`)**: Ứng dụng Streamlit đặt tách biệt ngoài `src/`, chỉ giao tiếp với Backend qua **HTTP RESTful API (`httpx`)**, tuyệt đối không import `src.*` hay chạm trực tiếp vào DB/file dữ liệu.

| Thành phần | Được phép | Cấm |
| :--- | :--- | :--- |
| `src/domain/` | Logic nghiệp vụ thuần Python (`dataclasses`, `datetime`, `re`, `typing`) | Import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `fastapi`, `streamlit`, `httpx`. Không I/O. |
| `src/application/` | Điều phối use case / pipeline qua `typing.Protocol` (`ports.py`), gọi `domain` | SQL thuần, code FastAPI/HTTP, code UI Streamlit, import `src.infrastructure` |
| `src/infrastructure/` | Nơi DUY NHẤT đọc/ghi file (qua `PathGuard`), gọi OpenCV/Tesseract, đọc YAML, truy vấn PostgreSQL | Chứa quy tắc nghiệp vụ, code FastAPI hay Streamlit |
| `src/presentation/` | `api/` (FastAPI RESTful routers, Pydantic schemas) và `cli/` (argparse batch); chỉ gọi `application/` | Tự xử lý logic làm sạch, gọi DB trực tiếp, import `src.infrastructure` hoặc `streamlit` |
| `ui/` | Giao diện Streamlit, gọi REST API của Backend qua `httpx` (`API_BASE_URL`) | Import bất kỳ mô-đun nào trong `src.*`, gọi DB trực tiếp, đọc/ghi trực tiếp `data/` |

## 2. An toàn dữ liệu (Immutability)
- TUYỆT ĐỐI cấm ghi đè, sửa hoặc xóa file trong `data/raw/`, gồm `data/raw/ocr_images/` và `data/raw/etl_sources/`.
- Kết quả xử lý ghi vào `data/processed/` hoặc `data/reports/` (mọi thao tác ghi ở `infrastructure` bắt buộc đi qua `PathGuard`).
- Chỉ dùng dữ liệu giả lập có watermark mẫu. Không dùng hóa đơn hoặc dữ liệu khách hàng thật.

## 3. Cơ sở dữ liệu & Quy ước đặt tên
- Dùng **PostgreSQL** thông qua driver thống nhất **`psycopg` v3** (truy vấn tham số hóa `%s`, có `connect_timeout`). KHÔNG dùng SQLite hay trộn ORM khác.
- 3 schema: `ocr`, `staging`, `clean`.
- Không dùng mã đề tài (`B04`, `C02`) trong tên thư mục, tên file, code, config, API path hay schema DB; chỉ dùng tên nghiệp vụ `ocr`, `etl`, `staging`, `clean`.
- Cột `raw` trong bảng `clean.rejects` và `raw_payload` trong `staging.staging_transactions` có kiểu `JSONB`.
- DDL nằm ở `src/infrastructure/persistence/schema.sql`.

## 4. Quy tắc nghiệp vụ lõi
- Khóa duy nhất giao dịch: `(branch_id, txn_id)`.
- Ngày chuẩn ISO `YYYY-MM-DD`.
- Nạp nguyên tử: dùng `TRANSACTION`, lỗi thì `ROLLBACK`.
- Lũy đẳng: chạy lại trên cùng đầu vào và cấu hình không nhân đôi dữ liệu.
- Cân bằng: `input_count = accepted + rejected + duplicates`.

## 5. Chuẩn kết nối API, Cấu hình & CI
- **RESTful API (`src/presentation/api/`)**: Cung cấp `GET /health` và các endpoint có phiên bản dưới `/api/v1/{ocr,etl,reconciliation}`. Ánh xạ ngoại lệ miền sang HTTP status chuẩn (`400`, `404`, `409`, `422`, `503`). Kiểm thử API bằng `fastapi.testclient.TestClient`.
- **Biến môi trường chuẩn (`.env.example`)**:
  - `DATABASE_DSN`: URI kết nối PostgreSQL runtime cho cả 3 schema.
  - `TEST_DATABASE_DSN`: URI kết nối PostgreSQL riêng cho `pytest` tích hợp & E2E.
  - `API_BASE_URL`: Địa chỉ FastAPI cho `ui/` kết nối (mặc định `http://127.0.0.1:8000`).
  - Cấm hardcode mật khẩu hoặc DSN trong code/YAML.
- **Chiến lược CI 2 lớp (chống "CI xanh giả")**:
  - `pytest tests/unit`: Phải chạy pass 100% không cần Docker PostgreSQL hay Tesseract (dùng Fake/InMemory ports, `TestClient` và `httpx.MockTransport`).
  - `pytest tests/integration tests/e2e`: Ở máy local được phép `skip` khi chưa có `TEST_DATABASE_DSN` hoặc Tesseract; nhưng **khi `CI=true` thì cấm skip** (thiếu dịch vụ phải `FAIL` ngay).
- **Chuẩn CLI Exit Code**: `0` = thành công, `1` = lỗi dữ liệu/đối soát trong lô, `2` = lỗi cấu hình hoặc hạ tầng (DB/OCR/file nguồn).

## 6. Kiểm thử và bàn giao
- Mọi thay đổi logic phải kèm `pytest` và `pytest` phải pass trước khi kết thúc task.
- Sau mỗi phiên, cập nhật ngắn gọn `.ai-context.md` (đã làm gì, trạng thái, việc tiếp theo).

## 7. Nguyên tắc tự vấn trước khi viết code
Trước khi viết hoặc sửa code, AI phải tự kiểm tra ngầm 6 câu hỏi (chỉ cảnh báo và đề xuất refactor nếu phát hiện vi phạm):
1. Logic này đã nằm đúng nơi (`domain` / `application` / `infrastructure` / `presentation/{api,cli}` / `ui`) chưa?
2. Có import nào đi ngược luồng 4 tầng, để `ui/` import trực tiếp `src.*`, hoặc đụng vào `data/raw/` không?
3. Giải pháp này có dễ viết `pytest` độc lập ở `tests/unit` (không cần bật DB/Tesseract/server thật) không?
4. `presentation/api` có đang trao đổi JSON/Pydantic sạch từ DTO `dataclass` của `application` và `ui/` chỉ gọi HTTP API thay vì ôm DB session/dữ liệu thô không?
5. Thời gian đã dùng chuẩn UTC (`datetime.now(timezone.utc)`) cho log/audit và ISO `YYYY-MM-DD` cho ngày nghiệp vụ chưa?
6. Thao tác DB đã bọc `TRANSACTION` (`ROLLBACK` khi lỗi), đảm bảo lũy đẳng và giữ cân bằng `input_count = accepted + rejected + duplicates` chưa, đồng thời giải pháp đã tối giản (KISS) chưa?

## 8. Giải thích luồng trực quan sau khi code (Visual Flow Output)
Sau khi hoàn thành các task code không tầm thường (thêm/sửa use case, pipeline OCR/ETL, API router, truy vấn DB — bỏ qua chỉnh sửa nhỏ):
- Trình bày trực tiếp trong khung chat (KHÔNG tạo thêm file `.md`/`.html` phụ để lưu sơ đồ, ngoại trừ việc cập nhật `.ai-context.md` theo quy tắc 6).
- Bám sát code thực tế vừa viết, không bịa nhánh thực thi.
- Cấu trúc phản hồi cuối:
  1. **Tóm tắt triển khai** (ngắn gọn).
  2. **Call & Data Flow**: chuỗi gọi hàm từ điểm vào (CLI / API / UI) đến kết quả và dữ liệu đi qua các tầng.
  3. **Execution Flow**: 1 sơ đồ `mermaid` (`flowchart TD` hoặc `LR`) thể hiện bước xử lý, rẽ nhánh lỗi/reject, DB transaction.
  4. **Kết quả `pytest`**.
