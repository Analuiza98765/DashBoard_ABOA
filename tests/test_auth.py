import re
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

from auth import (
    SESSION_TIMEOUT_SECONDS,
    create_session_token,
    hash_password,
    read_session_token,
    validate_password,
    verify_password,
)
from data.google_sheets import (
    _append_row,
    _execute,
    _invalidate_sheet_cache,
    _read_sheet,
    _sheet_properties,
)
from storage import (
    ADMIN_ROLE,
    COLUMNS,
    DONATION_CATALOG_FIELDS,
    DONATION_FOREIGN_KEY_COLUMNS,
    DONATION_ID_COLUMN,
    DONATION_STORAGE_COLUMNS,
    LEGACY_DONATION_STORAGE_COLUMNS,
    LEGACY_LOGIN_COLUMNS,
    LOGIN_COLUMNS,
    LOGIN_SHEET_NAME,
    SHEET_NAME,
    USER_ROLE,
    add_catalog_item,
    append_donation,
    create_account,
    delete_account,
    delete_catalog_item,
    delete_donation,
    ensure_catalogs,
    get_account_for_auth,
    list_accounts,
    list_catalog_items,
    load_donations,
    set_account_password,
    update_catalog_item,
    update_donation,
)


class GoogleSheetsCacheTests(unittest.TestCase):
    def setUp(self):
        self.spreadsheet_patch = patch(
            "data.google_sheets._spreadsheet_id",
            return_value="cache-test-sheet",
        )
        self.spreadsheet_patch.start()
        _invalidate_sheet_cache(properties=True)

    def tearDown(self):
        _invalidate_sheet_cache(properties=True)
        self.spreadsheet_patch.stop()

    def test_reads_are_cached_until_a_write_invalidates_the_sheet(self):
        service = MagicMock()
        with patch(
            "data.google_sheets._execute",
            side_effect=[
                {"values": [["old value"]]},
                None,
                {"values": [["new value"]]},
            ],
        ) as execute:
            self.assertEqual(_read_sheet(service, "Polos"), [["old value"]])
            self.assertEqual(_read_sheet(service, "Polos"), [["old value"]])
            self.assertEqual(execute.call_count, 1)

            _append_row(service, "Polos", [1, "new value"])
            self.assertEqual(_read_sheet(service, "Polos"), [["new value"]])
            self.assertEqual(execute.call_count, 3)

    def test_sheet_properties_are_cached(self):
        service = MagicMock()
        with patch(
            "data.google_sheets._execute",
            return_value={
                "sheets": [{"properties": {"title": "Logins", "sheetId": 1}}]
            },
        ) as execute:
            expected = {"Logins": 1}
            self.assertEqual(_sheet_properties(service), expected)
            self.assertEqual(_sheet_properties(service), expected)
            self.assertEqual(execute.call_count, 1)


