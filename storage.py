import threading
from datetime import date, datetime, timedelta

import pandas as pd

from data.google_sheets import (
    DEFAULT_GOOGLE_SHEETS_ID,
    _append_row,
    _clear_range,
    _config_value,
    _delete_row,
    _ensure_sheets,
    _execute,
    _google_service,
    _invalidate_sheet_cache,
    _quoted_sheet,
    _read_sheet,
    _sheet_properties,
    _spreadsheet_id,
    _write_ranges,
)


SHEET_NAME = "Doações"
LOGIN_SHEET_NAME = "Logins"
ADMIN_ROLE = "Administrador"
USER_ROLE = "Usuário"
LOGIN_ROLES = (ADMIN_ROLE, USER_ROLE)
LEGACY_LOGIN_COLUMNS = ["Usuário", "Hash da senha", "Perfil", "Criado em"]
LOGIN_COLUMNS = ["Usuário", "Senha", "Permissão"]
CATALOG_COLUMNS = ["ID", "Nome"]
CATALOGS = {
    "poles": {"sheet": "Polos", "defaults": []},
    "donation_types": {
        "sheet": "Tipos de Doação",
        "defaults": ["Dinheiro", "Alimento", "Brinquedo", "Roupa", "Higiene", "Outros"],
    },
    "categories": {
        "sheet": "Categorias",
        "defaults": ["Financeira", "Perecível", "Não perecível"],
    },
}
DONATION_CATALOG_FIELDS = {
    "Polo de Destino": "poles",
    "Tipo de Doação": "donation_types",
    "Categoria": "categories",
}
DONATION_FOREIGN_KEY_COLUMNS = {
    "Polo de Destino": "Polo ID",
    "Tipo de Doação": "Tipo de Doação ID",
    "Categoria": "Categoria ID",
}
COLUMNS = [
    "Nome do Doador",
    "Telefone",
    "E-mail",
    "Polo de Destino",
    "Data de Entrada",
    "Tipo de Doação",
    "Categoria",
    "Quantidade",
    "Unidade",
]
LEGACY_DONATION_STORAGE_COLUMNS = [
    "Nome do Doador",
    "Telefone",
    "E-mail",
    "Polo ID",
    "Data de Entrada",
    "Tipo de Doação ID",
    "Categoria ID",
    "Quantidade",
    "Unidade",
]
DONATION_ID_COLUMN = "Doação ID"
DONATION_STORAGE_COLUMNS = LEGACY_DONATION_STORAGE_COLUMNS + [
    DONATION_ID_COLUMN,
]

_donation_write_lock = threading.Lock()


def _rows_after_header(rows, headers, sheet_name):
    if not rows or rows[0][:len(headers)] != headers:
        raise ValueError(
            "Os cabeçalhos da aba '{}' devem ser: {}.".format(
                sheet_name, ", ".join(headers)
            )
        )
    records = []
    for row in rows[1:]:
        padded = list(row[:len(headers)])
        padded.extend([None] * (len(headers) - len(padded)))
        if any(value not in (None, "") for value in padded):
            records.append(padded)
    return records


def _catalog_records(rows, catalog_key):
    sheet_name = CATALOGS[catalog_key]["sheet"]
    records = []
    ids = set()
    names = set()
    for record_id, name in _rows_after_header(rows, CATALOG_COLUMNS, sheet_name):
        if record_id in (None, "") or name in (None, ""):
            raise ValueError(
                "Há um registro incompleto na tabela '{}'.".format(sheet_name)
            )
        try:
            numeric_id = float(record_id)
            normalized_id = int(numeric_id)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(
                "Há um ID inválido na tabela '{}'.".format(sheet_name)
            )
        normalized_name = str(name).strip()
        if (
            numeric_id != normalized_id
            or normalized_id < 1
            or not normalized_name
            or normalized_id in ids
            or normalized_name.casefold() in names
        ):
            raise ValueError(
                "Há IDs ou nomes inválidos/duplicados na tabela '{}'.".format(
                    sheet_name
                )
            )
        ids.add(normalized_id)
        names.add(normalized_name.casefold())
        records.append({"ID": normalized_id, "Nome": normalized_name})
    return records


