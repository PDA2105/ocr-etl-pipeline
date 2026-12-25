---
trigger: always_on
---

# Quy tắc cho AI Agent: ocr-etl-pipeline

Nguồn: `docs/pttk_b04_c02_postgresql.md`. Quy tắc này áp dụng cho Kiro IDE, Google Antigravity và mọi AI agent. Khi xung đột, quy tắc ở đây ưu tiên hơn thói quen cá nhân của agent.

## 1. Kiến trúc 4 tầng (Layered Architecture)
Luồng phụ thuộc một chiều: `presentation` -> `application` -> `domain` <- `infrastructure`.

| Tầng | Được phép | Cấm |
| :--- | :--- | :--- |
| `src/domain/` | Logic nghiệp vụ thuần Python (`dataclasses`, `datetime`, `re`) | Import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `streamlit`. Không I/O. |
| `src/application/` | Điều phối use case / pipeline, gọi `domain` và các cổng của `infrastructure` | SQL thuần, code UI Streamlit |
| `src/infrastructure/` | Nơi DUY NHẤT được đọc/ghi file, gọi OpenCV/Tesseract, đọc YAML, truy vấn PostgreSQL | Chứa quy tắc nghiệp vụ |
| `src/presentation/` | Chỉ nhận input (Streamlit, CLI) và gọi `application/` | Tự xử lý logic làm sạch, gọi DB trực tiếp |

## 2. An toàn dữ liệu (Immutability)
- TUYỆT ĐỐI cấm ghi đè, sửa hoặc xóa file trong `data/raw/`, gồm `data/raw/b04_images/` và `data/raw/c02_sources/`.
- Kết quả xử lý ghi vào `data/processed/` hoặc `data/reports/`.
- Chỉ dùng dữ liệu giả lập. Không dùng hóa đơn hoặc dữ liệu khách hàng thật.

## 3. Cơ sở dữ liệu
- Dùng **PostgreSQL**. KHÔNG dùng SQLite.
- 3 schema: `b04_ocr`, `c02_staging`, `c02_clean`.
- Cột `raw` trong bảng `rejects` có kiểu `JSONB`.
- DDL nằm ở `src/infrastructure/persistence/schema.sql`.

## 4. Quy tắc nghiệp vụ lõi
- Khóa duy nhất giao dịch: `(branch_id, txn_id)`.
- Ngày chuẩn ISO `YYYY-MM-DD`.
- Nạp nguyên tử: dùng `TRANSACTION`, lỗi thì `ROLLBACK`.
- Lũy đẳng: chạy lại trên cùng đầu vào và cấu hình không nhân đôi dữ liệu.
- Cân bằng: `input_count = accepted + rejected + duplicates`.

## 5. Kiểm thử và bàn giao
- Mọi thay đổi logic phải kèm `pytest` và `pytest` phải pass trước khi kết thúc task.
- Sau mỗi phiên, cập nhật ngắn gọn `.ai-context.md` (đã làm gì, trạng thái, việc tiếp theo).
