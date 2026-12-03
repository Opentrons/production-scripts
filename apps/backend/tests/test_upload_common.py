from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from modules.uploads.handler.drivers.csv_driver import CsvDriver
from modules.uploads.handler.drivers.google_drive import GoogleDriveDriver
from modules.uploads.handler.product_catalog import get_upload_handler_config
from modules.uploads.handler.uploaders.common import UploadCommonMixin


class _ExecutableRequest:
    def __init__(self, callback) -> None:
        self.callback = callback

    def execute(self):
        return self.callback()


class _FakeSpreadsheets:
    def __init__(self) -> None:
        self.batch_updates: list[dict] = []

    def batchUpdate(self, **kwargs):
        return _ExecutableRequest(lambda: self.batch_updates.append(kwargs) or {})


UPLOAD_CONFIG_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "modules"
    / "uploads"
    / "handler"
    / "configs"
)


def test_normalize_csv_columns_expands_a_to_ap() -> None:
    columns = UploadCommonMixin.normalize_csv_columns(["A-AP"])

    assert len(columns) == 42
    assert columns[0] == "A"
    assert columns[-1] == "AP"


def test_prepare_csv_batch_updates_uses_expanded_range_width() -> None:
    csv_data = [[["value"]]]

    values, ranges = UploadCommonMixin.prepare_csv_batch_updates(csv_data, ["A-AP"])

    assert len(values[0][0]) == 42
    assert ranges == ["!A1:AP1"]


def test_prepare_csv_batch_updates_truncates_columns_outside_range() -> None:
    csv_data = [[["a", "b", "not-uploaded"]]]

    values, ranges = UploadCommonMixin.prepare_csv_batch_updates(csv_data, ["A-B"])

    assert values == [[["a", "b"]]]
    assert ranges == ["!A1:B1"]


def test_prepare_csv_batch_updates_allows_empty_trailing_columns() -> None:
    csv_data = [[["a", "b", "", ""]]]

    values, ranges = UploadCommonMixin.prepare_csv_batch_updates(csv_data, ["A-B"])

    assert values == [[['a', 'b']]]
    assert ranges == ["!A1:B1"]


def test_csv_driver_reads_only_configured_column_count(tmp_path: Path) -> None:
    csv_path = tmp_path / "report.csv"
    csv_path.write_text("a,b,c,d,e,f\n1,2,3,4,5,6\n", encoding="utf-8")

    rows = CsvDriver().read_csv_rows(str(csv_path), max_columns=4)

    assert rows == [
        [["a", "b", "c", "d"]],
        [["1", "2", "3", "4"]],
    ]


def test_tracker_cleanup_deletes_only_an_exact_matching_last_row() -> None:
    spreadsheets = _FakeSpreadsheets()
    requested_ranges = []

    def get_excel_sheet(**kwargs):
        requested_ranges.append(kwargs["range"])
        if kwargs["range"] == "'Opentrons Robot'!A:A":
            return [["header"], ["fake-sn"]]
        if kwargs["range"] == "'Opentrons Robot'!A2:B2":
            return [["fake-sn", "PASS", ""]]
        return []

    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(
        get_excel_sheet=get_excel_sheet,
        get_sheet_gid_map=lambda _spreadsheet_id: {"Opentrons Robot": 42},
        sheet_service_client=SimpleNamespace(spreadsheets=lambda: spreadsheets),
    )

    assert uploader.delete_last_tracker_row_if_matches(
        "tracker-id",
        "Opentrons Robot",
        ["other-sn", "PASS"],
        "A",
        "B",
    ) is False
    assert spreadsheets.batch_updates == []

    assert uploader.delete_last_tracker_row_if_matches(
        "tracker-id",
        "Opentrons Robot",
        ["fake-sn", "PASS"],
        "A",
        "B",
    ) is True
    assert requested_ranges == [
        "'Opentrons Robot'!A:A",
        "'Opentrons Robot'!A2:B2",
        "'Opentrons Robot'!A:A",
        "'Opentrons Robot'!A2:B2",
    ]
    assert spreadsheets.batch_updates == [
        {
            "spreadsheetId": "tracker-id",
            "body": {
                "requests": [
                    {
                        "deleteDimension": {
                            "range": {
                                "sheetId": 42,
                                "dimension": "ROWS",
                                "startIndex": 1,
                                "endIndex": 2,
                            }
                        }
                    }
                ]
            },
        }
    ]


def test_get_first_blank_tracker_row_checks_all_configured_columns() -> None:
    requested_ranges = []

    def get_excel_sheet(**kwargs):
        requested_ranges.append(kwargs["range"])
        rows = [
            ["id", "name", "status", "time"],
            ["id-1", "unit-1", "PASS", "2026-09-16"],
            ["", "", "", ""],
            ["id-3", "unit-3", "PASS", "2026-09-16"],
        ]
        rows.extend([["reserved"]] * 6)
        rows.append(["", "", "", ""])
        return rows

    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(get_excel_sheet=get_excel_sheet)

    assert uploader.get_first_blank_tracker_row("tracker-id", "Unit Tracker", "F:I") == 11
    assert requested_ranges == ["'Unit Tracker'!F:I"]


