"""Offline checks for dates, collection output and API error messages."""

import json
import unittest
from datetime import date
from unittest.mock import patch

import httpx

import oura_mcp as oura


class DateTests(unittest.TestCase):
    def test_default_week_includes_today_and_crosses_leap_day(self):
        with patch.object(oura, "date") as clock:
            clock.today.return_value = date(2024, 3, 1)
            self.assertEqual(
                oura._default_dates(None, None), ("2024-02-24", "2024-03-01")
            )
            self.assertEqual(
                oura._build_date_params("2024-02-29", None),
                {"start_date": "2024-02-29", "end_date": "2024-03-01"},
            )
            self.assertEqual(
                oura._default_dates(None, "2024-02-29"), ("2024-02-24", "2024-02-29")
            )

    def test_explicit_dates_and_optional_cursor(self):
        dates = {"start_date": "2025-01-02", "end_date": "2025-01-03"}
        self.assertEqual(oura._build_date_params(**dates), dates)
        self.assertEqual(
            oura._build_date_params(**dates, next_token="page-2"),
            {**dates, "next_token": "page-2"},
        )


class ActivityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dates = {"start_date": "2025-01-02", "end_date": "2025-01-03"}
        self.page = {
            "data": [{"day": "2025-01-02", "steps": 1234, "score": 0}],
            "next_token": "page-3",
        }

    async def test_markdown_preserves_zero_and_shows_next_page(self):
        params = oura.DateRangeInput(**self.dates, next_token="page-2")
        with patch.object(oura, "_api_get", return_value=self.page) as fetch:
            text = await oura.oura_get_daily_activity(params)
        fetch.assert_awaited_once_with(
            "daily_activity", {**self.dates, "next_token": "page-2"}
        )
        self.assertIn("2025-01-02 → 2025-01-03", text)
        self.assertIn("Score: **0**", text)
        self.assertIn("**Steps**: 1,234", text)
        self.assertIn("next_token: `page-3`", text)

    async def test_json_preserves_the_entire_page(self):
        params = oura.DateRangeInput(
            **self.dates, response_format=oura.ResponseFormat.JSON
        )
        with patch.object(oura, "_api_get", return_value=self.page) as fetch:
            text = await oura.oura_get_daily_activity(params)
        fetch.assert_awaited_once_with("daily_activity", self.dates)
        self.assertEqual(json.loads(text), self.page)


class ErrorTests(unittest.TestCase):
    def test_missing_configuration(self):
        with patch.object(oura, "os") as system:
            system.environ = {}
            with self.assertRaises(ValueError) as error:
                oura._get_token()
        self.assertIn("Configuration error:", oura._handle_error(error.exception))

    def test_http_errors(self):
        request = httpx.Request("GET", "https://example.invalid/")
        for status, hint in (
            (401, "Unauthorized"),
            (403, "required scope"),
            (404, "not found"),
            (429, "Wait a moment and retry"),
        ):
            with self.subTest(status=status):
                response = httpx.Response(status, request=request)
                error = httpx.HTTPStatusError(
                    "test", request=request, response=response
                )
                self.assertIn(hint, oura._handle_error(error))

    def test_timeout(self):
        self.assertIn("timed out", oura._handle_error(httpx.ReadTimeout("test")))
