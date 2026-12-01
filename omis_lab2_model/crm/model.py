from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from .notifications import install

ROOT = Path(__file__).resolve().parent.parent
sqlite3.register_adapter(UUID, lambda value: value.hex)


class Role(StrEnum):
    MANAGER = 'Менеджер'
    DIRECTOR = 'Руководитель'
    ADMIN = 'Администратор'


class TaskStatus(StrEnum):
    NEW = 'Новая'
    IN_PROGRESS = 'В работе'
    DONE = 'Выполнено'


class Priority(StrEnum):
    LOW = 'Низкий'
    MEDIUM = 'Средний'
    HIGH = 'Высокий'


ROLES = tuple(Role)
STATUSES = tuple(TaskStatus)
PRIORITIES = tuple(Priority)


@dataclass
class User:
    id: UUID
    name: str
    role: Role
    department: str = ''

    def __post_init__(self):
        self.id = UUID(str(self.id))
        self.role = Role(self.role)


@dataclass
class Client:
    companyName: str
    contact: str
    phone: str
    email: str
    managerId: UUID | None
    finished: int = 0
    id: UUID = field(default_factory=uuid4)
    isOverdueHighlighted: bool = False

    def isOverdue(self) -> bool:
        return self.isOverdueHighlighted


@dataclass
class Task:
    clientId: UUID
    description: str
    assigneeId: UUID
    priority: Priority
    dueDate: date
    status: TaskStatus
    id: UUID = field(default_factory=uuid4)

    def complete(self):
        self.status = TaskStatus.DONE

    def reassign(self, userId: UUID):
        self.assigneeId = userId

    def isOverdue(self) -> bool:
        return self.dueDate < date.today() and self.status != TaskStatus.DONE


@dataclass
class Deal:
    amount: Decimal
    createdAt: datetime
    closedAt: datetime | None
    clientId: UUID | None = None
    id: UUID = field(default_factory=uuid4)

    def duration(self) -> timedelta | None:
        return self.closedAt - self.createdAt if self.closedAt else None


@dataclass
class Call:
    date: datetime
    result: str
    clientId: UUID | None = None
    id: UUID = field(default_factory=uuid4)


class UserRepository:
    def __init__(self, db):
        self.db = db

    def findById(self, id):
        rows = self.db.rows('select id,name,role,department from users where id=?', (id,))
        return User(**dict(rows[0])) if rows else None

    @staticmethod
    def credentials(password):
        salt = uuid4().bytes
        return salt, pbkdf2_hmac('sha256', password.encode(), salt, 310_000)

    def authenticate(self, login, password, role):
        rows = self.db.rows('select * from users where login=? and active=1', (login,))
        if not rows:
            return None
        row = rows[0]
        digest = pbkdf2_hmac('sha256', password.encode(), row['salt'], 310_000)
        if compare_digest(digest, row['password_hash']) and row['role'] == role:
            return self.findById(row['id'])
        return None

    def save(self, name, login, role, department, active, password, id=None):
        with self.db.db as connection:
            if id is not None:
                connection.execute('update users set name=?,login=?,role=?,department=?,active=? where id=?',
                                   (name, login, role, department, active, id))
                if password:
                    connection.execute('update users set salt=?,password_hash=? where id=?',
                                       (*self.credentials(password), id))
            else:
                connection.execute('insert into users(id,name,login,role,department,active,salt,password_hash) '
                                   'values(?,?,?,?,?,?,?,?)',
                                   (uuid4(), name, login, role, department, active, *self.credentials(password)))


