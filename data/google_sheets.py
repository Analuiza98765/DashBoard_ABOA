import json
import os
import threading
import time
from pathlib import Path

DEFAULT_GOOGLE_SHEETS_ID = "1cSphj7sGr5hhhrGaZ2zIgEmLkYJ3aEkuc3kp7o8DW1E"

_service_lock = threading.Lock()
_request_lock = threading.Lock()
_sheet_cache_lock = threading.Lock()
_sheet_cache = {}
_sheet_properties_cache = {}
_SHEET_CACHE_TTL_SECONDS = 10
_service = None
_service_key = None


def _config_value(name):
    value = os.environ.get(name)
    if value:
        return value.strip()
    try:
        import streamlit as st
        from streamlit.errors import StreamlitSecretNotFoundError
    except ImportError:
        return ""
    try:
        return str(st.secrets.get(name, "")).strip()
    except StreamlitSecretNotFoundError:
        return ""


def _spreadsheet_id():
    return _config_value("ABOA_GOOGLE_SHEETS_ID") or DEFAULT_GOOGLE_SHEETS_ID


def _google_service():
    global _service, _service_key

    spreadsheet_id = _spreadsheet_id()
    credentials_json = _config_value("ABOA_GOOGLE_CREDENTIALS_JSON")
    credentials_file = _config_value("ABOA_GOOGLE_CREDENTIALS_FILE")
    if credentials_json:
        key = ("json", credentials_json)
    elif credentials_file:
        key = ("file", str(Path(credentials_file).expanduser().resolve()))
    else:
        raise ValueError(
            "Configure ABOA_GOOGLE_CREDENTIALS_FILE ou "
            "ABOA_GOOGLE_CREDENTIALS_JSON para acessar a planilha."
        )

    with _service_lock:
        if _service is not None and _service_key == key:
            return _service
        try:
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
        except ImportError as error:
            raise ImportError(
                "Instale as dependências do Google Sheets com "
                "'python -m pip install -r requirements.txt'."
            ) from error

        try:
            if credentials_json:
                credentials = Credentials.from_service_account_info(
                    json.loads(credentials_json),
                    scopes=["https://www.googleapis.com/auth/spreadsheets"],
                )
            else:
                path = Path(credentials_file).expanduser()
                if not path.is_file():
                    raise FileNotFoundError(
                        "Arquivo de credenciais não encontrado: {}".format(path)
                    )
                credentials = Credentials.from_service_account_file(
                    str(path),
                    scopes=["https://www.googleapis.com/auth/spreadsheets"],
                )
        except (ValueError, OSError) as error:
            raise ValueError(
                "Não foi possível carregar as credenciais Google: {}".format(error)
            ) from error

        _service = build(
            "sheets",
            "v4",
            credentials=credentials,
            cache_discovery=False,
        )
        _service_key = key
        return _service


def _execute(request):
    try:
        from googleapiclient.errors import HttpError
    except ImportError as error:
        raise ImportError(
            "Instale as dependências do Google Sheets com "
            "'python -m pip install -r requirements.txt'."
        ) from error
    try:
        # httplib2 transports are not thread-safe; Streamlit can rerun this
        # shared service concurrently for multiple sessions.
        with _request_lock:
            return request.execute()
    except HttpError as error:
        status = getattr(error, "status_code", None)
        if status is None and getattr(error, "resp", None) is not None:
            status = getattr(error.resp, "status", None)
        if status in (401, 403):
            raise PermissionError(
                "Acesso negado pelo Google Sheets. Compartilhe a planilha com o "
                "e-mail da conta de serviço e conceda permissão de Editor."
            ) from error
        if status == 429:
            raise OSError(
                "Cota de leituras do Google Sheets excedida (HTTP 429). "
                "Aguarde um minuto antes de tentar novamente."
            ) from error
        raise OSError(
            "Falha na API do Google Sheets{}.".format(
                " (HTTP {})".format(status) if status else ""
            )
        ) from error


def _quoted_sheet(sheet_name):
    return "'{}'".format(sheet_name.replace("'", "''"))


def _invalidate_sheet_cache(sheet_name=None, properties=False):
    spreadsheet_id = _spreadsheet_id()
    with _sheet_cache_lock:
        if sheet_name is None and not properties:
            stale_keys = [
                key for key in _sheet_cache if key[0] == spreadsheet_id
            ]
            for key in stale_keys:
                _sheet_cache.pop(key, None)
        elif sheet_name is not None:
            _sheet_cache.pop((spreadsheet_id, sheet_name), None)
        if properties:
            _sheet_properties_cache.pop(spreadsheet_id, None)


