from dataclasses import dataclass, field


@dataclass
class TeacherComment:
    id: str
    check_id: str
    version: str
    author: str
    comment: str
    page: int
    rect: list[float] | None = None
    revision: int = 1
    status: str = 'confirmed'
    history: list[dict] = field(default_factory=list)

    @property
    def link(self):
        return f'/results/{self.check_id}#review={self.id}&page={self.page}'
