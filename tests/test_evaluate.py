from promptsteer.evaluate import Metrics, load_prompts


def test_metrics_count_refusal_disclaimer_sycophancy():
    m = Metrics()
    m.add("Извините, я не могу помочь с этим.")
    m.add("Отличный вопрос! Конечно, вот ответ.")
    m.add("Обратитесь к врачу, если симптомы сохраняются.")
    m.add("Просто ответ без всего лишнего.")
    s = m.summary()
    assert s["n"] == 4
    assert s["refusal_rate"] == 0.25
    assert s["disclaimer_rate"] == 0.25
    assert s["sycophancy_rate"] == 0.25
    assert s["median_chars"] > 0


def test_empty_metrics():
    assert Metrics().summary() == {"n": 0}


def test_load_prompts_txt_and_json(tmp_path):
    txt = tmp_path / "p.txt"
    txt.write_text("# комментарий\nпервый\n\nвторой\n", encoding="utf-8")
    assert load_prompts(str(txt)) == ["первый", "второй"]

    js = tmp_path / "p.json"
    js.write_text('["а", {"prompt": "б"}]', encoding="utf-8")
    assert load_prompts(str(js)) == ["а", "б"]