def _account_rows(rows):
    if not rows:
        return [], False
    headers = rows[0][:4]
    if headers[:len(LOGIN_COLUMNS)] == LOGIN_COLUMNS:
        legacy = False
    elif headers == LEGACY_LOGIN_COLUMNS:
        legacy = True
    elif all(value in (None, "") for value in headers):
        return [], False
    else:
        raise ValueError(
            "Os cabeçalhos da aba '{}' foram alterados.".format(LOGIN_SHEET_NAME)
        )

    accounts = []
    for row in rows[1:]:
        padded = list(row) + [None] * (3 - len(row))
        username, password_hash, role = padded[:3]
        if username in (None, ""):
            continue
        if not password_hash or role not in LOGIN_ROLES:
            raise ValueError(
                "A conta '{}' na aba '{}' está incompleta ou inválida.".format(
                    username, LOGIN_SHEET_NAME
                )
            )
        accounts.append(
            {
                "Usuário": str(username).strip().lower(),
                "Hash da senha": str(password_hash),
                "Permissão": role,
            }
        )
    return accounts, legacy


def _normalize_donation_id(value, row_number):
    try:
        if isinstance(value, bool):
            raise ValueError
        numeric_id = float(value)
        normalized_id = int(numeric_id)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(
            "A linha {} contém um ID de doação inválido.".format(row_number)
        )
    if numeric_id != normalized_id or normalized_id < 1:
        raise ValueError(
            "A linha {} contém um ID de doação inválido.".format(row_number)
        )
    return normalized_id


def _validate_donation_headers(rows):
    if (
        not rows
        or rows[0][:len(DONATION_STORAGE_COLUMNS)] != DONATION_STORAGE_COLUMNS
    ):
        raise ValueError(
            "Os cabeçalhos da aba '{}' foram alterados; inicialize os cadastros."
            .format(SHEET_NAME)
        )


