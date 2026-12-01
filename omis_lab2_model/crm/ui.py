from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from pathlib import Path
import sqlite3

from PySide6.QtCore import QDate, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QWidget, QDialog, QMainWindow, QLabel, QLineEdit, QPushButton, QComboBox,
    QVBoxLayout, QHBoxLayout, QDialogButtonBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QFrame, QMessageBox,
    QFileDialog, QDateEdit, QTabWidget, QCheckBox, QSpinBox, QDoubleSpinBox, QGroupBox, QListWidget, QListWidgetItem
)
from .model import Task, Deal, Call, ROLES, PRIORITIES, STATUSES, Priority, TaskStatus
from .reporting import ExportFormat, Period, ReportParams
from .services import ClientCreateDto, ClientUpdateDto, IUserRepository


STYLE = """
QWidget {font: 10pt 'Segoe UI';color:#182230;}
QMainWindow,QWidget#page {background:#f3f4f6;}
QDialog {background:white;}
QFrame#sidebar {background:#121826;}
QFrame#sidebar QLabel {color:#e6ebf3;}
QFrame#sidebar QLabel#profile {color:#aab5c8;}
QPushButton {background:white;border:1px solid #dce1e8;border-radius:7px;padding:7px 12px;font-weight:600;}
QPushButton:hover {background:#eef2ff;}
QPushButton:disabled {color:#8791a1;background:#f4f5f7;}
QPushButton#primary {background:#365cdb;color:white;border-color:#365cdb;}
QPushButton#primary:hover {background:#294bc2;}
QPushButton#danger {color:#be2635;border-color:#f2c6cc;}
QFrame#sidebar QPushButton {text-align:left;color:#e2e8f0;background:transparent;border:0;padding:9px 12px;}
QFrame#sidebar QPushButton:hover {background:#222e43;}
QFrame#sidebar QPushButton:checked {background:#365cdb;color:white;}
QLabel#heading {font-size:19pt;font-weight:700;}
QLabel#brand {font-size:16pt;font-weight:700;}
QLabel#muted {color:#526078;}
QLabel#metric {font-size:18pt;font-weight:700;}
QLineEdit,QComboBox,QDateEdit,QSpinBox,QDoubleSpinBox {background:white;border:1px solid #dce1e8;border-radius:6px;padding:6px 8px;}
QLineEdit:focus,QComboBox:focus,QDateEdit:focus,QSpinBox:focus {border-color:#365cdb;}
QComboBox {combobox-popup:0;}
QComboBoxPrivateContainer {background:white;border:0;}
QComboBox QAbstractItemView {background:white;color:#182230;border:1px solid #dce1e8;selection-background-color:#365cdb;selection-color:white;}
QComboBox QAbstractItemView::item {background:white;color:#182230;padding:5px;}
QComboBox QAbstractItemView::item:selected,QComboBox QAbstractItemView::item:hover {background:#365cdb;color:white;}
QTableWidget {background:white;border:1px solid #e1e5eb;border-radius:8px;selection-background-color:#dfe8ff;selection-color:#182230;gridline-color:#edf0f4;}
QHeaderView::section {background:#f7f8fa;color:#4b566a;padding:8px;border:0;border-bottom:1px solid #e6eaf0;font-weight:700;}
QTabWidget::pane {background:white;border:1px solid #e1e5eb;border-radius:7px;}
QTabBar::tab {color:#526078;background:transparent;padding:8px 14px;}
QTabBar::tab:selected {color:#2950cd;border-bottom:2px solid #365cdb;font-weight:700;}
QGroupBox {background:white;border:1px solid #e1e5eb;border-radius:9px;margin-top:14px;padding:14px 10px 9px;font-weight:700;}
QGroupBox::title {subcontrol-origin:margin;left:12px;padding:0 4px;}
QListWidget {background:white;border:1px solid #e1e5eb;border-radius:8px;color:#182230;outline:0;}
QListWidget::item {padding:12px;border-bottom:1px solid #edf0f4;}
QListWidget::item:selected {background:#e5edff;color:#182230;}
QCalendarWidget {background:white;}
QCalendarWidget QWidget#qt_calendar_navigationbar {background:#eaf0fa;}
QCalendarWidget QToolButton {color:#172337;background:transparent;border:0;padding:4px 8px;font-weight:bold;}
QCalendarWidget QToolButton:hover {background:#d5e1f6;}
QCalendarWidget QMenu,QCalendarWidget QSpinBox {background:white;color:#172337;}
QCalendarWidget QMenu::item:selected {background:#385fe0;color:white;}
QCalendarWidget QAbstractItemView {background:white;alternate-background-color:#edf2fa;color:#172337;selection-background-color:#385fe0;selection-color:white;}
QCalendarWidget QAbstractItemView:disabled {color:#65748a;}
"""


def button(label, action, primary=False):
    b = QPushButton(label)
    if primary:
        b.setObjectName('primary')
    b.clicked.connect(lambda checked=False: action())
    return b


def title(text):
    w = QLabel(text)
    w.setObjectName('heading')
    return w


def muted(text):
    label = QLabel(text)
    label.setObjectName('muted')
    return label


def toolbar(layout, first, *actions, heading=False):
    row = QHBoxLayout()
    layout.addLayout(row)
    row.addWidget(first, 1 if heading or isinstance(first, QLineEdit) else 0)
    for widget in actions:
        row.addWidget(widget)
    if not heading and not isinstance(first, QLineEdit):
        row.addStretch()
    return row


def filter_options(rows, key, all_label):
    values = sorted({row[key] for row in rows if row[key]}, key=str.casefold)
    return combo([(None, all_label), *((value, value) for value in values)])


