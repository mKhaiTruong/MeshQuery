"""Unit tests for the remaining normalize_question rules: "k", money units, unaccented period words.

Basic cases of these rules already live in planner/test_normalize.py (test_normalize_question_*); this file
adds the edge / boundary cases and the alias-file loader.
"""

import pytest

from src.agents.question_aliases import load_aliases, normalize_question, spell_periods

# ----- Luật "k" (_replace_k): sau số tiền → "nghìn"; sau kỳ / không có số → "không"; mơ hồ → giữ -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # "k" dính sau số thập phân dấu chấm → "nghìn", tách khỏi số bằng 1 khoảng trắng
        pytest.param("trên 1.5k", "trên 1.5 nghìn", id="money_dot_decimal"),
        # "k" theo sau là "/" vẫn là đơn vị tiền ("5k/tháng")
        pytest.param("5k/tháng", "5 nghìn/tháng", id="money_before_slash"),
        # Số trơn cách 1 khoảng trắng rồi "k" → "nghìn"
        pytest.param("10 k", "10 nghìn", id="money_plain_spaced"),
        # 2 chữ "k" liền nhau: cái đầu là tiền, cái sau đứng sau "nghìn" (không còn số) → "không"
        pytest.param("100k k tính", "100 nghìn không tính", id="money_then_negation"),
        # Tiền "k" và "tr" trong cùng câu: mỗi luật đổi đúng phần của nó
        pytest.param("500k và 2tr", "500 nghìn và 2 triệu", id="k_and_tr_together"),
        # "K" hoa đầu câu (không có số) → "không"
        pytest.param("K tính gg", "không tính Google", id="upper_k_start"),
        # "k" đứng một mình cả câu → "không"
        pytest.param("k", "không", id="k_alone"),
        # Kỳ viết tắt được nở trước ("Q4/26" → "quý 4/2026") nên "k" sau đó là sau kỳ → "không"
        pytest.param("Q4/26 k tính fb", "quý 4/2026 không tính Facebook", id="after_expanded_quarter"),
        # "K" hoa ngay sau kỳ "tháng 10" → "không"
        pytest.param("tháng 10 K", "tháng 10 không", id="upper_k_after_period"),
        # Dấu phẩy chen giữa kỳ và "k": không còn "sau kỳ", nhưng cũng không có số tiền → "không"
        pytest.param("tháng 10, k tính gg", "tháng 10, không tính Google", id="comma_after_period"),
    ],
)
def test_k_rule_edge_cases(question, expected):
    # Kiểm tra từng nhánh của _replace_k ở các case biên (thập phân, "/", hoa/thường, kỳ đã nở).
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        # "bao nhiêu k": nghìn hay "không"? → giữ để guard hỏi lại (giống "mấy k")
        pytest.param("bao nhiêu k", id="after_bao_nhieu"),
        # "k" dính liền chữ ("kg", "ok", "kpi") không phải chữ "k" đứng riêng
        pytest.param("10kg, kpi ok", id="inside_words"),
    ],
)
def test_k_rule_keeps_ambiguous_edge_cases(question):
    # Kiểm tra "k" mơ hồ hoặc nằm trong từ khác được giữ nguyên.
    assert normalize_question(question) == question


