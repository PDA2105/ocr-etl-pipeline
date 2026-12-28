from __future__ import annotations

import argparse
import csv
import io
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.domain.ocr.models import LabelRecord, QualityType, SplitSet, TemplateId
from src.infrastructure.config.settings_loader import SettingsError, load_ocr_settings

WATERMARK_TEXT = "MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN"

LABELS_CSV_COLUMNS: tuple[str, ...] = (
    "doc_id",
    "file_name",
    "template_id",
    "split_set",
    "quality_type",
    "invoice_no",
    "date",
    "vendor",
    "total_vnd",
)

FontStyle = Literal["sans", "serif", "mono"]
DataCase = Literal[
    "clean_standard",
    "dirty_recoverable",
    "error_negative_amount",
    "error_corrupted_amount",
    "error_wrong_sum",
    "error_bad_date",
]
DegradationMode = Literal[
    "none",
    "skew_grain",
    "blur_defocus",
    "font_dropout_streak",
    "jpeg_low_res",
]

_B2B_VENDORS: tuple[str, ...] = (
    "Công ty TNHH Thương mại Sao Mai",
    "Công ty Cổ phần Phân phối Ánh Dương",
    "Công ty TNHH Thực phẩm Đồng Xanh",
    "Công ty TNHH Thiết bị Văn phòng Hòa Phát",
    "Công ty Cổ phần Kho vận Miền Bắc, Chi nhánh Hà Nội",
    "Công ty TNHH Nước giải khát Thanh Bình",
    "Công ty Cổ phần Bao bì Hoàng Gia",
    "Công ty TNHH Vật tư Bán lẻ Tân Tiến",
    "Công ty TNHH Điện máy & Linh kiện Hải Hà",
    "Công ty Cổ phần Dược mỹ phẩm Thảo Nguyên",
    "Công ty TNHH Nông sản Sạch Cao Nguyên, Kho số 2",
    "Công ty Cổ phần Giấy & Văn phòng phẩm Đông Đô",
    "Công ty TNHH Vận tải Tiếp vận Trường Sơn",
    "Công ty Cổ phần Thiết bị Siêu thị Việt Hưng",
    "Công ty TNHH Nhựa gia dụng Bình Minh",
    "Công ty Cổ phần Thực phẩm Đông lạnh Nam Việt",
)

_POS_VENDORS: tuple[str, ...] = (
    "Cửa hàng Bách hóa Minh Tâm, Quận 1",
    "Siêu thị Mini Gia Đình Việt",
    "Cửa hàng Văn phòng phẩm Trí Tuệ",
    "Đại lý Gia dụng Hùng Cường",
    "Cửa hàng Thực phẩm Sạch An Nhiên",
    "Shop Phụ kiện & Thiết bị Số Hoàng Long",
    "Cửa hàng Tiện lợi Sao Việt, Cơ sở 2",
    "Đại lý Đồ uống & Bánh kẹo Phú Quý",
    "Nhà sách & Quà tặng Phương Nam, Chi nhánh 3",
    "Cửa hàng Điện nước & Kim khí Thành Đạt",
    "Tiệm Tạp hóa Tổng hợp Cô Ba",
    "Cửa hàng Hóa mỹ phẩm Hương Sen",
    "Đại lý Gạo & Lương thực Miền Tây",
    "Shop Đồ dùng Nhà bếp Minh Châu",
    "Cửa hàng Vật tư Đóng gói Tín Phát, Quận Tân Bình",
    "Siêu thị Tiện ích 24h Thanh Xuân",
)