def ensure_catalogs():
    service = _google_service()
    _ensure_sheets(
        service,
        [SHEET_NAME, LOGIN_SHEET_NAME]
        + [definition["sheet"] for definition in CATALOGS.values()],
    )

    donation_rows = _read_sheet(service, SHEET_NAME)
    if not donation_rows or all(value in (None, "") for value in donation_rows[0]):
        donation_schema = "empty"
        old_donation_rows = []
    else:
        headers = donation_rows[0][:len(DONATION_STORAGE_COLUMNS)]
        if headers == COLUMNS:
            donation_schema = "legacy_names"
        elif headers == LEGACY_DONATION_STORAGE_COLUMNS:
            donation_schema = "legacy_ids"
        elif headers == DONATION_STORAGE_COLUMNS:
            donation_schema = "current"
        else:
            raise ValueError(
                "Os cabeçalhos da aba '{}' foram alterados.".format(SHEET_NAME)
            )
        old_donation_rows = donation_rows[1:]

    legacy_donations = donation_schema == "legacy_names"
    names_from_donations = {key: [] for key in CATALOGS}
    if legacy_donations:
        for row in old_donation_rows:
            padded = list(row) + [None] * (len(COLUMNS) - len(row))
            for display_column, catalog_key in DONATION_CATALOG_FIELDS.items():
                value = padded[COLUMNS.index(display_column)]
                if value not in (None, "") and str(value).strip():
                    names_from_donations[catalog_key].append(str(value).strip())

    writes = []
    catalog_items = {}
    for key, definition in CATALOGS.items():
        sheet_name = definition["sheet"]
        rows = _read_sheet(service, sheet_name)
        if not rows or all(value in (None, "") for value in rows[0]):
            records = []
            changed = True
        else:
            records = _catalog_records(rows, key)
            changed = False

        existing_names = {record["Nome"].casefold() for record in records}
        next_id = max((record["ID"] for record in records), default=0) + 1
        for name in list(definition["defaults"]) + names_from_donations[key]:
            normalized_name = name.strip()
            if normalized_name and normalized_name.casefold() not in existing_names:
                records.append({"ID": next_id, "Nome": normalized_name})
                existing_names.add(normalized_name.casefold())
                next_id += 1
                changed = True
        catalog_items[key] = records
        if changed:
            values = [CATALOG_COLUMNS] + [
                [record["ID"], record["Nome"]] for record in records
            ]
            writes.append((sheet_name, "A1:B{}".format(len(values)), values))

    existing_donation_ids = {}
    seen_donation_ids = set()
    if donation_schema == "current":
        for row_index, row in enumerate(old_donation_rows):
            raw_id = (
                row[len(LEGACY_DONATION_STORAGE_COLUMNS)]
                if len(row) > len(LEGACY_DONATION_STORAGE_COLUMNS)
                else None
            )
            if raw_id in (None, ""):
                continue
            row_number = row_index + 2
            normalized_id = _normalize_donation_id(raw_id, row_number)
            if normalized_id in seen_donation_ids:
                raise ValueError(
                    "O ID de doação {} está duplicado na aba '{}'.".format(
                        normalized_id, SHEET_NAME
                    )
                )
            existing_donation_ids[row_index] = normalized_id
            seen_donation_ids.add(normalized_id)

    next_donation_id = max(seen_donation_ids, default=0) + 1
    donation_schema_needs_migration = (
        donation_schema != "current"
        or len(existing_donation_ids) != len(old_donation_rows)
    )
    migrated_rows = [DONATION_STORAGE_COLUMNS]
    for row_index, row in enumerate(old_donation_rows):
        row_number = row_index + 2
        padded = list(row) + [None] * (len(COLUMNS) - len(row))
        converted = padded[:len(COLUMNS)]
        for display_column, catalog_key in DONATION_CATALOG_FIELDS.items():
            storage_column = DONATION_FOREIGN_KEY_COLUMNS[display_column]
            column_index = DONATION_STORAGE_COLUMNS.index(storage_column)
            if legacy_donations:
                name = padded[COLUMNS.index(display_column)]
                if name in (None, "") or not str(name).strip():
                    reference_id = None
                else:
                    name_to_id = {
                        item["Nome"].casefold(): item["ID"]
                        for item in catalog_items[catalog_key]
                    }
                    reference_id = name_to_id.get(str(name).strip().casefold())
                    if reference_id is None:
                        raise ValueError(
                            "A linha {} de '{}' referencia '{}' que não está "
                            "cadastrado em '{}'.".format(
                                row_number,
                                SHEET_NAME,
                                name,
                                CATALOGS[catalog_key]["sheet"],
                            )
                        )
                converted[column_index] = reference_id
            else:
                raw_id = converted[column_index]
                if raw_id in (None, ""):
                    converted[column_index] = None
                    continue
                try:
                    if isinstance(raw_id, bool):
                        raise ValueError
                    numeric_id = float(raw_id)
                    reference_id = int(numeric_id)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(
                        "A linha {} da coluna '{}' contém um ID inválido.".format(
                            row_number, storage_column
                        )
                    )
                valid_ids = {item["ID"] for item in catalog_items[catalog_key]}
                if numeric_id != reference_id or reference_id not in valid_ids:
                    raise ValueError(
                        "A linha {} da coluna '{}' referencia um ID inexistente."
                        .format(row_number, storage_column)
                    )
                converted[column_index] = reference_id
        donation_id = existing_donation_ids.get(row_index)
        if donation_id is None:
            donation_id = next_donation_id
            next_donation_id += 1
        migrated_rows.append(converted + [donation_id])

    if donation_schema_needs_migration:
        writes.append(
            (
                SHEET_NAME,
                "A1:J{}".format(len(migrated_rows)),
                migrated_rows,
            )
        )

    clear_legacy_login_column = False
    login_rows = _read_sheet(service, LOGIN_SHEET_NAME)
    if not login_rows or all(value in (None, "") for value in login_rows[0]):
        writes.append((LOGIN_SHEET_NAME, "A1:C1", [LOGIN_COLUMNS]))
    else:
        _, legacy_login_format = _account_rows(login_rows)
        if legacy_login_format:
            accounts, _ = _account_rows(login_rows)
            values = [LOGIN_COLUMNS] + [
                [
                    account["Usuário"],
                    account["Hash da senha"],
                    account["Permissão"],
                ]
                for account in accounts
            ]
            writes.append(
                (
                    LOGIN_SHEET_NAME,
                    "A1:C{}".format(len(values)),
                    values,
                )
            )
            clear_legacy_login_column = True

    _write_ranges(service, writes)
    if clear_legacy_login_column:
        _clear_range(service, LOGIN_SHEET_NAME, "D:D")


