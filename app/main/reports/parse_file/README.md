# Создание и обновления корпуса ParsedText

```bash
docker compose exec worker python3 -c "from app.main.reports.parse_file.corpus import build_parsed_text_corpus; print(build_parsed_text_corpus())"
```

Режимы:

```python
build_parsed_text_corpus('all')
build_parsed_text_corpus('newer')
build_parsed_text_corpus('since', '2026-01-01T00:00:00+03:00')
build_parsed_text_corpus(
    mode='since',
    since='2026-01-01T00:00:00+03:00',
    until='2026-01-31T23:59:59+03:00',
    criteria={'BaseReportCriterionPack'},
    document_type={'document', 'markdown'},
)
```

- `all` — пересобрать корпус для всех документов;
- `newer` — только если последняя проверка новее сохранённого `source_check_id`;
- `since` — пересобрать документы, у которых есть проверка в заданном диапазоне дат.

Учитываются завершённые проверки, не помеченные как is_failed.

Дополнительные фильтры:

- `since` и `until` — включительный диапазон дат создания проверки;
- `criteria` — строка или набор строк — критериев;
- `document_type` — строка или набор из `document`, `markdown`, `presentation`.
- В результате `processed` — число созданных или обновлённых записей корпуса, `skipped` — пропущенных документов, `failed` — ошибок; детали ошибок находятся в `errors`.