def color_cell(table, row, column, foreground, background):
    item = table.item(row, column)
    item.setForeground(QColor(foreground))
    item.setBackground(QColor(background))


def combo(options, current=None):
    w = QComboBox()
    for value, label in options:
        w.addItem(str(label), value)
    idx = w.findData(current)
    if idx >= 0:
        w.setCurrentIndex(idx)
    return w


def grid(headers, rows):
    w = QTableWidget(0, len(headers))
    w.setHorizontalHeaderLabels([label.upper() for label in headers])
    w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(38)
    w.setShowGrid(False)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    fill_grid(w, rows)
    return w


def fill_grid(table, rows):
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            table.setItem(i,j,QTableWidgetItem(str(value if value is not None else '—')))
    table.setCurrentCell(-1, -1)


def date_field(value=None):
    field = QDateEdit(QDate.fromString(value[:10], 'yyyy-MM-dd') if value else QDate.currentDate())
    field.setCalendarPopup(True)
    calendar = field.calendarWidget()
    calendar.setVerticalHeaderFormat(calendar.VerticalHeaderFormat.NoVerticalHeader)
    calendar.setMinimumWidth(300)
    field.setDisplayFormat('dd.MM.yyyy')
    return field


def paired_fields(left_label, left, right_label, right):
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    for caption, control in ((left_label, left), (right_label, right)):
        column = QVBoxLayout()
        label = QLabel(caption)
        label.setBuddy(control)
        column.addWidget(label)
        column.addWidget(control)
        layout.addLayout(column, 1)
    return row


def form(parent, caption, fields, save):
    dialog = QDialog(parent)
    dialog.setWindowTitle(caption)
    dialog.setMinimumWidth(500)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 18)
    layout.setSpacing(16)
    layout.addWidget(title(caption))
    entries = QVBoxLayout()
    entries.setSpacing(10)
    for name, widget in fields:
        if name:
            caption_label = QLabel(name)
            caption_label.setBuddy(widget)
            entries.addWidget(caption_label)
        entries.addWidget(widget)
    layout.addLayout(entries)
    actions = QDialogButtonBox()
    actions.addButton('Отмена',QDialogButtonBox.ButtonRole.RejectRole)
    actions.addButton('Сохранить',QDialogButtonBox.ButtonRole.AcceptRole).setObjectName('primary')
    def submit():
        try:
            save()
        except (ValueError, sqlite3.Error, OSError) as err:
            QMessageBox.warning(dialog,'Проверьте данные',str(err))
            return
        dialog.accept()
    actions.accepted.connect(submit)
    actions.rejected.connect(dialog.reject)
    layout.addWidget(actions)
    return dialog.exec()


class Login(QDialog):
    def __init__(self, users: IUserRepository):
        super().__init__()
        self.users = users
        self.user = None
        self.setWindowTitle('CRM · Вход')
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32,28,32,28)
        layout.addWidget(title('Вход в CRM'))
        layout.addWidget(muted('Демо: manager, director или admin. Пароль совпадает с логином.'))
        self.login = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for label, field in [('Логин',self.login),('Пароль',self.password)]:
            layout.addWidget(QLabel(label))
            layout.addWidget(field)
        for role, label in zip(ROLES,['менеджер','руководитель','администратор']):
            layout.addWidget(button('Войти как '+label,lambda r=role:self.enter(r),True))
        self.error = QLabel()
        layout.addWidget(self.error)

    def enter(self,role):
        if not self.login.text().strip() or not self.password.text():
            self.error.setText('Заполните логин и пароль.')
            return
        self.user = self.users.authenticate(self.login.text().strip(), self.password.text(), role)
        if self.user:
            self.accept()
        else:
            self.error.setText('Проверьте логин, пароль и выбранную роль.')


