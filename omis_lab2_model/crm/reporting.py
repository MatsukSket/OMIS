from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @classmethod
    def lastDays(cls, days):
        end = date.today()
        return cls(end - timedelta(days=days - 1), end)

    def contains(self, timestamp):
        return timestamp is not None and self.start <= timestamp.date() <= self.end


@dataclass(frozen=True)
class ReportParams:
    period: Period
    managerId: UUID | None = None
    department: str | None = None


@dataclass(frozen=True)
class SalesRow:
    company: str
    total: int
    revenue: Decimal
    duration: Decimal | None

    def __getitem__(self, field):
        return getattr(self, field)

    def __iter__(self):
        return iter((self.company, self.total, self.revenue, self.duration))


@dataclass(frozen=True)
class Report:
    conversion: Decimal
    churn: Decimal
    avgDealDuration: timedelta | None
    rows: tuple[SalesRow, ...]


class ConversionCalculator:
    def calc(self, leads, deals):
        ids = {lead.id for lead in leads}
        converted = {deal.clientId for deal in deals if deal.closedAt} & ids
        return Decimal(len(converted)) / len(ids) if ids else Decimal(0)


class ChurnCalculator:
    def calc(self, clients, deals, period):
        retained = {deal.clientId for deal in deals if period.contains(deal.closedAt)}
        lost = sum(bool(client.finished) and client.id not in retained for client in clients)
        return Decimal(lost) / len(clients) if clients else Decimal(0)


class DealDurationCalculator:
    def calc(self, deals):
        durations = [duration for deal in deals if (duration := deal.duration()) is not None]
        return sum(durations, timedelta()) / len(durations) if durations else None


class ExportFormat(StrEnum):
    XLSX = 'xlsx'


@dataclass(frozen=True)
class ExportResult:
    path: Path


class IReportExporter(Protocol):
    def export(self, report: Report, format: ExportFormat, path: Path) -> ExportResult: ...


class IBackgroundJobRunner(Protocol):
    def run(self, job) -> UUID: ...
    def future(self, job_id): ...


class BackgroundJobRunner:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='crm-report')
        self.jobs = {}

    def run(self, job):
        key = uuid4()
        self.jobs[key] = self.executor.submit(job)
        return key

    def future(self, job_id):
        return self.jobs[job_id]

    def forget(self, job_id):
        self.jobs.pop(job_id, None)

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=True)


class IDealRepository(Protocol):
    def findByPeriod(self, period): ...


class ReportService:
    def __init__(self, deals: IDealRepository, clients, exporter: IReportExporter,
                 background: IBackgroundJobRunner):
        self.deals = deals
        self.clients = clients
        self.exporter = exporter
        self.background = background
        self.conversion = ConversionCalculator()
        self.churn = ChurnCalculator()
        self.duration = DealDurationCalculator()

    def _snapshot(self, params):
        clients = (self.clients.findByManager(params.managerId) if params.managerId
                   else self.clients.findAll())
        if params.department:
            ids = {UUID(row['id']) for row in self.clients.list()
                   if row['department'] == params.department}
            clients = [client for client in clients if client.id in ids]
        deals = self.deals.findByPeriod(params.period)
        return clients, deals, params.period

    def _calculate(self, clients, deals, period):
        closed = {}
        for deal in deals:
            if period.contains(deal.closedAt):
                closed.setdefault(deal.clientId, []).append(deal)
        rows = []
        scoped_deals = []
        for client in clients:
            sales = closed.get(client.id, [])
            scoped_deals.extend(sales)
            duration = self.duration.calc(sales)
            days = Decimal(str(duration.total_seconds()/86400)).quantize(Decimal('0.1')) if duration is not None else None
            rows.append(SalesRow(client.companyName, len(sales),
                                 sum((deal.amount for deal in sales), Decimal(0)), days))
        return Report(self.conversion.calc(clients, scoped_deals), self.churn.calc(clients, deals, period),
                      self.duration.calc(scoped_deals), tuple(sorted(rows, key=lambda row: -row.revenue)))

    def build(self, params):
        return self._calculate(*self._snapshot(params))

    def export(self, report, format, path):
        return self.exporter.export(report, format, path)

    def schedule(self, params):
        snapshot = self._snapshot(params)
        return self.background.run(lambda: self._calculate(*snapshot))