def _donations_from_rows(rows):
    _validate_donation_headers(rows)
    records = []
    for row in rows[1:]:
        padded = list(row[:len(DONATION_STORAGE_COLUMNS)])
        padded.extend([None] * (len(DONATION_STORAGE_COLUMNS) - len(padded)))
        if any(value not in (None, "") for value in padded):
            records.append(padded)
    frame = pd.DataFrame(records, columns=DONATION_STORAGE_COLUMNS)
    donation_ids = []
    seen_donation_ids = set()
    for row_number, raw_id in enumerate(frame[DONATION_ID_COLUMN], start=2):
        donation_id = _normalize_donation_id(raw_id, row_number)
        if donation_id in seen_donation_ids:
            raise ValueError(
                "O ID de doação {} está duplicado na aba '{}'.".format(
                    donation_id, SHEET_NAME
                )
            )
        donation_ids.append(donation_id)
        seen_donation_ids.add(donation_id)

    service = _google_service()
    for display_column, catalog_key in DONATION_CATALOG_FIELDS.items():
        storage_column = DONATION_FOREIGN_KEY_COLUMNS[display_column]
        catalog = _catalog_records(_read_sheet(service, CATALOGS[catalog_key]["sheet"]), catalog_key)
        name_by_id = {record["ID"]: record["Nome"] for record in catalog}
        ids = pd.to_numeric(frame[storage_column], errors="coerce")
        raw_ids_present = (
            frame[storage_column].notna()
            & frame[storage_column].astype(str).str.strip().ne("")
        )
        invalid_numeric = raw_ids_present & ids.isna()
        if invalid_numeric.any():
            invalid_values = ", ".join(
                sorted(
                    str(value)
                    for value in frame.loc[
                        invalid_numeric, storage_column
                    ].unique()
                )
            )
            raise ValueError(
                "A coluna '{}' contém IDs inválidos: {}.".format(
                    storage_column, invalid_values
                )
            )
        non_integer = ids.notna() & (ids % 1 != 0)
        if non_integer.any():
            raise ValueError(
                "A coluna '{}' contém IDs inválidos.".format(storage_column)
            )
        resolved = ids.map(name_by_id)
        invalid = ids.notna() & resolved.isna()
        if invalid.any():
            values = ", ".join(
                sorted(str(value) for value in frame.loc[invalid, storage_column].unique())
            )
            raise ValueError(
                "A coluna '{}' contém IDs sem cadastro: {}.".format(
                    storage_column, values
                )
            )
        frame[display_column] = resolved
        frame = frame.drop(columns=[storage_column])

    frame = frame[COLUMNS]
    frame[DONATION_ID_COLUMN] = pd.Series(
        donation_ids, index=frame.index, dtype="int64"
    )
    frame["Data de Entrada"] = pd.to_datetime(
        frame["Data de Entrada"].map(_google_date), errors="coerce"
    )
    frame["Quantidade"] = pd.to_numeric(frame["Quantidade"], errors="coerce")
    return frame.dropna(subset=["Nome do Doador"], how="all")


def _google_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, (datetime, date)):
        return value
    try:
        serial = float(value)
    except (TypeError, ValueError):
        return value
    return datetime(1899, 12, 30) + timedelta(days=serial)


def load_donations():
    return _donations_from_rows(_read_sheet(_google_service(), SHEET_NAME))


def list_catalog_items(catalog_key):
    if catalog_key not in CATALOGS:
        raise ValueError("Tipo de cadastro inválido.")
    return _catalog_records(
        _read_sheet(_google_service(), CATALOGS[catalog_key]["sheet"]),
        catalog_key,
    )


def _validate_catalog_change(catalog_key, actor_role):
    if actor_role != ADMIN_ROLE:
        raise PermissionError("Somente um administrador pode alterar os cadastros.")
    if catalog_key not in CATALOGS:
        raise ValueError("Tipo de cadastro inválido.")


def _catalog_name(name):
    normalized_name = str(name).strip()
    if not normalized_name or len(normalized_name) > 100:
        raise ValueError("Informe um nome com até 100 caracteres.")
    return normalized_name