class ClientListView:
    def __init__(self, window, clients, tasks, deals, calls, storage, access):
        self.window = window
        self.clients = clients
        self.tasks = tasks
        self.deals = deals
        self.calls = calls
        self.storage = storage
        self.access = access

    def addClient(self):
        return self.client_form()

    def editClient(self, clientId):
        row = next((row for row in self.clients.list() if row['id'] == UUID(str(clientId)).hex), None)
        if row:
            return self.client_form(row)

    def search(self, query):
        return self.clients.search(query)

    def openClients(self):
        layout = self.window.page('Клиенты', self.window.scoped_title('клиенты'),
                           [button('+ Добавить клиента', self.addClient, True)])
        rows = self.clients.list()
        search = QLineEdit()
        search.setPlaceholderText('Поиск по компании, телефону или email')
        department = filter_options(rows, 'department', 'Все отделы')
        manager = filter_options(rows, 'owner', 'Все менеджеры')
        status = combo([(None, 'Все статусы'), (0, 'В работе'), (1, 'Завершено')])
        filters = [status]
        if self.window.user.role != ROLES[0]:
            filters.insert(0, manager)
        if self.window.user.role == ROLES[2]:
            filters.insert(0, department)
        toolbar(layout, search, *filters)
        count = muted('')
        layout.addWidget(count)
        tasks = {}
        for task in self.tasks.list():
            tasks.setdefault(task['client'], []).append(task)
        summaries = []
        for client in rows:
            pending = [task for task in tasks.get(client['id'], ()) if task['status'] != STATUSES[-1]]
            overdue = sum(task['due'] < date.today().isoformat() for task in pending)
            summaries.append((overdue, len(pending)))
        columns = [('Компания','company'),('Контакт','contact'),('Телефон','phone'),
                   ('Email','email'),('Менеджер','owner')]
        if self.window.user.role == ROLES[2]:
            columns.append(('Отдел', 'department'))
        table = grid([name for name, _ in columns]+['Задачи'], [
            [r[key] for _, key in columns] +
            [f'Просрочено: {late}' if late else f'Активных: {active}' if active else 'Нет активных']
            for r,(late,active) in zip(rows,summaries)])
        for i, (late, active) in enumerate(summaries):
            if late:
                for col in range(table.columnCount()):
                    color_cell(table, i, col, '#9d2534' if col == len(columns) else '#182230', '#fce9e9')
            elif active:
                color_cell(table, i, len(columns), '#80520b', '#fff4d9')
        layout.addWidget(table)
        def filter_rows():
            visible = 0
            query = search.text().strip().casefold()
            matching_ids = {client.id.hex for client in self.search(query)} if query else None
            for i,r in enumerate(rows):
                matched = matching_ids is None or r['id'] in matching_ids
                matched &= manager.currentData() in (None, r['owner'])
                matched &= department.currentData() in (None, r['department'])
                matched &= status.currentData() in (None, r['finished'])
                table.setRowHidden(i, not matched)
                visible += int(matched)
            count.setText(f'Клиентов найдено: {visible}')
            table.clearSelection()
            table.setCurrentCell(-1,-1)
        search.textChanged.connect(filter_rows)
        for field in filters:
            field.currentIndexChanged.connect(filter_rows)
        filter_rows()
        show = lambda:self.window.selected(table,rows,self.window.card_view.showDetails)
        table.doubleClicked.connect(lambda _:show())
        actions = QHBoxLayout()
        actions.addWidget(button('Открыть карточку', show))
        actions.addWidget(button('Открыть сделки', lambda: self.window.selected(
            table, rows, lambda client: self.window.card_view.card(client, show_deals=True))))
        actions.addStretch()
        layout.addLayout(actions)
        if self.window.user.role == ROLES[0]:
            preview = QGroupBox('Карточка клиента')
            preview_layout = QVBoxLayout(preview)
            contact = muted('')
            preview_layout.addWidget(contact)
            details = QTabWidget()
            preview_layout.addWidget(details)
            tables = [
                grid(['Описание', 'Приоритет', 'Статус'], []),
                grid(['Сумма, BYN', 'Открыта', 'Закрыта'], []),
                grid(['Дата', 'Результат'], []),
                grid(['Файл', 'Размер, байт'], []),
            ]
            for label, records in zip(('Задачи', 'Сделки', 'Звонки', 'Файлы'), tables):
                details.addTab(records, label)
            layout.addWidget(preview, 1)
            preview.setMinimumHeight(206)

            def preview_client():
                index = table.currentRow()
                preview.setVisible(index >= 0)
                if index < 0:
                    return
                client = rows[index]
                key = client['id']
                preview.setTitle(client['company'] + ' — карточка клиента')
                contact.setText('  ·  '.join(client[field] for field in ('contact', 'phone', 'email')))
                fill_grid(tables[0], [(t['description'], t['priority'], t['status']) for t in tasks.get(key, ())])
                fill_grid(tables[1], [(d['amount'], d['created'], d['closed'] or 'Открыта') for d in self.deals.list(key)])
                fill_grid(tables[2], [(c['day'], c['result']) for c in self.calls.list(key)])
                fill_grid(tables[3], [(f['name'], f['size']) for f in self.storage.find(key)])

            table.currentCellChanged.connect(preview_client)
            if rows:
                table.selectRow(0)
            else:
                preview.hide()

    def client_form(self,r=None):
        fields = [QLineEdit(r[k] if r else '') for k in ('company','contact','phone','email')]
        managers = combo([(u['id'],u['name']) for u in self.access.managers()],r['manager'] if r else None)
        finished = QCheckBox('Работа с клиентом завершена')
        finished.setChecked(bool(r and r['finished']))
        def save():
            vals = [f.text().strip() for f in fields]
            managerId = UUID(managers.currentData()) if managers.currentData() else None
            data = (*vals, managerId, int(finished.isChecked()))
            if r:
                self.clients.update(r['id'], ClientUpdateDto(*data))
            else:
                self.clients.create(ClientCreateDto(*data))
        company, contact, phone, email = fields
        contact_row = paired_fields('Контактное лицо', contact, 'Телефон', phone)
        if form(self.window, 'Редактирование клиента' if r else 'Новый клиент',
                [('Название компании', company), ('', contact_row), ('Email', email),
                 ('Менеджер', managers), ('', finished)], save):
            self.openClients()




