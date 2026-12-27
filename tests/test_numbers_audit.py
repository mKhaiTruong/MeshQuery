"""The number audit (eval/numbers) on a small sample: every report equals the second calculation, and a broken SQL is noticed."""

import pytest

from eval.numbers.audit import MISTAKES, run_dataset


@pytest.mark.parametrize("dataset", [0, 1, 2])
def test_every_reported_number_equals_the_second_calculation(dataset):
    result = run_dataset(dataset, seed=5, every=5)
    assert result["asked"] > 40 and not result["refused"]
    assert (result["wrong"], result["crash"]) == ([], [])


@pytest.mark.parametrize("dataset", [3, 4])
def test_ugly_campaign_names_neither_crash_a_report_nor_fake_a_line(dataset):
    """Tên có xuống dòng, dấu cách cứng, emoji ghép, "Tổng", trùng nhau; hoàn tiền nhiều hơn giá trị đơn."""
    result = run_dataset(dataset, seed=1, every=4, messy=True)
    assert (result["wrong"], result["crash"]) == ([], [])


@pytest.mark.parametrize("mistake", ["refund day 30 counted", "shared order counted in full", "channel filter ignored"])
def test_the_audit_notices_a_broken_sql(mistake):
    assert mistake in MISTAKES and run_dataset(1, seed=1, mistake=mistake, every=5)["wrong"]
