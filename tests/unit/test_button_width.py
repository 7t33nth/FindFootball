"""Мерка ширины подписей сверена со снимком экрана, где Telegram обрезал кнопки."""

import pytest

from tests.e2e.fake_telegram import label_width


@pytest.mark.parametrize("label", ["🔎 Нет, ещё ищем", "🏟 Есть ли поле"])
def test_cut_labels_are_too_wide(label: str) -> None:
    assert label_width(label) > 330


@pytest.mark.parametrize("label", ["✅ Да, есть", "👥 Максимум", "❌ Не смогу", "➕ Гость"])
def test_whole_labels_fit(label: str) -> None:
    assert label_width(label) <= 330