class ClientCardView:
    def __init__(self, window, tasks, deals, calls, storage, db):
        self.window = window
        self.tasks = tasks
        self.deals = deals
        self.calls = calls
        self.storage = storage
        self.db = db

    def showDetails(self, record):
        self.card(record)

    def addTask(self, parent, client_id, record=None):
        return self.window.task_view.task_form(record, parent=parent, client_id=client_id)

    def attachFile(self, client_id, path):
        return self.storage.store(client_id, path)

    def records_tab(self, parent, client_id, repository, columns, labels, edit):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        table = grid([label for label, _ in columns], [])
        layout.addWidget(table)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        rows = []

        def refresh():
            rows[:] = repository.list(client_id)
            fill_grid(table, [[row[key] for _, key in columns] for row in rows])

        def edit_record(record=None):
            if edit(record):
                refresh()

        def edit_selected():
            self.window.selected(table, rows, edit_record)

        def delete(record):
            answer = QMessageBox.question(
                parent, labels[2], f'{labels[2]}?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    repository.delete(client_id, record['id'])
                except (ValueError, sqlite3.Error) as error:
                    QMessageBox.warning(parent, labels[2], str(error))
                refresh()

        actions.addWidget(button(labels[0], edit_record, True))
        actions.addWidget(button(labels[1], edit_selected))
        remove = button(labels[2], lambda: self.window.selected(table, rows, delete))
        remove.setObjectName('danger')
        actions.addWidget(remove)
        table.doubleClicked.connect(lambda _: edit_selected())
        refresh()
        return panel

    def call_form(self, parent, client_id, record):
        day = date_field(record['day'] if record else None)
        result = QLineEdit(record['result'] if record else '')

        def save():
            call = Call(datetime.fromisoformat(day.date().toString('yyyy-MM-dd')), result.text().strip(), UUID(str(client_id)))
            self.calls.save(client_id, call, record['id'] if record else None)

        return form(parent, 'Изменение звонка' if record else 'Новый звонок',
                    [('Дата звонка', day), ('Результат', result)], save)

    def deals_tab(self, parent, client_id):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        table = grid(['Сумма, BYN', 'Открыта', 'Закрыта'], [])
        layout.addWidget(table)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        rows = []

        def refresh():
            rows[:] = self.deals.list(client_id)
            fill_grid(table, [
                (r['amount'], QDate.fromString(r['created'][:10], 'yyyy-MM-dd').toString('dd.MM.yyyy'),
                 QDate.fromString(r['closed'][:10], 'yyyy-MM-dd').toString('dd.MM.yyyy')
                 if r['closed'] else 'Открыта')
                for r in rows
            ])

        def edit(record=None):
            amount = QDoubleSpinBox()
            amount.setRange(0.01, 999_999_999)
            amount.setDecimals(2)
            if record:
                amount.setValue(float(record['amount']))
            created = date_field(record['created'] if record else None)
            closed = date_field(record['closed'] if record else None)
            complete = QCheckBox('Сделка закрыта')
            complete.setChecked(bool(record and record['closed']))
            closed.setEnabled(complete.isChecked())
            complete.toggled.connect(closed.setEnabled)

            def save():
                deal = Deal(Decimal(str(amount.value())), datetime.fromisoformat(created.date().toString('yyyy-MM-dd')),
                            datetime.fromisoformat(closed.date().toString('yyyy-MM-dd')) if complete.isChecked() else None,
                            UUID(str(client_id)))
                self.deals.save(client_id, deal, record['id'] if record else None)

            if form(parent, 'Изменение сделки' if record else 'Новая сделка',
                    [('Сумма, BYN', amount), ('Дата открытия', created),
                     ('', complete), ('Дата закрытия', closed)], save):
                refresh()

        def delete(record):
            answer = QMessageBox.question(
                parent, 'Удаление сделки', f'Удалить сделку на {record["amount"]} BYN?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    self.deals.delete(client_id, record['id'])
                except (ValueError, sqlite3.Error) as error:
                    QMessageBox.warning(parent, 'Удаление сделки', str(error))
                refresh()

        def edit_selected():
            self.window.selected(table, rows, edit)

        actions.addWidget(button('+ Новая сделка', edit, True))
        actions.addWidget(button('Изменить сделку', edit_selected))
        remove = button('Удалить сделку', lambda: self.window.selected(table, rows, delete))
        remove.setObjectName('danger')
        actions.addWidget(remove)
        table.doubleClicked.connect(lambda _: edit_selected())
        refresh()
        return panel

    def card(self,r, *, show_deals=False):
        initial_changes = self.db.db.total_changes
        dialog = QDialog(self.window)
        dialog.setWindowTitle('Карточка клиента')
        dialog.resize(720,440)
        layout = QVBoxLayout(dialog)
        layout.addWidget(title(r['company']))
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)
        layout.addWidget(muted(f"Контактное лицо: {r['contact']}"))
        layout.addWidget(muted(f"Телефон: {r['phone']}   ·   Email: {r['email']}"))
        layout.addWidget(muted(f"Менеджер: {r['owner']}"))
        tabs = QTabWidget()
        layout.addWidget(tabs)
        files = self.storage.find(r['id'])
        client_id = r['id']
        tasks = self.records_tab(
            dialog, client_id, self.tasks,
            [('Описание', 'description'), ('Исполнитель', 'owner'), ('Срок', 'due'), ('Статус', 'status')],
            ('+ Новая задача', 'Изменить задачу', 'Удалить задачу'),
            lambda record: self.addTask(dialog, client_id, record))
        tabs.addTab(tasks, 'Задачи')
        deals = self.deals_tab(dialog, r['id'])
        tabs.addTab(deals, 'Сделки')
        calls = self.records_tab(
            dialog, client_id, self.calls, [('Дата', 'day'), ('Результат', 'result')],
            ('+ Новый звонок', 'Изменить звонок', 'Удалить звонок'),
            lambda record: self.call_form(dialog, client_id, record))
        tabs.addTab(calls, 'Звонки')
        ft = grid(['Файл','Размер, байт'],[(f['name'],f['size']) for f in files])
        tabs.addTab(ft,'Файлы')
        if show_deals:
            tabs.setCurrentWidget(deals)
        def attach():
            selected_file = QLineEdit()
            selected_file.setReadOnly(True)
            selected_file.setPlaceholderText('Файл не выбран')
            field = QWidget()
            controls = QHBoxLayout(field)
            controls.setContentsMargins(0, 0, 0, 0)
            def browse():
                path, _ = QFileDialog.getOpenFileName(field, 'Выбрать файл', '',
                                                       'Документы (*.pdf *.docx *.xlsx *.jpg *.png)')
                if path:
                    selected_file.setText(path)
            controls.addWidget(selected_file, 1)
            controls.addWidget(button('Выбрать файл', browse))

            def save():
                if not selected_file.text():
                    raise ValueError('Выберите файл для загрузки.')
                self.attachFile(client_id, selected_file.text())

            if form(dialog, 'Прикрепить файл',
                    [('Файл', field), ('', muted('PDF, DOCX, XLSX, JPG, PNG · до 20 МБ'))], save):
                files[:] = self.storage.find(r['id'])
                fill_grid(ft, [(f['name'], f['size']) for f in files])
                tabs.setCurrentWidget(ft)
        def download(f):
            target,_ = QFileDialog.getSaveFileName(dialog,'Сохранить файл',f['name'])
            if target:
                try:
                    Path(target).write_bytes(self.db.rows('select content from files where id=?',(f['id'],))[0][0])
                except OSError as err:
                    QMessageBox.warning(dialog,'Файл',str(err))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        actions.addWidget(button('Прикрепить файл',attach))
        actions.addWidget(button('Скачать файл',lambda:self.window.selected(ft,files,download)))
        actions.addStretch()
        actions.addWidget(button('Закрыть',dialog.reject))
        actions.addWidget(button('Редактировать',dialog.accept,True))
        if dialog.exec():
            self.window.client_view.editClient(client_id)
        elif self.db.db.total_changes != initial_changes:
            self.window.client_view.openClients()




class TaskDashboardView:
    def __init__(self, window, tasks, clients, access):
        self.window = window
        self.tasks = tasks
        self.clients = clients
        self.access = access

    def filterToday(self):
        return self.tasks.listToday()

    def reassignTask(self, taskId, userId):
        self.tasks.reassign(taskId, userId)
        self.openDashboard()

    def closeTask(self, taskId):
        self.tasks.complete(taskId)
        self.openDashboard()

    def openDashboard(self):
        layout = self.window.page('Задачи', self.window.scoped_title('задачи'),
                           [button('+ Новая задача', self.task_form, True)])
        rows = self.tasks.list()
        today = date.today().isoformat()
        priority = filter_options(rows, 'priority', 'Все приоритеты')
        staff = filter_options(rows, 'owner', 'Все сотрудники')
        status = filter_options(rows, 'status', 'Все статусы')
        filters = [status, priority] if self.window.user.role == ROLES[0] else [staff, status, priority]
        toolbar(layout, *filters)
        count = muted('')
        layout.addWidget(count)
        table = grid(['Задача','Клиент','Исполнитель','Приоритет','Срок','Статус'],[[r[k] for k in ('description','company','owner','priority','due','status')] for r in rows])
        for i,r in enumerate(rows):
            if r['due'] < today and r['status'] != STATUSES[-1]:
                for col in range(table.columnCount()):
                    color_cell(table,i,col,'#9d2534' if col == 4 else '#182230','#fce9e9')
            if r['status'] == STATUSES[-1]:
                color_cell(table,i,5,'#17633c','#e4f6e9')
            if r['priority'] == PRIORITIES[-1]:
                color_cell(table,i,3,'#9d2534','#fce9e9')
        layout.addWidget(table)
        def apply_filters():
            overdue = 0
            for i, row in enumerate(rows):
                matched = (staff.currentData() in (None,row['owner'])
                           and status.currentData() in (None,row['status'])
                           and priority.currentData() in (None,row['priority']))
                table.setRowHidden(i, not matched)
                overdue += int(matched and row['due'] < today and row['status'] != STATUSES[-1])
            count.setText(f'{date.today():%d.%m.%Y}   ·   Просрочено: {overdue}')
            table.clearSelection()
            table.setCurrentCell(-1,-1)
        for field in filters:
            field.currentIndexChanged.connect(apply_filters)
        apply_filters()
        edit = lambda: self.window.selected(table, rows, self.task_form)
        def finish(record):
            try:
                self.closeTask(record['id'])
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self.window, 'Задача', str(error))
        toolbar(layout, button('Изменить задачу', edit),
                button('Завершить задачу', lambda: self.window.selected(table, rows, finish)))
        table.doubleClicked.connect(lambda _:edit())

    def task_form(self,r=None, *, parent=None, client_id=None):
        clients = self.clients.list()
        if client_id is not None:
            clients = [client for client in clients if client['id'] == client_id]
        if not clients:
            QMessageBox.information(parent or self.window,'Задача','Нет доступного клиента.')
            return False
        def choices(items,current):
            return combo([(i,i) for i in items],current)
        client = combo([(c['id'],c['company']) for c in clients],r['client'] if r else None)
        client.setEnabled(client_id is None)
        name = QLineEdit(r['description'] if r else '')
        managers = [(u['id'], u['name']) for u in self.access.managers()]
        if r and r['assignee'] not in {key for key, _ in managers}:
            managers.append((r['assignee'], r['owner']))
        staff = combo(managers,r['assignee'] if r else None)
        priority = choices(PRIORITIES,r['priority'] if r else 'Средний')
        status = choices(STATUSES,r['status'] if r else None)
        due = date_field(r['due'] if r else None)
        def save():
            if not name.text().strip() or not staff.currentData():
                raise ValueError('Введите описание и выберите исполнителя.')
            assignee = UUID(staff.currentData())
            task = (self.tasks.get(r['id']) if r else
                    Task(UUID(client.currentData()), name.text().strip(), assignee,
                         Priority(priority.currentData()), due.date().toPython(), TaskStatus.NEW))
            task.clientId = UUID(client.currentData())
            task.description = name.text().strip()
            task.priority = Priority(priority.currentData())
            task.dueDate = due.date().toPython()
            task.reassign(assignee)
            if status.currentData() == TaskStatus.DONE:
                task.complete()
            else:
                task.status = TaskStatus(status.currentData())
            if r:
                self.tasks.save(task, task.id)
            else:
                self.tasks.create(task)
        timing = paired_fields('Приоритет', priority, 'Срок', due)
        saved = form(parent or self.window, 'Изменение задачи' if r else 'Новая задача',
                     [('Описание', name), ('Клиент', client), ('', timing),
                      ('Исполнитель', staff), ('Статус', status)], save)
        if saved and client_id is None:
            self.openDashboard()
        return saved




