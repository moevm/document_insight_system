# Анализ изображений на проекторе

## Установка

```sh
uv venv --python 3.10
uv pip install -r requirements.txt
```

## Данные

Изображения и результаты разметки и изображения хранятся в [архиве на Google Диске](https://drive.google.com/file/d/11aZ03YGPXWQe64T7B7aVz1cXKhj0nsPI/view?usp=sharing).

   ```sh
   cd playground/dark_low_contrast_images
   unzip ~/Downloads/753_dark_low_contrast_results.zip
   ```

## Запуск

```sh
.venv/bin/streamlit run streamlit_app.py
```

Изображения для разметки лежат в `images/`, а результаты разметки в `data/labels.json`.
