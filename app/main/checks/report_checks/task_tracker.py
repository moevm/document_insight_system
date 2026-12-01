import re

from app.main.reports.section_patterns import INTRODUCTION_TITLE

from ..base_check import BaseReportCriterion, answer, morph

TASKS_MARKER = "задач"
STOP_MARKERS = [
    "объект",
    "актуальность",
    "цель",
    "предмет",
]

class ReportTaskTracker(BaseReportCriterion):
    label = "Проверка количества задач и их недопустимости"
    _description = 'Не пропускать задачи из серии "доделать, решить, описать" и проверить количество задач'
    id = 'report_task_tracker'

    def __init__(
        self,
        file_info,
        deny_list=('доделать', 'решить', 'описать'),
        min_count_tasks=3,
        max_count_tasks=5,
    ):
        super().__init__(file_info)
        self.chapter = INTRODUCTION_TITLE
        self.chapters = []
        self.tasks_marker = TASKS_MARKER
        self.stop_markers = STOP_MARKERS
        self.deny_list = [morph.parse(word.lower())[0].normal_form for word in deny_list]
        self.min_count_tasks = min_count_tasks
        self.max_count_tasks = max_count_tasks

    def late_init(self):
        self.chapters = self.file.make_chapters(self.file_type['report_type'])

    def check(self):
        if not self.has_enough_pages():
            return answer(False, "В отчете недостаточно страниц. Нечего проверять.")
        self.late_init()
        
        tasks = self.find_tasks()
        
        if not tasks and self.min_count_tasks > 0:
            return answer(False, f"Не обнаружен раздел '{self.chapter}' или не обнаружены задачи")
        
        if not (self.min_count_tasks <= len(tasks) <= self.max_count_tasks):
            return answer(
                False,
                f"Количество задач должно быть в промежутке [{self.min_count_tasks};{self.max_count_tasks}]." +
                f" Найдено задач: {len(tasks)}"
            )
        
        if finded_deny_words := self._find_deny_words(tasks):
            return answer(
                False, f'Задачи не должны содержать слова: {self.deny_list}! Обнаруженные слова: {finded_deny_words}.'
            )
        
        return answer(True, "Проверка пройдена!")
        
    def find_tasks(self):
        intro_index = self._find_intro_index()
        if intro_index is None:
            return []
        
        tasks = self._collect_tasks(self.chapters[intro_index], started=False)
        if tasks:
            return tasks
        
        next_chapter = self.chapters[intro_index + 1] if intro_index + 1 < len(self.chapters) else None
        if next_chapter and self.tasks_marker in next_chapter["text"].lower():
            return self._collect_tasks(next_chapter, started=True)
        
        return []

    def _find_intro_index(self):
        for index, chapter in enumerate(self.chapters):
            if self.chapter.lower() in chapter["text"].lower():
                return index
        return None

    def _collect_tasks(self, chapter, started):
        tasks = []
        for paragraph in chapter["child"]:
            text = paragraph["text"]
            lowered = text.lower().strip()
            
            if not started:
                if self.tasks_marker in lowered:
                    started = True
                continue
            
            if any(lowered.startswith(stop) for stop in self.stop_markers):
                break
            
            if lowered:
                tasks.append(text)
        return tasks

    def _find_deny_words(self, tasks):
        word_in_docs = []
        
        for task in tasks:
            for word in re.split(r'\s+', task.strip()):
                normal_form = morph.parse(word.lower())[0].normal_form
                if normal_form in self.deny_list:
                    word_in_docs.append(normal_form)
        return word_in_docs