class Database:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('pragma foreign_keys=on')

        if self.rows("select 1 from sqlite_master where name='clients'"):
            install(self.db)

    def rows(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()

    def initialize(self):
        self.db.executescript("""
        create table users(id text primary key,name text,role text,department text,active integer default 1,
                           login text collate nocase unique,salt blob,password_hash blob);
        create table clients(id text primary key,company text collate nocase unique,contact text,phone text,email text,manager text references users);
        create table tasks(id text primary key,client text references clients,description text,assignee text references users,priority text,due text,status text);
        create table deals(id text primary key,client text references clients,amount text,created text,closed text);
        create table calls(id text primary key,client text references clients,day text,result text);
        create table files(id text primary key,client text references clients,name text,content blob);
        create table notices(id integer primary key,recipient text references users,message text,seen integer default 0);
        """)
        install(self.db)
        with self.db:
            staff = [
                ('Иван Петров',Role.MANAGER,'Продажи'), ('Мария Сидорова',Role.DIRECTOR,'Продажи'),
                ('Анна Соколова',Role.ADMIN,'Управление'), ('Елена Белова',Role.MANAGER,'Продажи'),
                ('Олег Кузнецов',Role.MANAGER,'Опт')]
            ids = [uuid4() for _ in staff]
            logins = ('manager', 'director', 'admin', 'elena', 'oleg')
            self.db.executemany('insert into users(id,name,role,department,login,salt,password_hash) values(?,?,?,?,?,?,?)',
                                [(id,*record,login,*UserRepository.credentials(login))
                                 for id,record,login in zip(ids,staff,logins)])
            today = date.today()
            for index, (company, owner) in enumerate([
                ('ООО «Ромашка»',0),('ИП Ковалёв',0),('ЗАО «Вектор»',3),('ООО «Гамма»',4)
            ], 1):
                client = uuid4()
                manager = ids[owner]
                due = today + timedelta(days=index-3)
                self.db.execute('insert into clients(id,company,contact,phone,email,manager) values(?,?,?,?,?,?)',
                                (client,company,f'Контакт {index}',f'+37529123456{index}',f'client{index}@example.org',manager))
                self.db.execute('insert into tasks values(?,?,?,?,?,?,?)',
                                (uuid4(),client,'Уточнить условия поставки',manager,Priority.MEDIUM,due.isoformat(),TaskStatus.NEW))
                self.db.execute('insert into calls values(?,?,?,?)',
                                (uuid4(),client,datetime.combine(today,time(10)).isoformat(),'Уточнили сроки поставки'))
                self.db.execute('insert into deals values(?,?,?,?,?)',
                                (uuid4(),client,str(index*1250),(today-timedelta(days=6)).isoformat(),
                                 today.isoformat() if index%2 else None))


class AccessControlService:
    def __init__(self, db, user):
        self.db, self.user = db, user

    def users(self):
        condition, args = '1', ()
        if self.user.role == ROLES[0]:
            condition, args = 'id=?', (self.user.id,)
        elif self.user.role == ROLES[1]:
            condition, args = 'department=?', (self.user.department,)
        return self.db.rows('select * from users where '+condition+' order by name',args)

    def managers(self):
        return [u for u in self.users() if u['role']==ROLES[0] and u['active']]

    def scope(self):
        ids = [u['id'] for u in self.users()]
        return 'select id from clients where manager in ('+','.join('?' for _ in ids)+')', ids


    def checkPermission(self, user, action):
        active = self.db.rows('select role, active from users where id=?', (user.id,))
        return bool(active and active[0]['active'] and
                    (action != 'analytics' or active[0]['role'] in (Role.DIRECTOR, Role.ADMIN)) and
                    (action != 'settings' or active[0]['role'] == Role.ADMIN))

    def filterVisibleClients(self, user, clients):
        scope, args = AccessControlService(self.db, user).scope()
        visible = {UUID(row['id']) for row in self.db.rows(scope, args)}
        return [client for client in clients if client.id in visible]


class ClientRepository:
    def __init__(self, access):
        self.access = access
        self.db = access.db

    def list(self):
        scope, args = self.access.scope()
        return self.db.rows('select c.*,u.name owner,u.department from clients c join users u on u.id=c.manager where c.id in ('+scope+') order by company',args)

    def save(self, client, key=None):
        if client.managerId is None or client.managerId.hex not in {r['id'] for r in self.access.managers()}:
            raise ValueError('Выберите активного менеджера из доступного отдела.')
        args = (client.companyName, client.contact, client.phone, client.email, client.managerId, client.finished)
        if key is None:
            self.db.db.execute('insert into clients(id,company,contact,phone,email,manager,finished) values(?,?,?,?,?,?,?)',(client.id,*args))
        else:
            self.db.db.execute('update clients set company=?,contact=?,phone=?,email=?,manager=?,finished=? where id=?',(*args,key))


    @staticmethod
    def from_row(row):
        return Client(row['company'], row['contact'], row['phone'], row['email'], UUID(row['manager']),
                      row['finished'], UUID(row['id']))

    def findAll(self):
        return [self.from_row(row) for row in self.list()]

    def findById(self, id):
        key = UUID(str(id))
        return next((client for client in self.findAll() if client.id == key), None)

    def findByManager(self, managerId):
        manager = UUID(str(managerId))
        return [client for client in self.findAll() if client.managerId == manager]


class TaskRepository:
    def __init__(self, access):
        self.access = access

    def list(self, client_id=None):
        scope, args = self.access.scope()
        sql = ('select t.*,c.company,u.name owner from tasks t join clients c on c.id=t.client '
               'join users u on u.id=t.assignee where t.client in (' + scope + ')')
        if client_id is not None:
            sql += ' and t.client=?'
            args = (*args, client_id)
        return self.access.db.rows(sql + ' order by t.due, t.id', args)

    def save(self, task, key=None):
        db = self.access.db.db
        scope, args = self.access.scope()
        values = (task.clientId, task.description, task.assigneeId, task.priority, task.dueDate.isoformat(), task.status)
        with db:
            if not self.access.db.rows('select id from clients where id=? and id in (' + scope + ')',
                                       (task.clientId, *args)):
                raise ValueError('Клиент больше недоступен.')
            if key is None:
                db.execute('insert into tasks(id,client,description,assignee,priority,due,status) values(?,?,?,?,?,?,?)', (task.id,*values))
            else:
                cursor = db.execute(
                    'update tasks set client=?,description=?,assignee=?,priority=?,due=?,status=? '
                    'where id=? and client in (' + scope + ')', (*values, key, *args))
                if cursor.rowcount != 1:
                    raise ValueError('Задача больше недоступна.')


    def delete(self, client_id, key):
        scope, args = self.access.scope()
        with self.access.db.db as db:
            cursor = db.execute('delete from tasks where id=? and client=? and client in (' + scope + ')',
                                (key, client_id, *args))
            if cursor.rowcount != 1:
                raise ValueError('Задача больше недоступна.')


    @staticmethod
    def from_row(row):
        return Task(UUID(row['client']), row['description'], UUID(row['assignee']), Priority(row['priority']),
                    date.fromisoformat(row['due']), TaskStatus(row['status']), UUID(row['id']))

    def findById(self, id):
        key = UUID(str(id)).hex
        return next((self.from_row(r) for r in self.list() if r['id']==key), None)

    def findByDate(self, day):
        return [self.from_row(r) for r in self.list() if r['due']==day.isoformat()]

    def findOverdue(self):
        tasks = [self.from_row(r) for r in self.list()]
        return [task for task in tasks if task.isOverdue()]


class CallRepository:
    def __init__(self, access):
        self.access = access

    def list(self, client_id):
        scope, args = self.access.scope()
        return self.access.db.rows(
            'select id,day,result from calls where client=? and client in (' + scope + ') '
            'order by day desc, id desc', (client_id, *args))

    def save(self, client_id, call, key=None):
        if not call.result.strip():
            raise ValueError('Введите результат звонка.')
        scope, args = self.access.scope()
        with self.access.db.db as db:
            if key is None:
                cursor = db.execute(
                    'insert into calls(id,client,day,result) select ?,id,?,? from clients '
                    'where id=? and id in (' + scope + ')', (call.id, call.date.isoformat(), call.result, client_id, *args))
            else:
                cursor = db.execute(
                    'update calls set day=?,result=? where id=? and client=? and client in ('
                    + scope + ')', (call.date.isoformat(), call.result, key, client_id, *args))
            if cursor.rowcount != 1:
                raise ValueError('Клиент или звонок больше недоступны.')

    def delete(self, client_id, key):
        scope, args = self.access.scope()
        with self.access.db.db as db:
            cursor = db.execute('delete from calls where id=? and client=? and client in (' + scope + ')',
                                (key, client_id, *args))
            if cursor.rowcount != 1:
                raise ValueError('Звонок больше недоступен.')


class DealRepository:
    def __init__(self, access):
        self.access = access

    def list(self, client_id):
        scope, args = self.access.scope()
        return self.access.db.rows(
            'select id, amount, created, closed from deals where client=? and client in ('
            + scope + ') order by created desc, id desc', (client_id, *args))

    def save(self, client_id, deal, deal_id=None):
        if not Decimal('0.01') <= deal.amount <= 999_999_999:
            raise ValueError('Введите сумму от 0,01 до 999 999 999 BYN.')
        if deal.closedAt and deal.closedAt < deal.createdAt:
            raise ValueError('Дата закрытия не может быть раньше даты открытия.')
        scope, args = self.access.scope()
        values = (str(deal.amount), deal.createdAt.isoformat(), deal.closedAt.isoformat() if deal.closedAt else None)
        with self.access.db.db as connection:
            if deal_id is None:
                cursor = connection.execute(
                    'insert into deals(id,client,amount,created,closed) select ?,id,?,?,? from clients '
                    'where id=? and id in (' + scope + ')', (deal.id, *values, client_id, *args))
            else:
                cursor = connection.execute(
                    'update deals set amount=?, created=?, closed=? where id=? and client=? '
                    'and client in (' + scope + ')', (*values, deal_id, client_id, *args))
            if cursor.rowcount != 1:
                raise ValueError('Клиент или сделка больше недоступны.')

    def delete(self, client_id, deal_id):
        scope, args = self.access.scope()
        with self.access.db.db as connection:
            cursor = connection.execute(
                'delete from deals where id=? and client=? and client in (' + scope + ')',
                (deal_id, client_id, *args))
            if cursor.rowcount != 1:
                raise ValueError('Сделка больше недоступна.')


    def findByPeriod(self, period):
        scope, args = self.access.scope()
        rows = self.access.db.rows(
            'select * from deals where client in (' + scope + ') '
            'and (substr(created,1,10) between ? and ? or substr(closed,1,10) between ? and ?)',
            (*args, period.start.isoformat(), period.end.isoformat(),
             period.start.isoformat(), period.end.isoformat()))
        return [Deal(Decimal(r['amount']), datetime.fromisoformat(r['created']),
                     datetime.fromisoformat(r['closed']) if r['closed'] else None,
                     UUID(r['client']), UUID(r['id'])) for r in rows]