def test_get_first_blank_tracker_row_appends_after_used_rows() -> None:
    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(
        get_excel_sheet=lambda **_kwargs: [["a", "b"], ["c", "d"]],
    )

    assert uploader.get_first_blank_tracker_row("tracker-id", "Unit Tracker", "F:I") == 11


def test_tracker_read_failure_is_not_treated_as_an_empty_sheet() -> None:
    driver = GoogleDriveDriver.__new__(GoogleDriveDriver)
    driver.sheet_service_client = MagicMock()
    values = driver.sheet_service_client.spreadsheets.return_value.values.return_value
    values.get.return_value.execute.side_effect = RuntimeError("permission denied")
    uploader = UploadCommonMixin()
    uploader.gdrive = driver
    with pytest.raises(RuntimeError, match="permission denied"):
        uploader.get_first_blank_tracker_row("tracker-id", "Unit Tracker", "F:AI")
    assert values.get.call_args.kwargs["valueRenderOption"] == "FORMULA"


def test_get_first_blank_tracker_row_skips_first_ten_rows() -> None:
    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(
        get_excel_sheet=lambda **_kwargs: [
            ["reserved"],
            ["reserved"],
            ["", "", "", ""],
            ["reserved"],
            ["reserved"],
            ["reserved"],
            ["reserved"],
            ["reserved"],
            ["reserved"],
            ["reserved"],
            ["used", "", "", ""],
            ["", "", "", ""],
        ],
    )

    assert uploader.get_first_blank_tracker_row("tracker-id", "Unit Tracker", "F:I") == 12


def test_get_first_blank_tracker_row_can_start_after_two_header_rows() -> None:
    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(
        get_excel_sheet=lambda **_kwargs: [
            ["header"],
            ["header"],
            ["used", "VM1020260615001", "FAIL", ""],
            ["", "", "", ""],
        ],
    )

    assert uploader.get_first_blank_tracker_row(
        "tracker-id", "ControlBox", "G:DE", start_row=3
    ) == 4


def test_tracker_capacity_expands_a_full_sheet() -> None:
    spreadsheets = _FakeSpreadsheets()
    uploader = UploadCommonMixin()
    uploader.gdrive = SimpleNamespace(
        get_sheet_info=lambda _spreadsheet_id: [
            {
                "sheet_id": 42,
                "title": "Opentrons OT3",
                "grid_properties": {"rowCount": 11521},
            }
        ],
        sheet_service_client=SimpleNamespace(spreadsheets=lambda: spreadsheets),
    )

    assert uploader.ensure_tracker_row_capacity(
        "tracker-id",
        "Opentrons OT3",
        11522,
    ) is True
    assert spreadsheets.batch_updates == [
        {
            "spreadsheetId": "tracker-id",
            "body": {
                "requests": [
                    {
                        "appendDimension": {
                            "sheetId": 42,
                            "dimension": "ROWS",
                            "length": 1,
                        }
                    }
                ]
            },
        }
    ]


@pytest.mark.parametrize("config_name", ["upload_debug.yaml", "upload_production.yaml"])
def test_gravimetric_upload_uses_configured_a_to_d_columns(config_name: str) -> None:
    config = yaml.safe_load((UPLOAD_CONFIG_DIR / config_name).read_text(encoding="utf-8"))

    for upload_key in ("1ch_update_volume", "8ch_update_volume"):
        configured_range = config[upload_key][0]["Range"]
        columns = UploadCommonMixin.normalize_csv_columns(configured_range)

        csv_data = [[["a", "b", "c", "d", "not-uploaded"]]]
        values, ranges = UploadCommonMixin.prepare_csv_batch_updates(
            csv_data, configured_range
        )

        assert columns == ["A", "B", "C", "D"]
        assert values == [[["a", "b", "c", "d"]]]
        assert ranges == ["!A1:D1"]


@pytest.mark.parametrize("config_name", ["upload_debug.yaml", "upload_production.yaml"])
def test_vacuum_qc_upload_uses_controlbox_and_widened_summary_range(config_name: str) -> None:
    config = yaml.safe_load((UPLOAD_CONFIG_DIR / config_name).read_text(encoding="utf-8"))
    vacuum = config["vacuum_update_qc"][0]
    copy_data = vacuum["ifcopydata"][0]
    paste = vacuum["ifpaste"][0]

    assert copy_data["copyRange"] == ["!A3:CY3"]
    assert copy_data["failures"] == "!C3:C3"
    assert copy_data["summary_source_sheet_name"] == "Summary"
    assert paste["pastelineRange"] == {"star": "G", "end": "DE"}
    assert paste["unit_tracker_tab"] == "ControlBox"
    assert vacuum["result_cell"] == "!A5:A5"

    for oem_config in vacuum["oem"].values():
        assert oem_config["copyRange"] == ["!A3:CY3"]
        assert oem_config["failures"] == "!C3:C3"
        assert oem_config["pastelineRange"] == {"star": "G", "end": "DE"}

    handler = get_upload_handler_config("vacuum_update_qc")
    assert handler.tracker_sheet_name_template == "ControlBox"
    assert handler.tracker_data_start_row == 3

