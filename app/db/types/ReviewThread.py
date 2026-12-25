from dataclasses import dataclass, field


@dataclass
class ReviewThread:
    work_id: str
    note_id: str
    author: str
    state: str = 'todo'
    revision: int = 1
    response: dict | None = None
    events: list[dict] = field(default_factory=list)

    @property
    def id(self):
        return f'{self.work_id}:{self.note_id}'