# 48 mặt hàng/dịch vụ với đơn giá lẻ đa dạng (tránh trùng lặp tổng tiền)
_ITEM_CATALOG: tuple[tuple[str, int], ...] = (
    ("Thùng giấy in nhiệt K80 (100 cuộn)", 465000),
    ("Hộp mực in laser đen HP-85A", 328000),
    ("Thùng nước khoáng thiên nhiên 24 chai", 118000),
    ("Kệ sắt trưng bày hàng 4 tầng", 875000),
    ("Đầu đọc mã vạch tia laser USB", 692000),
    ("Cuộn túi đựng hàng sinh học 5kg", 154000),
    ("Giấy in hóa đơn A5 định lượng 70gsm", 279000),
    ("Hộp bút bi xanh văn phòng (20 cây)", 94000),
    ("Máy in hóa đơn nhiệt cổng LAN", 1385000),
    ("Thùng sữa tươi tiệt trùng ít đường", 364000),
    ("Bộ khay nhựa phân loại linh kiện", 216000),
    ("Băng keo đóng thùng bản rộng (lốc 6)", 78500),
    ("Cân điện tử tính giá quầy thu ngân", 1140000),
    ("Thùng trà ô long đóng chai 450ml", 196000),
    ("Sổ phiếu xuất kho 3 liên Carbonless", 42500),
    ("Hộp ghim bấm & kẹp tài liệu tổng hợp", 63000),
    ("Màng bọc thực phẩm công nghiệp 45cm", 247000),
    ("Thùng cà phê rang xay nguyên hạt 5kg", 935000),
    ("Ngăn kéo đựng tiền thu ngân 5 ngăn", 780000),
    ("Cuộn tem nhãn mã vạch 50x30mm", 132500),
    ("Bộ dao kéo & dụng cụ cắt kho hàng", 168000),
    ("Thùng dầu ăn thực vật cao cấp 12 lít", 548000),
    ("Giấy lau tay đa năng 2 lớp (kiện 20 gói)", 312000),
    ("Ổ cắm điện chịu tải chống quá áp", 259000),
    ("Thùng mì khoai tây đóng gói 30 ly", 224000),
    ("Bình xịt vệ sinh quầy kệ 500ml", 57000),
    (" Bìa hồ sơ còng bật khổ F4 (lốc 10)", 389000),
    ("Đèn LED chiếu sáng quầy trưng bày 18W", 146000),
    ("Thùng bánh quy bơ hỗn hợp nhập khẩu", 618000),
    ("Túi zip bạc đáy đứng bảo quản khô 2kg", 183000),
    ("Phí giao vận nội thành theo chuyến", 205000),
    ("Bộ bàn phím & chuột văn phòng có dây", 295000),
    ("Thùng nước rửa chén đậm đặc 4 can", 436000),
    ("Kệ mica để bảng giá sản phẩm A6 (20 cái)", 174000),
    ("Hộp khẩu trang y tế 4 lớp cho nhân viên", 48000),
    ("Cuộn xốp hơi chống sốc bọc hàng 1.4m", 352000),
    ("Thùng nước ép trái cây nhiệt đới", 267000),
    ("Máy bấm giá tiền cầm tay 8 ký tự", 129000),
    ("Gạo thơm ST25 đóng túi hút chân không", 189000),
    ("Bộ chổi & cây lau sàn công nghiệp", 341000),
    (" Pin tiểu kiềm AA cho thiết bị cầm tay", 86000),
    ("Thùng khăn giấy ướt khử khuẩn (24 gói)", 298000),
    ("Tấm lót sàn chống trượt khu vực kho", 472000),
    ("Hộp mực dấu đỏ & tampon văn phòng", 53500),
    ("Bộ phát WiFi băng tần kép quầy POS", 645000),
    ("Thùng hạt điều rang muối đóng hũ", 812000),
    ("Cước bốc xếp & kiểm đếm lô hàng", 165000),
    ("Cuộn dây đai nhựa buộc kiện hàng", 237000),
)

_TPL1_TABLE_HEADERS: tuple[tuple[str, str, str, str, str], ...] = (
    ("STT", "TÊN HÀNG HÓA", "SL", "ĐƠN GIÁ", "T.TIỀN"),
    ("TT", "MẶT HÀNG / QUY CÁCH", "SL", "GIÁ BÁN", "CỘNG"),
    ("Mã", "DIỄN GIẢI VẬT TƯ", "S.Lượng", "Đ.Giá", "SỐ TIỀN"),
    ("STT", "TÊN SẢN PHẨM / DỊCH VỤ", "ĐVT/SL", "MỨC GIÁ", "T.TIỀN"),
)

_TPL2_TABLE_HEADERS: tuple[tuple[str, str, str, str], ...] = (
    ("Sản phẩm", "Đơn giá", "SL", "T.Tiền"),
    ("Tên món / Hàng", "Giá", "SL", "Cộng"),
    ("Mặt hàng", "Đ.Giá", "SL", "Tạm tính"),
)

