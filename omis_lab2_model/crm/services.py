from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from typing import Protocol
from uuid import UUID, uuid4

from .model import Client, Task, TaskStatus
from .reporting import ExportResult


class IClientRepository(Protocol):
    def list(self): ...
    def save(self, client: Client, key=None): ...
    def findById(self, id): ...
    def findAll(self): ...
    def findByManager(self, managerId): ...


class ITaskRepository(Protocol):
    def list(self, client_id=None): ...
    def save(self, task: Task, key=None): ...
    def delete(self, client_id, key): ...
    def findById(self, id): ...
    def findByDate(self, day): ...
    def findOverdue(self): ...


class IUserRepository(Protocol):
    def findById(self, id): ...
    def authenticate(self, login, password, role): ...


class IValidationService(Protocol):
    def validateClient(self, data): ...


class IAccessControlService(Protocol):
    def checkPermission(self, user, action): ...
    def filterVisibleClients(self, user, clients): ...


@dataclass(frozen=True)
class ClientCreateDto:
    companyName: str
    contact: str
    phone: str
    email: str
    managerId: UUID | None
    finished: int = 0

    def toClient(self):
        return Client(self.companyName, self.contact, self.phone, self.email,
                      self.managerId, self.finished)


@dataclass(frozen=True)
class ClientUpdateDto(ClientCreateDto):
    pass


@dataclass(frozen=True)
class ClientDto:
    id: UUID
    companyName: str
    phone: str
    email: str
    managerId: UUID
    contact: str

    @classmethod
    def of(cls, client):
        return cls(client.id, client.companyName, client.phone, client.email, client.managerId, client.contact)


@dataclass(frozen=True)
class TaskDto:
    id: UUID
    description: str
    clientId: UUID
    assigneeId: UUID
    dueDate: date
    status: TaskStatus

    @classmethod
    def of(cls, task):
        return cls(task.id, task.description, task.clientId, task.assigneeId, task.dueDate, task.status)


class ValidationService:
    def validateClient(self, client):
        if not all((client.companyName, client.contact, client.phone, client.email, client.managerId)):
            raise ValueError('Заполните все поля и выберите менеджера.')
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', client.email):
            raise ValueError('Проверьте адрес электронной почты.')
        if not 7 <= len(re.sub(r'\D', '', client.phone)) <= 15:
            raise ValueError('Проверьте номер телефона.')


class ClientService:
    def __init__(self, repository: IClientRepository, db, validation: IValidationService,
                 access: IAccessControlService, user):
        self.repository = repository
        self.db = db
        self.validation = validation
        self.access = access
        self.user = user

    def list(self):
        return self.repository.list()

    def save(self, client, key=None):
        if not self.access.checkPermission(self.user, 'clients'):
            raise ValueError('Клиенты недоступны.')
        self.validation.validateClient(client)
        if key and not self.repository.findById(key):
            raise ValueError('Клиент больше недоступен.')
        with self.db.db:
            names = self.db.rows('select company from clients where id<>?', (key or '',))
            if any(row[0].casefold() == client.companyName.casefold() for row in names):
                raise ValueError('Компания уже зарегистрирована.')
            self.repository.save(client, key)

    def create(self, data: ClientCreateDto):
        client = data.toClient()
        self.save(client)
        return client.id

    def update(self, key, data: ClientUpdateDto):
        self.save(data.toClient(), key)

    def get(self, id):
        client = self.repository.findById(id)
        return ClientDto.of(client) if client else None

    def search(self, query):
        pattern = query.strip().casefold()
        clients = self.access.filterVisibleClients(self.user, self.repository.findAll())
        return [ClientDto.of(c) for c in clients
                if pattern in ' '.join((c.companyName, c.contact, c.phone, c.email)).casefold()]


class TaskService:
    def __init__(self, repository: ITaskRepository):
        self.repository = repository

    def list(self, client_id=None):
        return self.repository.list(client_id)

    def delete(self, client_id, key):
        self.repository.delete(client_id, key)

    def save(self, task, key=None):
        if not task.description or not task.assigneeId:
            raise ValueError('Введите описание и выберите исполнителя.')
        self.repository.save(task, key)

    def create(self, task):
        self.save(task)
        return task.id

    def get(self, taskId):
        task = self.repository.findById(taskId)
        if task is None:
            raise ValueError('Задача больше недоступна.')
        return task

    def reassign(self, taskId, userId):
        task = self.get(taskId)
        task.reassign(UUID(str(userId)))
        self.save(task, task.id)

    def complete(self, taskId):
        task = self.get(taskId)
        task.complete()
        self.save(task, task.id)

    def listToday(self, userId=None):
        tasks = {task.id: task for task in self.repository.findOverdue()}
        tasks.update({task.id: task for task in self.repository.findByDate(date.today())})
        return [TaskDto.of(task) for task in tasks.values() if task.status != TaskStatus.DONE
                and (userId is None or task.assigneeId == UUID(str(userId)))]


@dataclass(frozen=True)
class StoredFile:
    id: UUID
    clientId: UUID
    fileName: str
    path: str
    size: int

    def __getitem__(self, field):
        return self.fileName if field == 'name' else getattr(self, field)


class FileStorage:
    def __init__(self, db):
        self.db = db

    def store(self, clientId, file):
        path = Path(file)
        if path.stat().st_size > 20 * 1024**2:
            raise ValueError('Максимальный размер — 20 МБ.')
        with self.db.db:
            id = uuid4()
            self.db.db.execute('insert into files(id,client,name,content) values(?,?,?,?)',
                               (id, clientId, path.name, path.read_bytes()))
        return id

    def find(self, clientId):
        return [StoredFile(UUID(row['id']), UUID(str(clientId)), row['name'],
                           'sqlite:files/' + row['id'], row['size'])
                for row in self.db.rows('select id,name,length(content) size from files where client=?', (clientId,))]


class ExcelReportExporter:
    headers = ('Клиент', 'Сделки', 'Выручка, BYN', 'Ср. срок, дн.')

    def export(self, report, format, path):
        from openpyxl import Workbook
        if format != 'xlsx':
            raise ValueError('Поддерживается экспорт в XLSX.')
        book = Workbook()
        sheet = book.active
        sheet.title = 'Продажи'
        sheet.append(self.headers)
        for row in report.rows:
            sheet.append(tuple(row))
            sheet.cell(sheet.max_row,1).data_type = 's'
        for column, width in zip('ABCD', (32,14,20,30)):
            sheet.column_dimensions[column].width = width
        metrics = book.create_sheet('Показатели')
        metrics.append(('Конверсия', report.conversion))
        metrics['B1'].number_format = '0.0%'
        metrics.append(('Отток', report.churn))
        metrics['B2'].number_format = '0.0%'
        duration = report.avgDealDuration
        metrics.append(('Средняя длительность, дней', duration.total_seconds()/86400 if duration is not None else None))
        book.save(path)
        return ExportResult(Path(path))

