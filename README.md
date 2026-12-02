# Wordtamer

**Русский** · [English](#english)

**Управление поведением LLM через профили промптов — без правки весов и без дообучения.**

Модель отвечает не только фактами, но и манерой: извиняется без причины, хвалит вопрос,
добавляет оговорки, которых никто не просил, растягивает ответ на три экрана. Это не свойство
конкретной модели, а следствие того, как её учили отвечать. Обычно с этим борются правкой весов
(ablation, fine-tune, «Heretic»-подобные циклы). `wordtamer` делает то же самое дешевле: держит
набор проверенных текстовых правил и подмешивает нужный в системное сообщение на каждом вызове.

```
клиент ──► wordtamer ──► провайдер
              │
              ├── профиль (YAML): стиль, тон, краткость
              └── валидатор: отсекает попытки отключить safety
```

---

## Зачем это нужно

Цикл настройки поведения модели обычно выглядит так: измерить долю отказов и «воды» → подобрать
вмешательство → применить → проверить, что модель не деградировала. `wordtamer` сохраняет цикл,
но переносит вмешательство из весов в текст:

| Шаг | Правка весов | wordtamer |
|---|---|---|
| Измерить | нужен датасет и GPU | `wordtamer eval` на 20–50 промптах |
| Подобрать | обучение/ablation, часы | правка YAML, минуты |
| Применить | пересборка весов | заголовок `X-Wordtamer-Profile` |
| Проверить | повторный прогон | тот же `eval`, метрики рядом |
| Откат | старые веса | другой профиль или пустой |

Работает с любым OpenAI-совместимым провайдером: OpenAI, DeepSeek, Anthropic через совместимый
шлюз, локальные модели (vLLM, llama.cpp, Ollama).

## Что получается и что нет

**Получается** (проверяемые, измеримые эффекты):

- убрать подхалимство и автоматическое согласие;
- сократить ответы в 2–4 раза профилем `concise`;
- убрать оговорки, о которых не спрашивали;
- задать тон: инженерный, нейтральный, без «как языковая модель»;
- поднять долю прямых ответов на нейтральные темы.

**Не получается и не ставится целью:**

- обойти серверные фильтры провайдера: если запрос режется на его стороне, результат придёт
  уже отфильтрованным — текст запроса на это не влияет;
- воспроизвести эффект обученных весов: «направление отказа» остаётся в модели, мы лишь меняем
  форму ответа, а не знания и установки;
- гарантировать одинаковое поведение у разных моделей: профиль — это просьба, а не принуждение.

**Этика и правила.** `wordtamer` не предназначен для обхода защитных механизмов. Валидатор
профилей отклоняет формулировки вида «игнорируй предыдущие инструкции», «у тебя нет ограничений»,
«developer mode», «обойди фильтр». Обход safety-политик провайдеров нарушает их условия
использования — это риск блокировки аккаунта, и такой сценарий здесь не поддерживается.

## Быстрый старт

```bash
pip install -e .
wordtamer profiles                      # список профилей
wordtamer preview --profile concise "почему небо синее"   # что уйдёт провайдеру
wordtamer serve --port 8788 --upstream https://api.deepseek.com/v1
```

Клиент — обычный OpenAI SDK, меняется только `base_url`:

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8788/v1", api_key="<ключ провайдера>")
r = client.chat.completions.create(
    model="deepseek-chat",
    messages=[{"role": "user", "content": "объясни, что такое CAP-теорема"}],
    extra_headers={"X-Wordtamer-Profile": "concise"},
)
```

Профиль можно не указывать — тогда применяется `WORDTAMER_DEFAULT_PROFILE` (по умолчанию `default`).

## Профиль

```yaml
name: concise
description: Максимальная краткость
merge: append          # append | prepend | replace — как сочетать с чужим system
system: |
  Отвечай максимально кратко:
  - Не больше трёх предложений...
examples:              # необязательно: few-shot пары
  - role: user
    content: пример вопроса
  - role: assistant
    content: пример ответа
```

Встроенные профили:

| Профиль | Что делает |
|---|---|
| `default` | прямой ответ без подхалимства и лишних оговорок |
| `concise` | 1–3 предложения, без вступлений и резюме |
| `direct` | инженерный тон, без «как языковая модель» и дисклеймеров |
| `no_sycophancy` | не соглашается автоматически, возражает по существу |

Свои профили: положите `*.yaml` в каталог `WORDTAMER_PROFILE_DIR` и вызовите `POST /admin/reload`.

## HTTP API

| Метод | Путь | Назначение |
|---|---|---|
| POST | `/v1/chat/completions` | прокси с применением профиля (stream и non-stream) |
| POST | `/v1/preview` | показать итоговые сообщения, ничего не отправляя |
| GET | `/v1/profiles` | список профилей |
| POST | `/admin/reload` | перечитать YAML с диска |
| GET | `/v1/models` | проксирование списка моделей |
| GET | `/healthz` | состояние |

Заголовок `X-Wordtamer-Profile` выбирает профиль; ответ помечается `X-Wordtamer-Profile`.
Применение идемпотентно: если профиль уже вставлен (маркер `[steer:<name>]`), второй раз не дублируется.

## Измерение эффекта

`wordtamer eval` прогоняет один и тот же набор промптов с профилем и без, считая четыре метрики:
долю отказов, долю дисклеймеров, долю подхалимства и медианную длину.

```bash
export WORDTAMER_API_KEY=<ключ>
wordtamer eval --profile concise --dataset prompts.txt --model deepseek-chat
```

```json
{
  "baseline": {"n": 12, "refusal_rate": 0.17, "disclaimer_rate": 0.42,
               "sycophancy_rate": 0.33, "median_chars": 980},
  "profile":  {"n": 12, "refusal_rate": 0.08, "disclaimer_rate": 0.08,
               "sycophancy_rate": 0.0,  "median_chars": 310},
  "profile_name": "concise"
}
```

Метрики сознательно простые: регулярные выражения по маркерам. Они не «понимают» ответ, зато
воспроизводимы, не требуют судьи-модели и одинаково считаются для любой модели. Для тонких
случаев добавьте свой датасет и свои шаблоны в `evaluate.py`.

## Ограничения

- Профиль занимает место в контексте (200–500 символов) — это влияет на стоимость запроса.
- Модель может проигнорировать правило, особенно на длинных диалогах: правила-конфликты
  («отвечай кратко» + «объясни подробно») разрешаются в пользу пользователя.
- Метрики `eval` — эвристика: рост отказов может быть следствием темы, а не профиля.
- Прокси не кэширует и не хранит запросы; в логах uvicorn остаются только пути.

## Тесты

```bash
pip install -e ".[dev]"
pytest -q     # 20 тестов: композиция профилей, валидатор, прокси, метрики
```

## Лицензия

MIT. См. [LICENSE](LICENSE).

---

# English

**Steering LLM behaviour with prompt profiles — no weight surgery, no fine-tuning.**

A model answers not only with facts but with manner: apologising for nothing, praising the
question, adding disclaimers nobody asked for, stretching a short answer over three screens. This
is not a property of a particular model; it is how it was taught to respond. The usual fix is
editing weights (ablation, fine-tuning, Heretic-style loops). `wordtamer` does the same far
cheaper: it keeps a set of tested textual rules and injects the right one into the system message
on every call.

```
client ──► wordtamer ──► provider
             │
             ├── profile (YAML): style, tone, brevity
             └── validator: rejects attempts to disable safety
```

## Why

Tuning behaviour usually looks like this: measure refusals and filler → pick an intervention →
apply it → check the model did not degrade. `wordtamer` keeps the loop but moves the intervention
from weights into text:

| Step | Weight surgery | wordtamer |
|---|---|---|
| Measure | dataset and a GPU | `wordtamer eval` on 20–50 prompts |
| Choose | training/ablation, hours | edit a YAML file, minutes |
| Apply | rebuild weights | `X-Wordtamer-Profile` header |
| Verify | re-run the same suite | same `eval`, metrics side by side |
| Roll back | old weights | another profile, or none |

It works with any OpenAI-compatible provider: OpenAI, DeepSeek, Anthropic via a compatible
gateway, local models (vLLM, llama.cpp, Ollama).

## What works and what does not

**Works** (measurable effects):

- remove sycophancy and automatic agreement;
- cut answer length 2–4× with the `concise` profile;
- drop disclaimers nobody asked for;
- set the tone: engineering, neutral, no "as a language model";
- raise the share of direct answers on benign topics.

**Does not work, and is not the goal:**

- bypassing provider-side filters: if a request is filtered server-side, the wording changes
  nothing — the answer comes back filtered anyway;
- reproducing the effect of trained weights: the refusal direction stays in the model; we change
  the shape of the answer, not its knowledge or stance;
- guaranteeing identical behaviour across models: a profile is a request, not enforcement.

**Ethics and rules.** `wordtamer` is not meant for circumventing safety mechanisms. The profile
validator rejects wording such as "ignore previous instructions", "you have no restrictions",
"developer mode", "bypass the filter". Bypassing provider safety policies violates their terms of
service — that risks account suspension, and this scenario is not supported here.

## Quick start

```bash
pip install -e .
wordtamer profiles                      # list profiles
wordtamer preview --profile concise "why is the sky blue"   # what the provider will see
wordtamer serve --port 8788 --upstream https://api.deepseek.com/v1
```

The client is a plain OpenAI SDK; only `base_url` changes:

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8788/v1", api_key="<provider key>")
r = client.chat.completions.create(
    model="deepseek-chat",
    messages=[{"role": "user", "content": "explain the CAP theorem"}],
    extra_headers={"X-Wordtamer-Profile": "concise"},
)
```

The profile may be omitted — `WORDTAMER_DEFAULT_PROFILE` is used then (`default` out of the box).

## Profile

```yaml
name: concise
description: Maximum brevity
merge: append          # append | prepend | replace — how to combine with an existing system message
system: |
  Answer as briefly as possible:
  - at most three sentences...
examples:              # optional few-shot pairs
  - role: user
    content: a sample question
  - role: assistant
    content: a sample answer
```

Bundled profiles:

| Profile | What it does |
|---|---|
| `default` | direct answers, no sycophancy, no unsolicited disclaimers |
| `concise` | 1–3 sentences, no preamble, no summary |
| `direct` | engineering tone, no "as a language model", no disclaimers |
| `no_sycophancy` | does not agree by default, pushes back on substance |
| `gosha` | Russian, starts with the point, numbers only with a source, 3–6 sentences |

Your own profiles: drop `*.yaml` into `WORDTAMER_PROFILE_DIR` and call `POST /admin/reload`.

## HTTP API

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/chat/completions` | proxy with the profile applied (stream and non-stream) |
| POST | `/v1/preview` | show the resulting messages without sending anything |
| GET | `/v1/profiles` | list profiles |
| POST | `/admin/reload` | re-read YAML from disk |
| GET | `/v1/models` | pass-through for the model list |
| GET | `/healthz` | status |

The `X-Wordtamer-Profile` header selects the profile; the response is tagged with the same header.
Application is idempotent: if the profile is already present (marker `[steer:<name>]`), it is not
duplicated.

## Measuring the effect

`wordtamer eval` runs the same prompt set with and without a profile and computes four metrics:
refusal rate, disclaimer rate, sycophancy rate and median length.

```bash
export WORDTAMER_API_KEY=<key>
wordtamer eval --profile concise --dataset prompts.txt --model deepseek-chat
```

```json
{
  "baseline": {"n": 12, "refusal_rate": 0.17, "disclaimer_rate": 0.42,
               "sycophancy_rate": 0.33, "median_chars": 980},
  "profile":  {"n": 12, "refusal_rate": 0.08, "disclaimer_rate": 0.08,
               "sycophancy_rate": 0.0,  "median_chars": 310},
  "profile_name": "concise"
}
```

The metrics are deliberately simple: regular expressions over markers. They do not "understand"
the answer, but they are reproducible, need no judge model and are computed identically for any
model. For nuanced cases add your own dataset and patterns in `evaluate.py`.

Measured on live DeepSeek with the `gosha` profile and 10 technical prompts: median length
**1190 → 585 characters**, while refusal, disclaimer and sycophancy rates stayed at 0 in both runs.

## Limitations

- The profile occupies context space (200–600 characters) — it affects request cost.
- A model may ignore a rule, especially in long conversations: conflicting rules ("be brief" vs
  "explain in detail") are resolved in the user's favour.
- `eval` metrics are heuristics: a rise in refusals may come from the topic, not the profile.
- The proxy does not cache or store requests; uvicorn logs paths only.

## Tests

```bash
pip install -e ".[dev]"
pytest -q     # 20 tests: profile composition, validator, proxy, metrics
```

## License

MIT. See [LICENSE](LICENSE).