def add_catalog_item(catalog_key, name, actor_role):
    _validate_catalog_change(catalog_key, actor_role)
    normalized_name = _catalog_name(name)
    service = _google_service()
    records = _catalog_records(
        _read_sheet(service, CATALOGS[catalog_key]["sheet"]),
        catalog_key,
    )
    if any(record["Nome"].casefold() == normalized_name.casefold() for record in records):
        raise ValueError("Esse item já está cadastrado.")
    next_id = max((record["ID"] for record in records), default=0) + 1
    _append_row(
        service,
        CATALOGS[catalog_key]["sheet"],
        [next_id, normalized_name],
    )
    return {"ID": next_id, "Nome": normalized_name}


def update_catalog_item(catalog_key, item_id, name, actor_role):
    _validate_catalog_change(catalog_key, actor_role)
    normalized_name = _catalog_name(name)
    try:
        normalized_id = int(item_id)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("O ID do cadastro é inválido.")
    if normalized_id < 1:
        raise ValueError("O ID do cadastro é inválido.")

    service = _google_service()
    sheet_name = CATALOGS[catalog_key]["sheet"]
    rows = _read_sheet(service, sheet_name)
    records = _catalog_records(rows, catalog_key)
    current_item = next(
        (record for record in records if record["ID"] == normalized_id),
        None,
    )
    if current_item is None:
        raise ValueError("O item selecionado não foi encontrado.")
    if any(
        record["ID"] != normalized_id
        and record["Nome"].casefold() == normalized_name.casefold()
        for record in records
    ):
        raise ValueError("Esse item já está cadastrado.")
    if current_item["Nome"] == normalized_name:
        raise ValueError("O novo nome é igual ao nome atual.")

    row_index = next(
        index + 2
        for index, row in enumerate(rows[1:])
        if row and int(row[0]) == normalized_id
    )
    _write_ranges(
        service,
        [(sheet_name, "B{}".format(row_index), [[normalized_name]])],
    )
    return {"ID": normalized_id, "Nome": normalized_name}


def delete_catalog_item(catalog_key, item_id, actor_role):
    _validate_catalog_change(catalog_key, actor_role)
    try:
        normalized_id = int(item_id)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("O ID do cadastro é inválido.")
    if normalized_id < 1:
        raise ValueError("O ID do cadastro é inválido.")

    service = _google_service()
    catalog_sheet_name = CATALOGS[catalog_key]["sheet"]
    rows = _read_sheet(service, catalog_sheet_name)
    records = _catalog_records(rows, catalog_key)
    current_item = next(
        (record for record in records if record["ID"] == normalized_id),
        None,
    )
    if current_item is None:
        raise ValueError("O item selecionado não foi encontrado.")

    display_column = next(
        field
        for field, referenced_catalog in DONATION_CATALOG_FIELDS.items()
        if referenced_catalog == catalog_key
    )
    reference_column = DONATION_STORAGE_COLUMNS.index(
        DONATION_FOREIGN_KEY_COLUMNS[display_column]
    )
    donation_rows = _read_sheet(service, SHEET_NAME)
    if (
        not donation_rows
        or donation_rows[0][:len(DONATION_STORAGE_COLUMNS)]
        != DONATION_STORAGE_COLUMNS
    ):
        raise ValueError(
            "Os cabeçalhos da aba '{}' foram alterados.".format(SHEET_NAME)
        )
    references = 0
    for row in donation_rows[1:]:
        value = row[reference_column] if reference_column < len(row) else None
        if value in (None, ""):
            continue
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                "A coluna '{}' contém um ID inválido.".format(
                    DONATION_STORAGE_COLUMNS[reference_column]
                )
            )
        if not numeric_value.is_integer():
            raise ValueError(
                "A coluna '{}' contém um ID inválido.".format(
                    DONATION_STORAGE_COLUMNS[reference_column]
                )
            )
        is_reference = int(numeric_value) == normalized_id
        if is_reference:
            references += 1
    if references:
        raise ValueError(
            "Não é possível excluir '{}': está associado a {} doação(ões)."
            .format(current_item["Nome"], references)
        )

    row_index = next(
        index + 2
        for index, row in enumerate(rows[1:])
        if row and int(row[0]) == normalized_id
    )
    _delete_row(service, catalog_sheet_name, row_index)
    return current_item