class NotificationView:
    def __init__(self, window, notification_service, db):
        self.window = window
        self.notification_service = notification_service
        self.notice_version = None
        self.notice_rows = []
        self.db = db

    def notifications(self):
        def read():
            self.notification_service.markRead(self.window.user.id, self.notice_rows)
            self.sync_notifications()
        caption = ('Мои уведомления','Уведомления отдела','Уведомления')[ROLES.index(self.window.user.role)]
        layout = self.window.page('Уведомления', caption,
                           [button('Отметить все как прочитанные', read)])
        self.notice_list = QListWidget()
        self.notice_list.setWordWrap(True)
        layout.addWidget(self.notice_list)
        self.notice_empty = muted('Уведомлений пока нет.')
        layout.addWidget(self.notice_empty)
        self.sync_notifications(force=True)

    def sync_notifications(self, force=False):
        version = (self.db.db.total_changes, self.db.rows('pragma data_version')[0][0])
        if not force and version == self.notice_version:
            return
        first_load = self.notice_version is None
        self.notice_version = version
        rows = self.notification_service.listForUser(self.window.user.id)
        previous_id = self.notice_rows[0]['id'] if self.notice_rows else 0
        if rows and not first_load and rows[0]['id'] > previous_id:
            self.showNotification(rows[0])
        unread = sum(not r['seen'] for r in rows)
        self.window.links['Уведомления'].setText(f'Уведомления ({unread})' if unread else 'Уведомления')
        if self.window.links['Уведомления'].isChecked():
            scroll = self.notice_list.verticalScrollBar().value()
            self.notice_list.clear()
            for record in rows:
                details = ' · '.join(filter(None, (record['company'], record['day'])))
                prefix = '•  ' if not record['seen'] else ''
                item = QListWidgetItem(prefix + record['message'] + ('\n'+details if details else ''))
                item.setForeground(QColor('#2247b3' if not record['seen'] else '#526078'))
                self.notice_list.addItem(item)
            self.notice_empty.setVisible(not rows)
            self.notice_list.verticalScrollBar().setValue(scroll)
        self.notice_rows = rows

    def showNotification(self, notification):
        self.window.statusBar().showMessage(
            ' · '.join(filter(None, (notification.company, notification.message))), 7000)