class InMemoryGoogleSheets:
    def __init__(self):
        self.sheets = {
            SHEET_NAME: [
                list(COLUMNS),
                [
                    "Doador inicial",
                    "111",
                    "initial@example.org",
                    "Polo Centro",
                    "2026-12-01",
                    "Dinheiro",
                    "Financeira",
                    150,
                    "R$",
                ],
                [
                    "Doadora inicial",
                    "222",
                    "second@example.org",
                    "Polo Norte",
                    "2026-12-02",
                    "Alimento",
                    "Perecível",
                    5,
                    "kg",
                ],
            ]
        }

    def ensure_sheets(self, service, names):
        for name in names:
            self.sheets.setdefault(name, [])
        return {name: index for index, name in enumerate(self.sheets)}

    def properties(self, service):
        return {name: index for index, name in enumerate(self.sheets)}

    def read(self, service, name):
        return [list(row) for row in self.sheets.get(name, [])]

    def write(self, service, ranges):
        for sheet_name, cell_range, values in ranges:
            match = re.fullmatch(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?", cell_range)
            if not match:
                raise AssertionError("Unexpected test range: {}".format(cell_range))
            start_column = self._column_index(match.group(1))
            start_row = int(match.group(2)) - 1
            sheet = self.sheets.setdefault(sheet_name, [])
            for row_offset, values_row in enumerate(values):
                row_index = start_row + row_offset
                while len(sheet) <= row_index:
                    sheet.append([])
                row = sheet[row_index]
                for column_offset, value in enumerate(values_row):
                    column_index = start_column + column_offset
                    while len(row) <= column_index:
                        row.append(None)
                    row[column_index] = value

    def append(self, service, sheet_name, values):
        self.sheets.setdefault(sheet_name, []).append(list(values))

    def clear(self, service, sheet_name, cell_range):
        if cell_range != "D:D":
            raise AssertionError("Unexpected clear range: {}".format(cell_range))
        for row in self.sheets.get(sheet_name, []):
            if len(row) > 3:
                row[3] = None

    def delete(self, service, sheet_name, row_index):
        del self.sheets[sheet_name][row_index - 1]

    @staticmethod
    def _column_index(column):
        index = 0
        for character in column:
            index = index * 26 + ord(character) - ord("A") + 1
        return index - 1


class AuthenticationAndStorageTests(unittest.TestCase):
    def setUp(self):
        self.memory = InMemoryGoogleSheets()
        self.patches = [
            patch("storage._google_service", return_value=object()),
            patch("storage._spreadsheet_id", return_value="test-sheet-id"),
            patch("storage._ensure_sheets", side_effect=self.memory.ensure_sheets),
            patch("storage._read_sheet", side_effect=self.memory.read),
            patch("storage._write_ranges", side_effect=self.memory.write),
            patch("storage._append_row", side_effect=self.memory.append),
            patch("storage._clear_range", side_effect=self.memory.clear),
            patch("storage._delete_row", side_effect=self.memory.delete),
            patch("storage._sheet_properties", side_effect=self.memory.properties),
        ]
        for active_patch in self.patches:
            active_patch.start()
        ensure_catalogs()

    def tearDown(self):
        for active_patch in reversed(self.patches):
            active_patch.stop()

    def test_google_requests_are_serialized_across_threads(self):
        state_lock = threading.Lock()
        active_requests = 0
        max_active_requests = 0

        class FakeRequest:
            def execute(self):
                nonlocal active_requests, max_active_requests
                with state_lock:
                    active_requests += 1
                    max_active_requests = max(
                        max_active_requests, active_requests
                    )
                time.sleep(0.01)
                with state_lock:
                    active_requests -= 1
                return True

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: _execute(FakeRequest()), range(8)))

        self.assertEqual(results, [True] * 8)
        self.assertEqual(max_active_requests, 1)

    def test_passwords_are_hashed_and_weak_passwords_rejected(self):
        password = "Strong-Password-2026"
        encoded_hash = hash_password(password)

        self.assertNotIn(password, encoded_hash)
        self.assertTrue(verify_password(password, encoded_hash))
        self.assertFalse(verify_password("incorrect", encoded_hash))
        self.assertEqual(validate_password("12345678"), "12345678")
        with self.assertRaises(ValueError):
            validate_password("1234567")
        with self.assertRaises(ValueError):
            validate_password("123")

    def test_signed_session_token_survives_until_ten_minute_expiry(self):
        secret = b"test-session-secret-with-at-least-32-bytes"
        expires_at = 100 + SESSION_TIMEOUT_SECONDS
        token = create_session_token("teste.admin", expires_at, secret)

        self.assertEqual(
            read_session_token(token, 699, secret),
            {"username": "teste.admin", "expires_at": expires_at},
        )
        self.assertIsNone(read_session_token(token, expires_at, secret))
        self.assertIsNone(
            read_session_token(token, 200, b"a-different-test-secret-with-32-bytes")
        )
        self.assertIsNone(read_session_token(token + "tampered", 200, secret))

    def test_first_admin_and_admin_managed_accounts_are_stored_in_sheets(self):
        create_account(
            "kaua.pereira",
            hash_password("Admin-Password-2026"),
            ADMIN_ROLE,
            bootstrap=True,
        )
        create_account(
            "equipe.teste",
            hash_password("User-Password-2026"),
            USER_ROLE,
            actor_role=ADMIN_ROLE,
        )
        self.assertEqual(
            get_account_for_auth("KAUA.PEREIRA")["Permissão"], ADMIN_ROLE
        )
        self.assertEqual(
            get_account_for_auth("equipe.teste")["Permissão"], USER_ROLE
        )
        with self.assertRaises(PermissionError):
            create_account(
                "sem.permissao",
                hash_password("Another-Password-2026"),
                USER_ROLE,
                actor_role=USER_ROLE,
            )
        with self.assertRaises(PermissionError):
            set_account_password(
                "equipe.teste",
                hash_password("Unauthorized-Password-2026"),
                actor_role=USER_ROLE,
            )

        set_account_password(
            "equipe.teste",
            hash_password("Updated-User-Password-2026"),
            actor_role=ADMIN_ROLE,
        )
        updated_account = get_account_for_auth("equipe.teste")
        self.assertTrue(
            verify_password(
                "Updated-User-Password-2026",
                updated_account["Hash da senha"],
            )
        )
        self.assertEqual(
            list_accounts()[0],
            {
                "Usuário": "kaua.pereira",
                "Senha": "••••••••",
                "Permissão": ADMIN_ROLE,
            },
        )
        self.assertEqual(
            self.memory.sheets[LOGIN_SHEET_NAME][0][:len(LOGIN_COLUMNS)],
            LOGIN_COLUMNS,
        )

    def test_legacy_login_sheet_is_migrated_when_adding_an_account(self):
        encoded_hash = hash_password("Legacy-Admin-Password-2026")
        self.memory.sheets[LOGIN_SHEET_NAME] = [
            LEGACY_LOGIN_COLUMNS,
            ["legacy.admin", encoded_hash, ADMIN_ROLE, "2026-12-01"],
        ]
        self.assertEqual(
            get_account_for_auth("legacy.admin")["Permissão"], ADMIN_ROLE
        )
        create_account(
            "new.user",
            hash_password("New-User-Password-2026"),
            USER_ROLE,
            actor_role=ADMIN_ROLE,
        )
        self.assertEqual(
            self.memory.sheets[LOGIN_SHEET_NAME][0][:len(LOGIN_COLUMNS)],
            LOGIN_COLUMNS,
        )
        self.assertTrue(
            verify_password(
                "Legacy-Admin-Password-2026",
                get_account_for_auth("legacy.admin")["Hash da senha"],
            )
        )
        self.assertEqual(len(self.memory.sheets[LOGIN_SHEET_NAME]), 3)

    def test_account_deletion_requires_admin_and_preserves_a_valid_admin(self):
        create_account(
            "admin.um",
            hash_password("Admin-Password-2026"),
            ADMIN_ROLE,
            bootstrap=True,
        )
        create_account(
            "admin.dois",
            hash_password("Second-Admin-2026"),
            ADMIN_ROLE,
            actor_role=ADMIN_ROLE,
        )
        create_account(
            "usuario.teste",
            hash_password("User-Password-2026"),
            USER_ROLE,
            actor_role=ADMIN_ROLE,
        )

        with self.assertRaises(PermissionError):
            delete_account("usuario.teste", USER_ROLE, "usuario.teste")
        with self.assertRaisesRegex(ValueError, "próprio usuário"):
            delete_account("admin.um", ADMIN_ROLE, "admin.um")

        self.assertEqual(
            delete_account("usuario.teste", ADMIN_ROLE, "admin.um"),
            "usuario.teste",
        )
        self.assertIsNone(get_account_for_auth("usuario.teste"))

        delete_account("admin.dois", ADMIN_ROLE, "admin.um")
        with self.assertRaisesRegex(ValueError, "último administrador"):
            delete_account("admin.um", ADMIN_ROLE, "admin.dois")

    def test_catalog_items_require_administrator(self):
        created_item = add_catalog_item("poles", "Polo Oeste", ADMIN_ROLE)
        self.assertEqual(created_item["Nome"], "Polo Oeste")
        self.assertEqual(
            list_catalog_items("poles")[-1]["ID"], created_item["ID"]
        )
        with self.assertRaises(ValueError):
            add_catalog_item("poles", "polo oeste", ADMIN_ROLE)
        with self.assertRaises(PermissionError):
            add_catalog_item("categories", "Especial", USER_ROLE)

    def test_migrates_existing_donations_and_resolves_foreign_keys(self):
        self.assertEqual(
            self.memory.sheets[SHEET_NAME][0], DONATION_STORAGE_COLUMNS
        )
        first_donation = self.memory.sheets[SHEET_NAME][1]
        self.assertEqual(first_donation[3], 1)
        self.assertEqual(first_donation[5], 1)
        self.assertEqual(first_donation[6], 1)
        self.assertEqual(first_donation[-1], 1)
        self.assertEqual(self.memory.sheets[SHEET_NAME][2][-1], 2)
        displayed = load_donations()
        self.assertEqual(len(displayed), 2)
        self.assertEqual(displayed.iloc[0][DONATION_ID_COLUMN], 1)
        self.assertEqual(displayed.iloc[0]["Polo de Destino"], "Polo Centro")
        self.assertEqual(displayed.iloc[0]["Tipo de Doação"], "Dinheiro")
        self.assertEqual(displayed.iloc[0]["Categoria"], "Financeira")

        self.memory.sheets[SHEET_NAME][1][3] = 99999
        with self.assertRaisesRegex(ValueError, "IDs sem cadastro"):
            load_donations()

    def test_new_donations_store_catalog_ids(self):
        donation = dict(
            zip(
                COLUMNS,
                [
                    "Test donor",
                    "",
                    "",
                    "Polo Oeste",
                    "2026-12-03",
                    "Alimento",
                    "Perecível",
                    5,
                    "kg",
                ],
            )
        )
        with self.assertRaisesRegex(ValueError, "Polo de Destino"):
            append_donation(donation)
        pole = add_catalog_item("poles", "Polo Oeste", ADMIN_ROLE)
        append_donation(donation)
        row = self.memory.sheets[SHEET_NAME][-1]
        self.assertEqual(row[3], pole["ID"])
        self.assertEqual(row[5], 2)
        self.assertEqual(row[6], 2)
        self.assertEqual(row[-1], 3)
        loaded = load_donations().query("`Nome do Doador` == 'Test donor'").iloc[0]
        self.assertEqual(loaded["Polo de Destino"], "Polo Oeste")

    def test_concurrent_donation_appends_receive_unique_ids(self):
        donation = dict(
            zip(
                COLUMNS,
                [
                    "Concurrent donor",
                    "",
                    "",
                    "Polo Centro",
                    "2026-12-03",
                    "Dinheiro",
                    "Financeira",
                    10,
                    "R$",
                ],
            )
        )
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(lambda _: append_donation(donation), range(4)))

        appended_ids = [
            row[-1] for row in self.memory.sheets[SHEET_NAME][3:]
        ]
        self.assertEqual(len(appended_ids), 4)
        self.assertEqual(len(set(appended_ids)), 4)

    def test_migrates_existing_id_based_donations_to_add_stable_ids(self):
        self.memory.sheets[SHEET_NAME] = [
            list(LEGACY_DONATION_STORAGE_COLUMNS),
            ["Existing donor", "111", "", 1, "2026-12-01", 1, 1, 25, "R$"],
        ]

        ensure_catalogs()

        self.assertEqual(
            self.memory.sheets[SHEET_NAME][0], DONATION_STORAGE_COLUMNS
        )
        self.assertEqual(self.memory.sheets[SHEET_NAME][1][-1], 1)
        self.assertEqual(load_donations().iloc[0][DONATION_ID_COLUMN], 1)

    def test_updates_donation_and_only_administrators_can_delete(self):
        donation = dict(
            zip(
                COLUMNS,
                [
                    "Original donor",
                    "111",
                    "",
                    "Polo Centro",
                    "2026-12-03",
                    "Dinheiro",
                    "Financeira",
                    50,
                    "R$",
                ],
            )
        )
        append_donation(donation)
        donation_id = self.memory.sheets[SHEET_NAME][-1][-1]
        edited_donation = dict(donation)
        edited_donation["Nome do Doador"] = "Updated donor"
        edited_donation["Quantidade"] = 75

        update_donation(donation_id, edited_donation)

        updated = load_donations().query(
            "`Nome do Doador` == 'Updated donor'"
        ).iloc[0]
        self.assertEqual(updated["Nome do Doador"], "Updated donor")
        self.assertEqual(updated["Quantidade"], 75)
        self.assertEqual(updated[DONATION_ID_COLUMN], donation_id)
        with self.assertRaises(PermissionError):
            delete_donation(donation_id, USER_ROLE)

        delete_donation(donation_id, ADMIN_ROLE)
        self.assertEqual(
            len(
                load_donations().query(
                    "`Nome do Doador` == 'Updated donor'"
                )
            ),
            0,
        )

    def test_rename_keeps_donation_reference_and_delete_checks_it(self):
        pole = add_catalog_item("poles", "Polo em uso", ADMIN_ROLE)
        donation = dict(
            zip(
                COLUMNS,
                [
                    "Doador teste",
                    "",
                    "",
                    pole["Nome"],
                    "2026-12-03",
                    "Alimento",
                    "Perecível",
                    5,
                    "kg",
                ],
            )
        )
        append_donation(donation)
        renamed = update_catalog_item(
            "poles", pole["ID"], "Polo renovado", ADMIN_ROLE
        )
        self.assertEqual(renamed["ID"], pole["ID"])
        self.assertEqual(
            self.memory.sheets[SHEET_NAME][-1][
                DONATION_STORAGE_COLUMNS.index(
                    DONATION_FOREIGN_KEY_COLUMNS["Polo de Destino"]
                )
            ],
            pole["ID"],
        )
        loaded = load_donations().query(
            "`Nome do Doador` == 'Doador teste'"
        ).iloc[0]
        self.assertEqual(loaded["Polo de Destino"], "Polo renovado")
        with self.assertRaisesRegex(ValueError, "está associado a 1"):
            delete_catalog_item("poles", pole["ID"], ADMIN_ROLE)
        with self.assertRaises(PermissionError):
            update_catalog_item(
                "poles", pole["ID"], "Sem permissão", USER_ROLE
            )

    def test_unused_catalog_item_can_be_deleted(self):
        pole = add_catalog_item("poles", "Polo sem uso", ADMIN_ROLE)
        removed = delete_catalog_item("poles", pole["ID"], ADMIN_ROLE)
        self.assertEqual(removed, pole)
        self.assertNotIn(
            pole["ID"],
            [item["ID"] for item in list_catalog_items("poles")],
        )


if __name__ == "__main__":
    unittest.main()