def list_accounts():
    service = _google_service()
    if LOGIN_SHEET_NAME not in _sheet_properties(service):
        return []
    accounts, _ = _account_rows(_read_sheet(service, LOGIN_SHEET_NAME))
    return [
        {
            "Usuário": account["Usuário"],
            "Senha": "••••••••",
            "Permissão": account["Permissão"],
        }
        for account in accounts
    ]


def get_account_for_auth(username):
    normalized_username = str(username).strip().lower()
    service = _google_service()
    if LOGIN_SHEET_NAME not in _sheet_properties(service):
        return None
    accounts, _ = _account_rows(_read_sheet(service, LOGIN_SHEET_NAME))
    return next(
        (
            account
            for account in accounts
            if account["Usuário"] == normalized_username
        ),
        None,
    )


def create_account(username, password_hash, role, actor_role=None, bootstrap=False):
    normalized_username = str(username).strip().lower()
    if not normalized_username or not password_hash:
        raise ValueError("Usuário e senha são obrigatórios.")
    if role not in LOGIN_ROLES:
        raise ValueError("Nível de acesso inválido.")
    if bootstrap:
        if role != ADMIN_ROLE:
            raise ValueError("A conta inicial precisa ser administradora.")
    elif actor_role != ADMIN_ROLE:
        raise PermissionError("Somente um administrador pode cadastrar logins.")

    service = _google_service()
    _ensure_sheets(service, [LOGIN_SHEET_NAME])
    rows = _read_sheet(service, LOGIN_SHEET_NAME)
    if not rows or all(value in (None, "") for value in rows[0]):
        accounts = []
        legacy = False
    else:
        accounts, legacy = _account_rows(rows)

    if bootstrap and accounts:
        raise ValueError("Já existe uma conta; o cadastro inicial foi cancelado.")
    if any(account["Usuário"] == normalized_username for account in accounts):
        raise ValueError("Já existe uma conta com esse nome de usuário.")

    values = [
        [
            account["Usuário"],
            account["Hash da senha"],
            account["Permissão"],
        ]
        for account in accounts
    ]
    values.append([normalized_username, password_hash, role])
    if legacy or not rows or all(value in (None, "") for value in rows[0]):
        values.insert(0, LOGIN_COLUMNS)
        _write_ranges(
            service,
            [
                (
                    LOGIN_SHEET_NAME,
                    "A1:C{}".format(len(values)),
                    values,
                )
            ],
        )
        if legacy:
            _clear_range(service, LOGIN_SHEET_NAME, "D:D")
    else:
        _append_row(
            service,
            LOGIN_SHEET_NAME,
            [normalized_username, password_hash, role],
        )


def set_account_password(username, password_hash, actor_role):
    normalized_username = str(username).strip().lower()
    if actor_role != ADMIN_ROLE:
        raise PermissionError("Somente um administrador pode alterar senhas.")
    if not normalized_username or not password_hash:
        raise ValueError("Usuário e nova senha são obrigatórios.")
    service = _google_service()
    rows = _read_sheet(service, LOGIN_SHEET_NAME)
    accounts, _ = _account_rows(rows)
    if not any(account["Usuário"] == normalized_username for account in accounts):
        raise ValueError(
            "O usuário '{}' não foi encontrado.".format(normalized_username)
        )
    row_index = next(
        index + 2
        for index, row in enumerate(rows[1:])
        if row and str(row[0]).strip().lower() == normalized_username
    )
    _write_ranges(
        service,
        [
            (
                LOGIN_SHEET_NAME,
                "B{}".format(row_index),
                [[password_hash]],
            )
        ],
    )