def _read_sheet(service, sheet_name):
    spreadsheet_id = _spreadsheet_id()
    cache_key = (spreadsheet_id, sheet_name)
    with _sheet_cache_lock:
        cached = _sheet_cache.get(cache_key)
        if cached and cached[0] > time.monotonic():
            return [list(row) for row in cached[1]]

        response = _execute(
            service.spreadsheets()
            .values()
            .get(
                spreadsheetId=spreadsheet_id,
                range="{}!A:Z".format(_quoted_sheet(sheet_name)),
                valueRenderOption="UNFORMATTED_VALUE",
                dateTimeRenderOption="SERIAL_NUMBER",
            )
        )
        rows = response.get("values", [])
        snapshot = [list(row) for row in rows]
        _sheet_cache[cache_key] = (
            time.monotonic() + _SHEET_CACHE_TTL_SECONDS,
            snapshot,
        )
        return [list(row) for row in snapshot]


def _write_ranges(service, ranges):
    if not ranges:
        return
    data = [
        {
            "range": "{}!{}".format(_quoted_sheet(sheet_name), cell_range),
            "values": values,
        }
        for sheet_name, cell_range, values in ranges
    ]
    _execute(
        service.spreadsheets()
        .values()
        .batchUpdate(
            spreadsheetId=_spreadsheet_id(),
            body={"valueInputOption": "USER_ENTERED", "data": data},
        )
    )
    for sheet_name in {sheet_name for sheet_name, _, _ in ranges}:
        _invalidate_sheet_cache(sheet_name)


def _clear_range(service, sheet_name, cell_range):
    _execute(
        service.spreadsheets()
        .values()
        .clear(
            spreadsheetId=_spreadsheet_id(),
            range="{}!{}".format(_quoted_sheet(sheet_name), cell_range),
            body={},
        )
    )
    _invalidate_sheet_cache(sheet_name)


def _delete_row(service, sheet_name, row_index):
    sheet_id = _sheet_properties(service)[sheet_name]
    _execute(
        service.spreadsheets()
        .batchUpdate(
            spreadsheetId=_spreadsheet_id(),
            body={
                "requests": [
                    {
                        "deleteDimension": {
                            "range": {
                                "sheetId": sheet_id,
                                "dimension": "ROWS",
                                "startIndex": row_index - 1,
                                "endIndex": row_index,
                            }
                        }
                    }
                ]
            },
        )
    )
    _invalidate_sheet_cache(sheet_name)


def _append_row(service, sheet_name, values):
    _execute(
        service.spreadsheets()
        .values()
        .append(
            spreadsheetId=_spreadsheet_id(),
            range="{}!A:Z".format(_quoted_sheet(sheet_name)),
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [values]},
        )
    )
    _invalidate_sheet_cache(sheet_name)


def _sheet_properties(service):
    spreadsheet_id = _spreadsheet_id()
    with _sheet_cache_lock:
        cached = _sheet_properties_cache.get(spreadsheet_id)
        if cached and cached[0] > time.monotonic():
            return dict(cached[1])

        response = _execute(
            service.spreadsheets()
            .get(
                spreadsheetId=spreadsheet_id,
                fields="sheets.properties(sheetId,title)",
            )
        )
        properties = {
            item["properties"]["title"]: item["properties"]["sheetId"]
            for item in response.get("sheets", [])
        }
        _sheet_properties_cache[spreadsheet_id] = (
            time.monotonic() + _SHEET_CACHE_TTL_SECONDS,
            properties,
        )
        return dict(properties)


def _ensure_sheets(service, names):
    properties = _sheet_properties(service)
    missing = [name for name in names if name not in properties]
    if missing:
        _execute(
            service.spreadsheets()
            .batchUpdate(
                spreadsheetId=_spreadsheet_id(),
                body={
                    "requests": [
                        {"addSheet": {"properties": {"title": name}}}
                        for name in missing
                    ]
                },
            )
        )
        for name in missing:
            _invalidate_sheet_cache(name)
        _invalidate_sheet_cache(properties=True)
        properties = _sheet_properties(service)
    return properties