_FONT_MAP: dict[FontStyle, dict[str, tuple[str, ...]]] = {
    "sans": {
        "regular": (
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ),
        "bold": (
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ),
    },
    "serif": {
        "regular": (
            "C:/Windows/Fonts/times.ttf",
            "C:/Windows/Fonts/georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ),
        "bold": (
            "C:/Windows/Fonts/timesbd.ttf",
            "C:/Windows/Fonts/georgiab.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ),
    },
    "mono": {
        "regular": (
            "C:/Windows/Fonts/cour.ttf",
            "C:/Windows/Fonts/consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ),
        "bold": (
            "C:/Windows/Fonts/courbd.ttf",
            "C:/Windows/Fonts/consolab.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ),
    },
}


@dataclass(frozen=True)
class SampleSpec:
    label: LabelRecord
    template_id: TemplateId
    split_set: SplitSet
    quality_type: QualityType
    file_name: str
    items: tuple[tuple[str, int, int], ...] = ()
    carbon_copy: int = 1
    font_style: FontStyle = "sans"
    data_case: DataCase = "clean_standard"
    degradation_mode: DegradationMode = "none"
    table_header_variant: int = 0


def _load_font(
    size: int,
    *,
    bold: bool = False,
    style: FontStyle = "sans",
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    weight = "bold" if bold else "regular"
    candidates = _FONT_MAP.get(style, _FONT_MAP["sans"])[weight]
    for font_path in candidates:
        if Path(font_path).is_file():
            return ImageFont.truetype(font_path, size=size)
    return ImageFont.load_default()


def _format_dot_thousands(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount):,}".replace(",", ".")


def _format_comma_thousands(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount):,}"


def _format_space_thousands(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount):,}".replace(",", " ")


def build_specs(count: int = 60, seed: int = 42) -> list[SampleSpec]:
    """Sinh danh sách cấu hình hóa đơn giả lập tất định theo seed (mặc định 60 ảnh).

    Đặc tính đảm bảo:
    - 100% hóa đơn có `total_vnd` chuẩn duy nhất (không lặp lại số tiền giữa các ảnh).
    - Tách tập `dev` và `test` (`test >= 15` khi `count >= 30`), mỗi tập đủ `clear` và `hard`.
    - Bao phủ đủ 3 nhóm dữ liệu:
      1) `clean_standard`: nhãn có dấu và định dạng chuẩn.
      2) `dirty_recoverable`: nhãn rụng dấu, thừa khoảng trắng, ngày/tiền viết lệch quy ước
         nhưng `RegexFieldParser` + `domain.ocr.rules` tự động chuẩn hóa về đúng 100%.
      3) `error_*`: số tiền in âm, dính chữ cái lỗi font ('O' thay '0'), cộng sai tổng trên mặt giấy
         hoặc ngày sai lịch ('31/02/2027') để kích hoạt `needs_review = True` cho con người duyệt.
    - Nhóm `hard` xoay vòng 3 họ phông (`sans`, `serif`, `mono`) và 4 kiểu suy giảm chất lượng ảnh
      (`skew_grain`, `blur_defocus`, `font_dropout_streak`, `jpeg_low_res`).
    """
    if count < 4:
        raise ValueError("Số lượng mẫu 'count' tối thiểu là 4 để đủ dev/test và clear/hard.")

    rng = random.Random(seed)
    if count >= 30:
        test_count = max(15, round(count * 0.3))
    else:
        test_count = max(2, round(count * 0.3)) if count >= 4 else count // 2
    dev_count = count - test_count

    base_date = date(2027, 1, 4)
    used_totals: set[int] = set()
    specs: list[SampleSpec] = []

    hard_modes: tuple[DegradationMode, ...] = (
        "skew_grain",
        "blur_defocus",
        "font_dropout_streak",
        "jpeg_low_res",
    )
    error_cycle: tuple[DataCase, ...] = (
        "error_wrong_sum",
        "error_corrupted_amount",
        "error_negative_amount",
        "error_bad_date",
    )

    def _make_split_plan(n: int, split_name: SplitSet, start_index: int) -> None:
        hard_n = max(1, round(n * 0.4)) if n >= 2 else 0
        clear_n = n - hard_n
        qualities: list[QualityType] = ["clear"] * clear_n + ["hard"] * hard_n
        rng.shuffle(qualities)

        hard_counter = 0
        error_quota = min(4, max(1, round(n * 0.1))) if n >= 10 else 0

        for offset in range(n):
            idx = start_index + offset
            doc_id = f"INV-{idx:03d}"
            template_id: TemplateId = "TPL1" if offset % 2 == 0 else "TPL2"
            quality_type = qualities[offset]

            item_k = rng.choice((2, 3, 4)) if template_id == "TPL1" else rng.choice((2, 3))
            chosen_items = rng.sample(_ITEM_CATALOG, k=item_k)
            line_items: list[tuple[str, int, int]] = []
            for item_name, unit_price in chosen_items:
                qty = rng.randint(1, 6)
                line_items.append((item_name.strip(), qty, unit_price))

            total_vnd = sum(q * p for _, q, p in line_items)
            # Đảm bảo 100% không trùng lặp tổng tiền giữa bất kỳ 2 hóa đơn nào
            while total_vnd in used_totals:
                last_name, last_qty, last_price = line_items[-1]
                line_items[-1] = (last_name, last_qty + 1, last_price)
                total_vnd = sum(q * p for _, q, p in line_items)
            used_totals.add(total_vnd)

            inv_date = base_date + timedelta(days=idx * 2 + rng.randint(0, 1))
            if template_id == "TPL1":
                prefix = "HD" if split_name == "dev" else "HDT"
                invoice_no = f"{prefix}-2027-{idx:04d}"
                vendor = _B2B_VENDORS[(idx + offset) % len(_B2B_VENDORS)]
                carbon_copy = (
                    1 if quality_type == "clear" else (2 if (offset // 2) % 2 == 0 else 3)
                )
                header_variant = offset % len(_TPL1_TABLE_HEADERS)
            else:
                prefix = "POS" if split_name == "dev" else "POST"
                invoice_no = f"{prefix}-2027-{idx:04d}"
                vendor = _POS_VENDORS[(idx + offset) % len(_POS_VENDORS)]
                carbon_copy = 1
                header_variant = offset % len(_TPL2_TABLE_HEADERS)

            # Phân bổ họ phông chữ và chế độ suy giảm ảnh
            if quality_type == "clear":
                font_style: FontStyle = "sans" if offset % 3 != 2 else "serif"
                degradation_mode: DegradationMode = "none"
            else:
                degradation_mode = hard_modes[hard_counter % len(hard_modes)]
                if degradation_mode == "font_dropout_streak":
                    font_style = "mono"
                else:
                    font_style = ("sans", "serif", "mono")[hard_counter % 3]
                hard_counter += 1

            # Phân bổ kịch bản dữ liệu: chuẩn / bẩn tự khôi phục được / lỗi số liệu trên mặt giấy
            if error_quota > 0 and offset >= (n - error_quota * 2) and offset % 2 == 1:
                err_idx = ((offset - (n - error_quota * 2)) // 2) % len(error_cycle)
                data_case: DataCase = error_cycle[err_idx]
            elif offset % 3 == 1:
                data_case = "dirty_recoverable"
            else:
                data_case = "clean_standard"

            label = LabelRecord(
                doc_id=doc_id,
                invoice_no=invoice_no,
                date=inv_date,
                vendor=vendor,
                total_vnd=total_vnd,
            )
            specs.append(
                SampleSpec(
                    label=label,
                    template_id=template_id,
                    split_set=split_name,
                    quality_type=quality_type,
                    file_name=f"{split_name}/{doc_id}.png",
                    items=tuple(line_items),
                    carbon_copy=carbon_copy,
                    font_style=font_style,
                    data_case=data_case,
                    degradation_mode=degradation_mode,
                    table_header_variant=header_variant,
                )
            )

    _make_split_plan(dev_count, "dev", start_index=1)
    _make_split_plan(test_count, "test", start_index=dev_count + 1)
    return specs


def _build_printed_field_lines(spec: SampleSpec) -> tuple[str, str, str, str]:
    """Tạo 4 dòng chữ thực sự in lên mặt hóa đơn theo kịch bản `data_case`."""
    idx_num = int(spec.label.doc_id.split("-")[-1])
    inv_no = spec.label.invoice_no
    vendor = spec.label.vendor
    true_date = spec.label.date
    true_total = spec.label.total_vnd

    if spec.data_case == "dirty_recoverable":
        # Nhãn không dấu / viết tắt + khoảng trắng thừa + định dạng ngày/tiền đa dạng
        # (Tất cả đều nằm trong khả năng tự làm sạch về đúng 100% của parser + domain.rules)
        inv_labels = ("So hoa don", "So HD", "Ma hoa don")
        date_labels = ("Ngay", "Ngay lap", "Ngay HD")
        vendor_labels = ("Don vi", "Ten don vi", "Nha cung cap")
        total_labels = ("Tong tien", "Tong cong", "Thanh tien")

        date_variants = (
            f"{true_date.day}-{true_date.month}-{true_date.year}",
            true_date.strftime("%d.%m.%Y"),
            true_date.isoformat(),
        )
        amt_variants = (
            f"{_format_space_thousands(true_total)} vnd",
            f"{true_total} đ",
            f"{_format_comma_thousands(true_total)} VND",
        )
        spaced_vendor = vendor.replace(" ", "  ", 1)
        return (
            f"{inv_labels[idx_num % 3]}:   {inv_no}",
            f"{date_labels[idx_num % 3]}:  {date_variants[idx_num % 3]}",
            f"{vendor_labels[idx_num % 3]}:  {spaced_vendor}",
            f"{total_labels[idx_num % 3]}:   {amt_variants[idx_num % 3]}",
        )

    # Nhãn tiêu chuẩn theo mẫu TPL1 / TPL2
    if spec.template_id == "TPL1":
        lbl_inv, lbl_date, lbl_vendor, lbl_total = (
            "Số hóa đơn",
            "Ngày",
            "Đơn vị",
            "Tổng tiền",
        )
        default_amt_str = f"{_format_dot_thousands(true_total)} VND"
    else:
        lbl_inv, lbl_date, lbl_vendor, lbl_total = (
            "Mã hóa đơn",
            "Ngày lập",
            "Nhà cung cấp",
            "Thành tiền",
        )
        default_amt_str = f"{_format_comma_thousands(true_total)} đ"

    date_str = true_date.strftime("%d/%m/%Y")
    amt_str = default_amt_str

    if spec.data_case == "error_negative_amount":
        amt_str = f"-{_format_dot_thousands(true_total)} VND"
    elif spec.data_case == "error_corrupted_amount":
        # Lỗi in nhầm số 0 thành chữ O in hoa -> validator bắt lỗi NOT_INTEGER (needs_review=True)
        amt_str = default_amt_str.replace("0", "O")
    elif spec.data_case == "error_wrong_sum":
        # Cộng nhầm tổng trên mặt giấy lệch 100.000 so với tổng thật của bảng mặt hàng
        wrong_total = true_total + 100000
        amt_str = (
            f"{_format_dot_thousands(wrong_total)} VND"
            if spec.template_id == "TPL1"
            else f"{_format_comma_thousands(wrong_total)} đ"
        )
    elif spec.data_case == "error_bad_date":
        # Ngày không có thật trên lịch -> validator bắt lỗi BAD_DATE (needs_review=True)
        date_str = "31/02/2027"

    return (
        f"{lbl_inv}: {inv_no}",
        f"{lbl_date}: {date_str}",
        f"{lbl_vendor}: {vendor}",
        f"{lbl_total}: {amt_str}",
    )


def _draw_dashed_hline(
    draw: ImageDraw.ImageDraw,
    x1: int,
    x2: int,
    y: int,
    color: tuple[int, int, int],
    dash: int = 10,
    gap: int = 6,
) -> None:
    x = x1
    while x < x2:
        draw.line([(x, y), (min(x + dash, x2), y)], fill=color, width=2)
        x += dash + gap


def _draw_barcode(
    draw: ImageDraw.ImageDraw,
    code_text: str,
    center_x: int,
    top_y: int,
    height: int,
    ink: tuple[int, int, int],
) -> None:
    widths: list[int] = [3, 2, 4, 2]
    for ch in code_text:
        val = ord(ch)
        widths.extend([(val % 3) + 2, ((val >> 2) % 3) + 2, ((val >> 4) % 2) + 2, 2])
    widths.extend([4, 2, 3])
    total_w = sum(widths)
    x = center_x - total_w // 2
    for idx, bar_w in enumerate(widths):
        if idx % 2 == 0:
            draw.rectangle([x, top_y, x + bar_w - 1, top_y + height], fill=ink)
        x += bar_w


def _render_tpl1_b2b_carbonless(spec: SampleSpec) -> Image.Image:
    width, height = 940, 1220
    paper_colors = {
        1: (255, 255, 255),
        2: (253, 234, 236),
        3: (230, 242, 248),
    }
    copy_names = {
        1: "Liên 1: Lưu gốc",
        2: "Liên 2: Giao khách hàng",
        3: "Liên 3: Nội bộ kho",
    }
    bg = paper_colors.get(spec.carbon_copy, (255, 255, 255))
    ink = (20, 24, 35) if spec.quality_type == "clear" else (44, 50, 68)
    muted = (95, 105, 120)
    border = (70, 80, 95)

    img = Image.new("RGB", (width, height), color=bg)
    draw = ImageDraw.Draw(img)

    st = spec.font_style
    font_title = _load_font(29, bold=True, style=st)
    font_sub = _load_font(19, bold=True, style=st)
    font_body = _load_font(23 if st == "mono" else 25, bold=False, style=st)
    font_bold = _load_font(25 if st == "mono" else 27, bold=True, style=st)
    font_table = _load_font(19 if st == "mono" else 20, bold=False, style=st)
    font_table_hd = _load_font(19 if st == "mono" else 20, bold=True, style=st)
    font_small = _load_font(17, bold=False, style=st)

    _draw_dashed_hline(draw, 35, width - 35, 32, muted, dash=12, gap=8)
    draw.text((55, 48), "PHIẾU CHỨNG TỪ KHO & BÁN LẺ", fill=muted, font=font_small)
    draw.text(
        (width - 295, 48),
        copy_names.get(spec.carbon_copy, "Liên 1: Lưu gốc"),
        fill=muted,
        font=font_small,
    )

    draw.text((200, 88), "HÓA ĐƠN BÁN HÀNG", fill=ink, font=font_title)
    draw.rectangle([155, 136, width - 155, 178], outline=border, width=2)
    draw.text((195, 145), WATERMARK_TEXT, fill=ink, font=font_sub)

    line_inv, line_date, line_vendor, line_total = _build_printed_field_lines(spec)
    y_info = 215
    draw.text((60, y_info), line_inv, fill=ink, font=font_body)
    draw.text((60, y_info + 48), line_date, fill=ink, font=font_body)
    draw.text((60, y_info + 96), line_vendor, fill=ink, font=font_body)

    table_top = 388
    col_x = (60, 125, 545, 635, 760, 880)
    row_h = 52
    items = spec.items or (("Hàng hóa tiêu chuẩn", 1, spec.label.total_vnd),)
    total_rows = max(4, len(items) + 1)
    table_bottom = table_top + (total_rows + 1) * row_h

    draw.rectangle([col_x[0], table_top, col_x[-1], table_bottom], outline=border, width=2)
    for x in col_x[1:-1]:
        draw.line([(x, table_top), (x, table_bottom)], fill=border, width=1)
    for r in range(1, total_rows + 1):
        y_line = table_top + r * row_h
        draw.line([(col_x[0], y_line), (col_x[-1], y_line)], fill=border, width=2 if r == 1 else 1)

    headers = _TPL1_TABLE_HEADERS[spec.table_header_variant % len(_TPL1_TABLE_HEADERS)]
    for idx, hd in enumerate(headers):
        draw.text((col_x[idx] + 8, table_top + 14), hd, fill=ink, font=font_table_hd)

    for idx, (item_name, qty, unit_price) in enumerate(items, start=1):
        ry = table_top + idx * row_h + 14
        line_amt = qty * unit_price
        draw.text((col_x[0] + 16, ry), str(idx), fill=ink, font=font_table)
        draw.text((col_x[1] + 10, ry), item_name, fill=ink, font=font_table)
        draw.text((col_x[2] + 24, ry), str(qty), fill=ink, font=font_table)
        draw.text((col_x[3] + 10, ry), _format_dot_thousands(unit_price), fill=ink, font=font_table)
        draw.text((col_x[4] + 10, ry), _format_dot_thousands(line_amt), fill=ink, font=font_table)

    total_y = table_bottom + 40
    draw.text((60, total_y), line_total, fill=ink, font=font_bold)

    sig_y = total_y + 92
    draw.text((130, sig_y), "KHÁCH HÀNG", fill=muted, font=font_table_hd)
    draw.text((590, sig_y), "NGƯỜI LẬP HÓA ĐƠN", fill=muted, font=font_table_hd)
    draw.text((225, height - 56), WATERMARK_TEXT, fill=muted, font=font_small)
    return img


def _render_tpl2_pos_receipt(spec: SampleSpec) -> Image.Image:
    width, height = 880, 1220
    outer_bg = (241, 245, 249)
    card_bg = (255, 255, 255) if spec.quality_type == "clear" else (245, 243, 236)
    ink = (18, 22, 33) if spec.quality_type == "clear" else (44, 48, 60)
    muted = (100, 110, 125)
    card_border = (203, 213, 225)

    img = Image.new("RGB", (width, height), color=outer_bg)
    draw = ImageDraw.Draw(img)

    margin_x, margin_y = 40, 32
    draw.rectangle(
        [margin_x, margin_y, width - margin_x, height - margin_y],
        fill=card_bg,
        outline=card_border,
        width=2,
    )

    st = spec.font_style
    font_title = _load_font(28, bold=True, style=st)
    font_sub = _load_font(18, bold=True, style=st)
    font_body = _load_font(22 if st == "mono" else 24, bold=False, style=st)
    font_bold = _load_font(24 if st == "mono" else 26, bold=True, style=st)
    font_item = _load_font(19 if st == "mono" else 20, bold=False, style=st)
    font_item_hd = _load_font(19 if st == "mono" else 20, bold=True, style=st)
    font_small = _load_font(17, bold=False, style=st)

    draw.text((250, 64), "HÓA ĐƠN BÁN HÀNG", fill=ink, font=font_title)
    draw.text((205, 108), WATERMARK_TEXT, fill=muted, font=font_sub)

    _draw_barcode(draw, spec.label.invoice_no, center_x=width // 2, top_y=150, height=66, ink=ink)
    _draw_dashed_hline(draw, 75, width - 75, 246, muted)

    line_inv, line_date, line_vendor, line_total = _build_printed_field_lines(spec)
    y_info = 272
    draw.text((80, y_info), line_inv, fill=ink, font=font_body)
    draw.text((80, y_info + 48), line_date, fill=ink, font=font_body)
    draw.text((80, y_info + 96), line_vendor, fill=ink, font=font_body)

    _draw_dashed_hline(draw, 75, width - 75, 444, muted)

    headers = _TPL2_TABLE_HEADERS[spec.table_header_variant % len(_TPL2_TABLE_HEADERS)]
    draw.text((80, 466), headers[0], fill=ink, font=font_item_hd)
    draw.text((485, 466), headers[1], fill=ink, font=font_item_hd)
    draw.text((625, 466), headers[2], fill=ink, font=font_item_hd)
    draw.text((690, 466), headers[3], fill=ink, font=font_item_hd)

    items = spec.items or (("Sản phẩm bán lẻ tiêu chuẩn", 1, spec.label.total_vnd),)
    cur_y = 512
    for item_name, qty, unit_price in items:
        line_amt = qty * unit_price
        draw.text((80, cur_y), item_name, fill=ink, font=font_item)
        draw.text((485, cur_y), _format_comma_thousands(unit_price), fill=ink, font=font_item)
        draw.text((630, cur_y), str(qty), fill=ink, font=font_item)
        draw.text((690, cur_y), _format_comma_thousands(line_amt), fill=ink, font=font_item)
        cur_y += 46

    sep_y = max(cur_y + 22, 675)
    _draw_dashed_hline(draw, 75, width - 75, sep_y, muted)
    draw.text((80, sep_y + 34), line_total, fill=ink, font=font_bold)

    _draw_dashed_hline(draw, 75, width - 75, sep_y + 94, muted)
    draw.text(
        (200, sep_y + 124),
        "Thanh toán tiền mặt hoặc chuyển khoản",
        fill=muted,
        font=font_item,
    )
    draw.text((205, height - 84), WATERMARK_TEXT, fill=muted, font=font_small)
    return img


def _apply_hard_degradation(img: Image.Image, spec: SampleSpec) -> Image.Image:
    """Áp dụng 4 kiểu suy giảm thực tế cho ảnh 'hard': nghiêng hạt, mờ nét, đứt nét đầu in, nén JPEG."""
    seed_val = sum((idx + 1) * ord(ch) for idx, ch in enumerate(spec.label.doc_id))
    rng = np.random.default_rng(seed_val)
    mode = spec.degradation_mode if spec.degradation_mode != "none" else "skew_grain"
    bg_pixel = img.getpixel((4, 4))

    if mode == "font_dropout_streak":
        # Giả lập máy in kim / in nhiệt bị xước đầu in: vệt mờ ngang mảnh cắt qua trang
        streaked = img.copy()
        draw = ImageDraw.Draw(streaked)
        streak_color = tuple(min(255, int(c * 0.96 + 10)) for c in bg_pixel[:3])
        for _ in range(7):
            sy = int(rng.integers(190, streaked.height - 140))
            draw.line([(50, sy), (streaked.width - 50, sy)], fill=streak_color, width=1)
        angle = (-1.0 if seed_val % 2 == 0 else 1.0) * float(rng.uniform(1.6, 2.8))
        out = streaked.rotate(
            angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=bg_pixel
        )
        arr = np.asarray(out, dtype=np.int16)
        noise = rng.normal(0.0, 5.0, size=arr.shape).astype(np.int16)
        return Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8), mode="RGB")

    if mode == "blur_defocus":
        # Giả lập chụp điện thoại rung tay / mất lấy nét + bóng sáng không đều
        angle = (-1.0 if seed_val % 2 == 0 else 1.0) * float(rng.uniform(1.8, 3.0))
        rotated = img.rotate(
            angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=bg_pixel
        )
        blurred = rotated.filter(ImageFilter.GaussianBlur(radius=1.25))
        arr = np.asarray(blurred, dtype=np.float32)
        grad = np.linspace(0.90, 1.03, arr.shape[0], dtype=np.float32)[:, None, None]
        shaded = np.clip(arr * grad, 0, 255).astype(np.uint8)
        return Image.fromarray(shaded, mode="RGB")

    if mode == "jpeg_low_res":
        # Giả lập ảnh gửi qua ứng dụng nhắn tin bị giảm phân giải & nén JPEG bệt chữ
        angle = (-1.0 if seed_val % 2 == 0 else 1.0) * float(rng.uniform(1.5, 2.6))
        rotated = img.rotate(
            angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=bg_pixel
        )
        orig_w, orig_h = rotated.size
        small = rotated.resize(
            (int(orig_w * 0.74), int(orig_h * 0.74)), resample=Image.Resampling.BILINEAR
        )
        buf = io.BytesIO()
        small.save(buf, format="JPEG", quality=32)
        buf.seek(0)
        reloaded = Image.open(buf).convert("RGB")
        return reloaded.resize((orig_w, orig_h), resample=Image.Resampling.BILINEAR)

    # Mặc định: skew_grain (nghiêng 2.3..3.6 độ + mờ nhẹ + hạt giấy scan)
    sign = -1.0 if seed_val % 2 == 0 else 1.0
    angle = sign * float(rng.uniform(2.3, 3.6))
    rotated = img.rotate(
        angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=bg_pixel
    )
    blurred = rotated.filter(ImageFilter.GaussianBlur(radius=0.75))
    arr = np.asarray(blurred, dtype=np.int16)
    noise = rng.normal(loc=0.0, scale=6.0, size=arr.shape).astype(np.int16)
    return Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8), mode="RGB")


def render_invoice(spec: SampleSpec) -> Image.Image:
    """Vẽ ảnh hóa đơn giả lập theo mẫu TPL1 hoặc TPL2 kèm watermark bắt buộc."""
    if spec.template_id == "TPL1":
        image = _render_tpl1_b2b_carbonless(spec)
    elif spec.template_id == "TPL2":
        image = _render_tpl2_pos_receipt(spec)
    else:
        raise ValueError(f"Mẫu hóa đơn không hợp lệ: {spec.template_id}")

    if spec.quality_type == "hard":
        image = _apply_hard_degradation(image, spec)
    return image


def write_dataset(
    out_dir: Path,
    labels_csv: Path,
    specs: Sequence[SampleSpec],
) -> None:
    """Ghi bộ ảnh mẫu và tệp nhãn ở chế độ tạo mới độc quyền ('xb'/'x'), cấm ghi đè."""
    images_root = Path(out_dir)
    labels_path = Path(labels_csv)

    if labels_path.exists():
        raise FileExistsError(f"Tệp nhãn đã tồn tại, từ chối ghi đè: {labels_path}")
    for spec in specs:
        target_img = images_root / spec.file_name
        if target_img.exists():
            raise FileExistsError(f"Ảnh mẫu đã tồn tại, từ chối ghi đè: {target_img}")

    labels_path.parent.mkdir(parents=True, exist_ok=True)
    for spec in specs:
        target_img = images_root / spec.file_name
        target_img.parent.mkdir(parents=True, exist_ok=True)
        rendered = render_invoice(spec)
        with target_img.open("xb") as img_fp:
            rendered.save(img_fp, format="PNG")

    with labels_path.open("x", encoding="utf-8", newline="\n") as csv_fp:
        writer = csv.DictWriter(csv_fp, fieldnames=list(LABELS_CSV_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for spec in specs:
            writer.writerow(
                {
                    "doc_id": spec.label.doc_id,
                    "file_name": spec.file_name,
                    "template_id": spec.template_id,
                    "split_set": spec.split_set,
                    "quality_type": spec.quality_type,
                    "invoice_no": spec.label.invoice_no,
                    "date": spec.label.date.isoformat(),
                    "vendor": spec.label.vendor,
                    "total_vnd": str(spec.label.total_vnd),
                }
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sinh 60 ảnh hóa đơn giả lập đa kịch bản (TPL1 B2B 3 liên & TPL2 POS) kèm nhãn chuẩn."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/settings.yaml"),
        help="Đường dẫn tới tệp cấu hình YAML.",
    )
    parser.add_argument("--count", type=int, default=60, help="Tổng số ảnh mẫu cần sinh (mặc định 60).")
    parser.add_argument("--seed", type=int, default=42, help="Seed cố định để tái lập dữ liệu.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_ocr_settings(args.config, require_dsn=False)
        specs = build_specs(count=args.count, seed=args.seed)
        write_dataset(settings.images_dir, settings.labels_csv, specs)
    except (SettingsError, FileExistsError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    dev_n = sum(1 for s in specs if s.split_set == "dev")
    test_n = sum(1 for s in specs if s.split_set == "test")
    err_n = sum(1 for s in specs if s.data_case.startswith("error_"))
    dirty_n = sum(1 for s in specs if s.data_case == "dirty_recoverable")
    print(
        f"Đã sinh thành công {len(specs)} ảnh mẫu (dev={dev_n}, test={test_n}, "
        f"dirty_recoverable={dirty_n}, printed_errors={err_n}) "
        f"tại '{settings.images_dir}' và nhãn '{settings.labels_csv}'."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