def delete_account(username, actor_role, actor_username):
    normalized_username = str(username).strip().lower()
    normalized_actor = str(actor_username).strip().lower()
    if actor_role != ADMIN_ROLE:
        raise PermissionError("Somente um administrador pode excluir logins.")
    if not normalized_username:
        raise ValueError("Informe o usuário que deseja excluir.")
    if normalized_username == normalized_actor:
        raise ValueError("Não é possível excluir o próprio usuário.")

    service = _google_service()
    rows = _read_sheet(service, LOGIN_SHEET_NAME)
    accounts, _ = _account_rows(rows)
    account = next(
        (
            account
            for account in accounts
            if account["Usuário"] == normalized_username
        ),
        None,
    )
    if account is None:
        raise ValueError(
            "O usuário '{}' não foi encontrado.".format(normalized_username)
        )
    if account["Permissão"] == ADMIN_ROLE and sum(
        entry["Permissão"] == ADMIN_ROLE for entry in accounts
    ) <= 1:
        raise ValueError("Não é possível excluir o último administrador.")

    row_index = next(
        index + 2
        for index, row in enumerate(rows[1:])
        if row and str(row[0]).strip().lower() == normalized_username
    )
    _delete_row(service, LOGIN_SHEET_NAME, row_index)
    return normalized_username


def _donation_storage_values(service, donation, donation_id):
    foreign_keys = {}
    for display_column, catalog_key in DONATION_CATALOG_FIELDS.items():
        records = _catalog_records(
            _read_sheet(service, CATALOGS[catalog_key]["sheet"]),
            catalog_key,
        )
        selected_name = str(donation[display_column]).strip().casefold()
        selected = next(
            (
                record
                for record in records
                if record["Nome"].casefold() == selected_name
            ),
            None,
        )
        if selected is None:
            raise ValueError(
                "'{}' precisa ser escolhido entre os itens cadastrados.".format(
                    display_column
                )
            )
        foreign_keys[DONATION_FOREIGN_KEY_COLUMNS[display_column]] = selected["ID"]

    values = []
    for column in LEGACY_DONATION_STORAGE_COLUMNS:
        if column in foreign_keys:
            values.append(foreign_keys[column])
        else:
            value = donation[column]
            if isinstance(value, (datetime, date)):
                value = value.isoformat()
            values.append(value)
    values.append(donation_id)
    return values


def _find_donation_row(rows, donation_id):
    _validate_donation_headers(rows)
    target_id = _normalize_donation_id(donation_id, "selecionada")
    id_column = DONATION_STORAGE_COLUMNS.index(DONATION_ID_COLUMN)
    for row_number, row in enumerate(rows[1:], start=2):
        raw_id = row[id_column] if len(row) > id_column else None
        if raw_id in (None, ""):
            continue
        if _normalize_donation_id(raw_id, row_number) == target_id:
            return row_number
    return None


def append_donation(donation):
    with _donation_write_lock:
        service = _google_service()
        rows = _read_sheet(service, SHEET_NAME)
        _validate_donation_headers(rows)
        id_column = DONATION_STORAGE_COLUMNS.index(DONATION_ID_COLUMN)
        existing_ids = [
            _normalize_donation_id(
                row[id_column] if len(row) > id_column else None,
                row_number,
            )
            for row_number, row in enumerate(rows[1:], start=2)
        ]
        if len(existing_ids) != len(set(existing_ids)):
            raise ValueError("Há IDs de doação duplicados na planilha.")
        donation_id = max(existing_ids, default=0) + 1
        values = _donation_storage_values(service, donation, donation_id)
        _append_row(service, SHEET_NAME, values)


def update_donation(donation_id, donation):
    with _donation_write_lock:
        normalized_id = _normalize_donation_id(donation_id, "selecionada")
        service = _google_service()
        rows = _read_sheet(service, SHEET_NAME)
        row_number = _find_donation_row(rows, normalized_id)
        if row_number is None:
            raise ValueError("A doação selecionada não foi encontrada.")
        values = _donation_storage_values(service, donation, normalized_id)
        _write_ranges(
            service,
            [
                (
                    SHEET_NAME,
                    "A{}:J{}".format(row_number, row_number),
                    [values],
                )
            ],
        )


def delete_donation(donation_id, actor_role):
    if actor_role != ADMIN_ROLE:
        raise PermissionError("Somente um administrador pode excluir doações.")
    with _donation_write_lock:
        normalized_id = _normalize_donation_id(donation_id, "selecionada")
        service = _google_service()
        rows = _read_sheet(service, SHEET_NAME)
        row_number = _find_donation_row(rows, normalized_id)
        if row_number is None:
            raise ValueError("A doação selecionada não foi encontrada.")
        _delete_row(service, SHEET_NAME, row_number)