class AnalyticsView:
    def __init__(self, window, clients, reports):
        self.window = window
        self.clients = clients
        self.reports = reports
        self.pending = {}
        self.last_report = None

    def openAnalytics(self):
        director = self.window.user.role == ROLES[1]
        caption = f'Аналитика отдела «{self.window.user.department}»' if director else 'Аналитика'
        layout = self.window.page('Аналитика', caption,
                           [button('Экспорт в Excel', lambda: self.exportReport(self.buildReport(params()), self.window))]
                           if director else [])
        parameters = QGroupBox('Параметры отчёта')
        form_layout = QVBoxLayout(parameters)
        period = combo([(1,'День'),(7,'Неделя'),(30,'Месяц')],7)
        clients = self.clients.list()
        department = filter_options(clients, 'department', 'Все отделы')
        managers = {r['manager']: r['owner'] for r in clients}
        manager = combo([(None, 'Все менеджеры'), *managers.items()])
        options = QHBoxLayout()
        form_layout.addLayout(options)
        fields = [('Период', period), ('Отдел', department), ('Менеджер', manager)]
        for label, control in fields:
            if director and control is department:
                continue
            column = QVBoxLayout()
            column.addWidget(muted(label))
            column.addWidget(control)
            options.addLayout(column, 1)
        def params():
            return ReportParams(self.selectPeriod(period.currentData()),
                                UUID(manager.currentData()) if manager.currentData() else None,
                                department.currentData())

        latest = button('Открыть готовый отчёт', self.openLatest)
        latest.setObjectName('latestReport')
        latest.setEnabled(self.last_report is not None)
        toolbar(form_layout, button('Создать отчёт', lambda: self.scheduleReport(params()), True), latest)
        layout.addWidget(parameters)
        summary = QHBoxLayout()
        layout.addLayout(summary)
        metrics = []
        for caption in ('Выручка, BYN', 'Сделки', 'Средний срок', 'Конверсия', 'Отток'):
            card = QGroupBox(caption)
            inner = QVBoxLayout(card)
            value = QLabel()
            value.setObjectName('metric')
            inner.addWidget(value)
            summary.addWidget(card, 1)
            metrics.append(value)
        chart_box = QGroupBox('Продажи по менеджерам')
        chart_layout = QVBoxLayout(chart_box)
        chart = SalesChart()
        chart_layout.addWidget(chart)
        layout.addWidget(chart_box, 2)
        report_box = QGroupBox('Сводная таблица')
        report_layout = QVBoxLayout(report_box)
        table = grid(self.report_headers, [])
        report_layout.addWidget(table)
        layout.addWidget(report_box, 2)
        owners = {c['company']: c for c in clients}

        def refresh():
            report = self.buildReport(params())
            data = report.rows
            for label, value in zip(metrics, self.report_metrics(report)):
                label.setText(value)
            sales = {}
            for row in data:
                name = owners[row['company']]['owner']
                sales[name] = sales.get(name, 0) + row['revenue']
            chart.values = sorted(sales.items(), key=lambda item: -item[1])
            chart.update()
            fill_grid(table, data)

        for field in (period, department, manager):
            field.currentIndexChanged.connect(refresh)
        refresh()

    report_headers = ['Клиент','Сделки','Выручка, BYN','Ср. срок, дн.']

    def selectPeriod(self, days):
        return Period.lastDays(days)

    def buildReport(self, params):
        return self.reports.build(params)

    def report_metrics(self, report):
        total = sum(row.revenue for row in report.rows)
        count = sum(row.total for row in report.rows)
        duration = report.avgDealDuration
        days = f'{duration.total_seconds()/86400:.1f} дн.' if duration is not None else '—'
        return f'{total:,.2f}'.replace(',', ' '), str(count), days, f'{report.conversion:.1%}', f'{report.churn:.1%}'

    def exportReport(self, report, parent):
        path, _ = QFileDialog.getSaveFileName(parent, 'Экспорт отчёта', 'Продажи.xlsx', 'Excel (*.xlsx)')
        if path:
            try:
                self.reports.export(report, ExportFormat.XLSX, path)
            except OSError as err:
                QMessageBox.warning(parent, 'Экспорт', str(err))

    def openLatest(self):
        if self.last_report:
            self.report(*self.last_report)

    def scheduleReport(self, params):
        if params in self.pending:
            self.pending[params].show()
            return
        key = self.reports.schedule(params)
        runner = self.window.background
        future = runner.future(key)
        dialog = QDialog(self.window)
        dialog.setWindowTitle('Формирование отчёта')
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        layout.addWidget(title('Формирование отчёта'))
        layout.addWidget(muted('Расчёт показателей выполняется в фоне.'))
        layout.addWidget(button('Свернуть', dialog.hide))
        timer = QTimer(dialog)

        def ready():
            if not future.done():
                return
            timer.stop()
            runner.forget(key)
            self.pending.pop(params, None)
            expanded = dialog.isVisible()
            dialog.accept()
            dialog.deleteLater()
            if not self.window.isVisible():
                return
            try:
                report = future.result()
            except Exception as error:
                QMessageBox.warning(self.window, 'Отчёт', str(error))
                return
            days = (params.period.end - params.period.start).days + 1
            self.last_report = (days, report)
            self.window.notification_view.notification_service.reportReady(self.window.user.id)
            if self.window.links['Аналитика'].isChecked():
                action = self.window.content.findChild(QPushButton, 'latestReport')
                if action:
                    action.setEnabled(True)
            self.window.statusBar().showMessage('Отчёт готов', 7000)
            if expanded:
                self.report(days, report)

        self.pending[params] = dialog
        timer.timeout.connect(ready)
        timer.start(40)
        dialog.show()

    def report(self, days, report=None):
        report = report or self.buildReport(ReportParams(self.selectPeriod(days)))
        data = report.rows
        dialog = QDialog(self.window)
        dialog.setWindowTitle('Отчёт по продажам')
        dialog.resize(760,540)
        layout = QVBoxLayout(dialog)
        total, count, duration, conversion, churn = self.report_metrics(report)
        layout.addWidget(title(f'Продажи за {days} дн.'))
        layout.addWidget(muted(f'Выручка: {total} BYN   ·   Сделок: {count}   ·   Средний срок: {duration}'))
        layout.addWidget(muted(f'Конверсия: {conversion}   ·   Отток: {churn}'))
        chart = SalesChart()
        chart.values = [(r['company'], r['revenue']) for r in data[:6]]
        layout.addWidget(chart)
        layout.addWidget(grid(self.report_headers, data), 1)
        toolbar(layout, button('Закрыть', dialog.accept),
                button('Скачать Excel', lambda: self.exportReport(report, dialog), True), heading=True)
        dialog.exec()



