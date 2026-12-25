from dataclasses import dataclass, field


@dataclass
class Group:
    name: str
    teachers: list[str] = field(default_factory=list)
    revision: int = 0

    def pack(self):
        return {'_id': self.name, 'teachers': self.teachers, 'revision': self.revision}