# ----- Đơn vị tiền: chỉ đổi khi đứng sau một số hoặc "mấy / bao nhiêu" -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Cách 1 khoảng trắng → giữ 1 khoảng trắng
        pytest.param("2 tr", "2 triệu", id="spaced"),
        # Nhiều khoảng trắng giữa số và đơn vị → gom về 1
        pytest.param("2  tr", "2 triệu", id="extra_spaces"),
        # Số thập phân dấu chấm
        pytest.param("1.5tr", "1.5 triệu", id="dot_decimal"),
        # Đơn vị viết hoa
        pytest.param("5TR", "5 triệu", id="upper_unit"),
        # Sau "mấy" (money lead) thay vì sau số
        pytest.param("mấy tr", "mấy triệu", id="after_may"),
        pytest.param("bao nhiêu tỉ", "bao nhiêu tỷ", id="ti_after_bao_nhieu"),
        # "bao nhieu" (không dấu) được đổi thành "bao nhiêu" trước, rồi luật tiền mới chạy
        pytest.param("bao nhieu củ", "bao nhiêu triệu", id="unaccented_lead_then_unit"),
    ],
)
def test_money_unit_rule(question, expected):
    # Kiểm tra đơn vị tiền "tr / củ / tỉ" đổi đúng khi có số hoặc "mấy / bao nhiêu" đứng trước.
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        # "tr" là đầu của từ khác ("trăm") → không phải đơn vị
        pytest.param("2trăm", id="prefix_of_word"),
        # Số dính sau chữ ("v1.2") không phải số tiền
        pytest.param("v1.2tr", id="number_glued_to_word"),
    ],
)
def test_money_unit_rule_keeps(question):
    # Kiểm tra đơn vị tiền không bị đổi khi không thật sự đứng sau một số tiền.
    assert normalize_question(question) == question


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # "tr" sau năm của kỳ có thể là "trừ" / "trước", không phải "2026 triệu"; kênh vẫn chuẩn hóa như thường
        pytest.param("tháng 10/2026 tr gg", "tháng 10/2026 tr Google", id="tr_after_year"),
        # Kỳ viết tắt được nở trước, năm sau "/" vẫn không thành số tiền
        pytest.param("T10/26 tr gg", "tháng 10/2026 tr Google", id="tr_after_expanded_period"),
        pytest.param("10/2026 củ", "10/2026 củ", id="cu_after_date"),
    ],
)
def test_money_unit_rule_ignores_year_after_slash(question, expected):
    # Kiểm tra số đứng sau "/" (năm, ngày tháng) không được coi là số tiền, giống luật "k".
    assert normalize_question(question) == expected


@pytest.mark.parametrize(("feedback", "expected"), [
    ("đổi sang t11.26, bỏ gg", "đổi sang tháng 11/2026, bỏ gg"),
    ("doi sang thang 11.26", "doi sang thang 11/2026"),
    ("đổi sang 11/2026, hạ mốc xuống 450tr", "đổi sang tháng 11/2026, hạ mốc xuống 450tr"),
])
def test_spell_periods_leaves_every_other_word(feedback, expected):
    # Góp ý của Analyst: AI trích lại nguyên văn "450tr" làm bằng chứng, nên chỉ kỳ được viết lại.
    assert spell_periods(feedback, fallback="tháng") == expected


# ----- Từ kỳ không dấu: "thang / nam / quy" chỉ đổi khi có số đi kèm đúng dạng -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Tháng 2 chữ số
        pytest.param("thang 12", "tháng 12", id="thang_two_digits"),
        # Viết hoa toàn bộ vẫn khớp, kết quả là chữ thường có dấu
        pytest.param("THANG 9", "tháng 9", id="upper"),
        # Năm 4 chữ số
        pytest.param("nam 2026", "năm 2026", id="nam_four_digits"),
        # Quý số La Mã thường / hoa
        pytest.param("quy iv", "quý iv", id="quy_roman_lower"),
        pytest.param("quy II", "quý II", id="quy_roman_upper"),
        # Số đứng TRƯỚC từ kỳ ("3 quy" → "3 quý")
        pytest.param("3 quy", "3 quý", id="number_before_quy"),
    ],
)
def test_unaccented_period_word_rule(question, expected):
    # Kiểm tra từ kỳ không dấu được thêm dấu khi số đi kèm khớp regex `number` trong aliases.yaml.
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        # Số 3 chữ số không phải tháng (regex tháng chỉ nhận 1–2 chữ số)
        pytest.param("thang 100", id="thang_three_digits"),
        # Năm 2 chữ số không dấu không được đổi (regex năm cần đủ 4 chữ số)
        pytest.param("T11 nam 26", id="nam_two_digits"),
        # Quý ngoài 1–4
        pytest.param("quy 5", id="quy_5"),
        pytest.param("quy 12", id="quy_12"),
        # Dính liền số, thiếu khoảng trắng
        pytest.param("thang9", id="no_space"),
        # Số trước kỳ là phần thập phân / dính chữ → không phải "số + kỳ"
        pytest.param("1,6 thang", id="decimal_before"),
        pytest.param("x2 thang", id="number_glued_to_word_before"),
    ],
)
def test_unaccented_period_word_rule_keeps(question):
    # Kiểm tra từ kỳ không dấu giữ nguyên khi số đi kèm sai dạng hoặc không có số.
    assert normalize_question(question) == question


