from dataclasses import dataclass

from .model import (ROOT, AccessControlService, ClientRepository, TaskRepository,
                    DealRepository, CallRepository, UserRepository)
from .notifications import EmailNotifier, NotificationService
from .reporting import BackgroundJobRunner, ReportService
from .services import ClientService, TaskService, ValidationService, FileStorage, ExcelReportExporter


@dataclass(frozen=True)
class Session:
    users: UserRepository
    access: AccessControlService
    clients: ClientService
    tasks: TaskService
    deals: DealRepository
    calls: CallRepository
    storage: FileStorage
    notifications: NotificationService
    reports: ReportService
    background: BackgroundJobRunner


class AppInjector:
    def __init__(self, database):
        self.database = database
        self.users = UserRepository(database)

    def createSession(self, user):
        db = self.database
        access = AccessControlService(db, user)
        client_repository = ClientRepository(access)
        task_repository = TaskRepository(access)
        deals = DealRepository(access)
        runner = BackgroundJobRunner()
        notifier = NotificationService(db, EmailNotifier(ROOT / 'data' / 'outbox'))
        return Session(
            self.users, access, ClientService(client_repository, db, ValidationService(), access, user),
            TaskService(task_repository), deals, CallRepository(access), FileStorage(db), notifier,
            ReportService(deals, client_repository, ExcelReportExporter(), runner), runner)
