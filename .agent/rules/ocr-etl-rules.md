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

## 6. Nguyên tắc tự vấn trước khi viết code
Trước khi viết hoặc sửa code, AI phải tự kiểm tra ngầm 6 câu hỏi (chỉ cảnh báo và đề xuất refactor nếu phát hiện vi phạm):
1. Logic này đã nằm đúng tầng (`domain` / `application` / `infrastructure` / `presentation`) chưa?
2. Có import nào đi ngược luồng `presentation -> application -> domain <- infrastructure` hoặc đụng vào `data/raw/` không?
3. Giải pháp này có dễ viết `pytest` độc lập (không cần bật DB/UI cho `domain`) không?
4. Tầng `presentation` (Streamlit/CLI) có đang nhận DTO/`dataclass` sạch thay vì ôm DB session hay dữ liệu thô chưa xử lý không?
5. Thời gian đã dùng chuẩn UTC (`datetime.now(timezone.utc)`) cho log/audit và ISO `YYYY-MM-DD` cho ngày nghiệp vụ chưa?
6. Thao tác DB đã bọc `TRANSACTION` (`ROLLBACK` khi lỗi), đảm bảo lũy đẳng và giữ cân bằng `input_count = accepted + rejected + duplicates` chưa, đồng thời giải pháp đã tối giản (KISS) chưa?

## 7. Giải thích luồng trực quan sau khi code (Visual Flow Output)
Sau khi hoàn thành các task code không tầm thường (thêm/sửa use case, pipeline OCR/ETL, truy vấn DB — bỏ qua chỉnh sửa nhỏ):
- Trình bày trực tiếp trong khung chat (KHÔNG tạo thêm file `.md`/`.html` phụ để lưu sơ đồ, ngoại trừ việc cập nhật `.ai-context.md` theo quy tắc 5).
- Bám sát code thực tế vừa viết, không bịa nhánh thực thi.
- Cấu trúc phản hồi cuối:
  1. **Tóm tắt triển khai** (ngắn gọn).
  2. **Call & Data Flow**: chuỗi gọi hàm từ điểm vào đến kết quả và dữ liệu đi qua các tầng.
  3. **Execution Flow**: 1 sơ đồ `mermaid` (`flowchart TD` hoặc `LR`) thể hiện bước xử lý, rẽ nhánh lỗi/reject, DB transaction.
  4. **Kết quả `pytest`**.