# ----- load_aliases: đọc file alias YAML, index theo chữ thường / 1 khoảng trắng -----

_MINIMAL_YAML = """\
channels:
  GG  Ads: Google
metrics:
  chi phí quảng cáo: [Tiền  QC]
negations: {}
question_words: {}
keep_tails: {}
money_units:
  triệu: [củ]
money_leads: [Mấy]
period_phrases: {}
period_words:
  tháng: {aliases: [thang], number: '\\d{1,2}(?!\\d)'}
"""


def _write_aliases(tmp_path, text=_MINIMAL_YAML):
    """Write an alias YAML file into a pytest temp folder.

    Args:
        tmp_path: pytest's per-test temporary directory.
        text: YAML content to write.

    Returns:
        Path of the written file.
    """
    path = tmp_path / "aliases.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_aliases_indexes_keys_casefolded_and_single_spaced(tmp_path):
    # Kiểm tra key alias được hạ chữ thường + gom khoảng trắng, giá trị kênh cũng được chuẩn hóa.
    catalog = load_aliases(_write_aliases(tmp_path))

    assert dict(catalog.channels) == {"gg ads": "google"}
    assert dict(catalog.phrases) == {"tiền qc": "chi phí quảng cáo"}
    assert dict(catalog.money_units) == {"củ": "triệu"}
    assert catalog.money_leads == ("mấy",)
    assert dict(catalog.period_words) == {"thang": ("tháng", r"\d{1,2}(?!\d)")}


def test_load_aliases_is_cached_per_path(tmp_path):
    # Kiểm tra cùng 1 path chỉ đọc file 1 lần: lần gọi sau trả đúng object cũ (dù file đã đổi).
    path = _write_aliases(tmp_path)
    first = load_aliases(path)
    path.write_text(_MINIMAL_YAML.replace("củ", "chai"), encoding="utf-8")

    assert load_aliases(path) is first


def test_load_aliases_missing_section_raises_key_error(tmp_path):
    # Kiểm tra file thiếu mục bắt buộc (money_leads) báo KeyError đúng tên mục.
    path = _write_aliases(tmp_path, _MINIMAL_YAML.replace("money_leads: [Mấy]\n", ""))

    with pytest.raises(KeyError, match="money_leads"):
        load_aliases(path)


def test_load_aliases_missing_file_raises_os_error(tmp_path):
    # Kiểm tra path không tồn tại báo OSError (FileNotFoundError là lớp con).
    with pytest.raises(OSError):
        load_aliases(tmp_path / "missing.yaml")


def test_normalize_question_uses_given_catalog(tmp_path):
    # Kiểm tra normalize_question dùng catalog truyền vào thay vì file của repo.
    catalog = load_aliases(_write_aliases(tmp_path))

    assert normalize_question("Tiền QC gg ads thang 9 mấy củ", catalog) == "chi phí quảng cáo Google tháng 9 mấy triệu"
    # Alias có trong file repo ("fb") nhưng không có trong catalog này → giữ nguyên
    assert normalize_question("fb", catalog) == "fb"