class SalesChart(QWidget):
    def __init__(self):
        super().__init__()
        self.values = []
        self.setMinimumHeight(145)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('white'))
        maximum = max((amount for _, amount in self.values), default=0)
        if not maximum:
            painter.setPen(QColor('#526078'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'За выбранный период продаж нет')
            return
        values = self.values[:8]
        step = max(1, (self.width()-16)//len(values))
        baseline = self.height()-27
        for index, (label, amount) in enumerate(values):
            x = 8 + index*step
            height = max(0, round((baseline-24)*amount/maximum))
            painter.fillRect(x+8, baseline-height, max(1, step-16), height, QColor('#365cdb'))
            painter.setPen(QColor('#314059'))
            painter.drawText(x, baseline-height-19, step, 18, Qt.AlignmentFlag.AlignCenter, str(amount))
            name = painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, step-5)
            painter.drawText(x, baseline+3, step, 20, Qt.AlignmentFlag.AlignCenter, name)


class MainWindow(QMainWindow):
    closed = Signal()

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted():
            self.notice_timer.stop()
            self.closed.emit()

    def __init__(self, db, user, session):
        super().__init__()
        self.db, self.user = db, user
        self.access = session.access
        self.users = session.users
        self.background = session.background
        self.client_view = ClientListView(self, session.clients, session.tasks, session.deals,
                                          session.calls, session.storage, session.access)
        self.card_view = ClientCardView(self, session.tasks, session.deals, session.calls, session.storage, db)
        self.task_view = TaskDashboardView(self, session.tasks, session.clients, session.access)
        self.notification_view = NotificationView(self, session.notifications, db)
        self.analytics_view = AnalyticsView(self, session.clients, session.reports)
        self.logout_requested = False
        self.resize(1160,720)
        self.setWindowTitle('CRM · '+user.name)
        self.shell = QWidget()
        self.setCentralWidget(self.shell)
        self.row = QHBoxLayout(self.shell)
        self.row.setContentsMargins(0,0,0,0)
        self.row.setSpacing(0)
        side = QFrame()
        side.setObjectName('sidebar')
        side.setFixedWidth(205)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(10, 16, 10, 14)
        nav.setSpacing(3)
        brand = QLabel('CRM')
        brand.setObjectName('brand')
        nav.addWidget(brand)
        nav.addSpacing(18)
        self.row.addWidget(side)
        self.content = None
        self.links = {}
        pages = [('Клиенты',self.openClients),('Задачи',self.openDashboard)]
        if user.role != ROLES[0]:
            pages.append(('Аналитика',self.openAnalytics))
        pages.append(('Уведомления',self.notification_view.notifications))
        if user.role == ROLES[2]:
            pages.append(('Настройки',self.settings))
        for name, action in pages:
            label = name
            if user.role == ROLES[1] and name in ('Клиенты', 'Задачи'):
                label += ' отдела'
            b = button(label,action)
            b.setCheckable(True)
            self.links[name] = b
            nav.addWidget(b)
        nav.addStretch()
        profile = QLabel(f'Роль: {user.role}\n{user.name}\n{user.department}')
        profile.setObjectName('profile')
        profile.setContentsMargins(8, 12, 0, 12)
        nav.addWidget(profile)
        nav.addWidget(button('Выйти',self.logout))
        self.notice_timer = QTimer(self)
        self.notice_timer.timeout.connect(self.notification_view.sync_notifications)
        self.notice_timer.start(1000)
        self.notification_view.sync_notifications()
        self.openClients()

    def openClients(self):
        self.client_view.openClients()

    def openDashboard(self):
        self.task_view.openDashboard()

    def openAnalytics(self):
        self.analytics_view.openAnalytics()

    def logout(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('Выход из системы')
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.addWidget(title('Выход из системы'))
        layout.addWidget(QLabel('Вы действительно хотите выйти?'))
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button('Отмена', dialog.reject))
        actions.addWidget(button('Выйти', dialog.accept, True))
        layout.addLayout(actions)
        if dialog.exec():
            self.logout_requested = True
            self.close()

    def page(self,key,caption,actions=()):
        if self.content:
            self.row.removeWidget(self.content)
            self.content.deleteLater()
        self.content = QWidget()
        self.content.setObjectName('page')
        self.row.addWidget(self.content,1)
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(22,20,22,20)
        layout.setSpacing(12)
        toolbar(layout, title(caption), *actions, heading=True)
        for name, b in self.links.items():
            b.setChecked(name==key)
        return layout

    def scoped_title(self, noun):
        return [f'Мои {noun}',f'{noun.capitalize()} отдела',f'Все {noun}'][ROLES.index(self.user.role)]

    def selected(self, table, rows, action):
        idx = table.currentRow()
        if idx < 0:
            QMessageBox.information(self,'Выбор записи','Выберите строку в таблице.')
        else:
            action(rows[idx])

    def settings(self):
        rows = self.access.users()
        def edit(u=None):
            name = QLineEdit(u['name'] if u else '')
            login = QLineEdit(u['login'] if u else '')
            password = QLineEdit()
            password.setEchoMode(QLineEdit.EchoMode.Password)
            dept = QLineEdit(u['department'] if u else '')
            role = combo([(r,r) for r in ROLES],u['role'] if u else None)
            active = combo([(1,'Активен'),(0,'Заблокирован')],u['active'] if u else None)
            def save():
                employee = name.text().strip()
                username = login.text().strip()
                department = dept.text().strip()
                selected_role = role.currentData()
                enabled = active.currentData()
                if not employee or not username or not department:
                    raise ValueError('Введите имя, логин и отдел.')
                if not u and not password.text():
                    raise ValueError('Задайте пароль для пользователя.')
                if u and u['id']==self.user.id.hex and (not enabled or selected_role!=ROLES[2]):
                    raise ValueError('Текущий администратор должен оставаться активным.')
                self.users.save(employee, username, selected_role, department, enabled,
                                password.text(), u['id'] if u else None)
            if form(self,'Редактирование пользователя' if u else 'Новый пользователь',
                    [('Имя',name),('Логин',login),('Пароль' if not u else 'Новый пароль',password),
                     ('Роль',role),('Отдел',dept),('Статус',active)],save):
                self.settings()
        layout = self.page('Настройки', 'Настройки системы')
        panel = QGroupBox('Пользователи и роли')
        inner = QVBoxLayout(panel)
        toolbar(inner, muted(f'Пользователей: {len(rows)}'),
                button('+ Добавить пользователя', edit, True), heading=True)
        table = grid(['Имя','Логин','Роль','Отдел','Статус'],[(u['name'],u['login'],u['role'],u['department'],'Активен' if u['active'] else 'Заблокирован') for u in rows])
        for i, user in enumerate(rows):
            color_cell(table, i, 4, '#17633c' if user['active'] else '#9d2534',
                       '#e4f6e9' if user['active'] else '#fce9e9')
        inner.addWidget(table)
        action = lambda: self.selected(table, rows, edit)
        toolbar(inner, button('Редактировать пользователя', action))
        table.doubleClicked.connect(lambda _: action())
        layout.addWidget(panel)

