import requests
import logging
import pytest
from datetime import datetime
from unittest.mock import patch
from ckan.plugins import toolkit
from ckanext.push_errors.logging import push_message, PushErrorHandler
from ckanext.push_errors import __VERSION__ as push_errors_version

logging.basicConfig(level=logging.DEBUG)


class TestPushErrorLogging:

    @pytest.mark.ckan_config("ckanext.push_errors.url", "http://mock-url-99.com")
    @pytest.mark.ckan_config("ckanext.push_errors.headers", '{"Authorization": "Bearer {site_url}"}')
    @pytest.mark.ckan_config("ckan.site_url", 'http://my-site.org')
    @patch("ckanext.push_errors.logging.can_send_message", return_value=True)
    @patch("ckanext.push_errors.logging.ckan_version", new="2.11.1")
    @patch("ckanext.push_errors.logging.datetime")
    @patch("ckanext.push_errors.logging.requests.post")
    def test_push_message_with_valid_config(self, mock_post, mock_datetime, _can_send):
        fixed_time = datetime(2025, 1, 23, 14, 6, 38)
        mock_datetime.now.return_value = fixed_time
        mock_datetime.side_effect = lambda *a, **kw: datetime(*a, **kw)

        mock_post.return_value.status_code = 200

        pushed_msg = "Test message"
        expected_message_parts = [
            "PUSH_ERROR",
            "CKAN 2.11.1",
            pushed_msg,
            f"v{push_errors_version}",
        ]

        response = push_message(pushed_msg)
        # get all args for the post call
        args, kwargs = mock_post.call_args
        # check the URL (first param)
        assert args[0] == "http://mock-url-99.com"
        # check the json data
        msg = kwargs["json"]
        # check if all expected parts are in the message
        for part in expected_message_parts:
            assert part in msg["message"]
        # check the headers
        assert kwargs["headers"] == {"Authorization": "Bearer http://my-site.org"}

        assert response.status_code == 200

    @pytest.mark.ckan_config("ckanext.push_errors.url", "")
    @patch("ckanext.push_errors.logging.can_send_message", return_value=True)
    @patch("ckanext.push_errors.logging.log")
    def test_push_message_with_invalid_url(self, mock_log, _):
        response = push_message("Test message")
        mock_log.warning.assert_called_once_with(
            'push-errors: No URL configured. Message not sent.'
        )
        assert response is None

    @pytest.mark.ckan_config("ckanext.push_errors.method", "INVALID_METHOD")
    @patch("ckanext.push_errors.logging.can_send_message", return_value=True)
    @patch("ckanext.push_errors.logging.log")
    def test_push_message_with_invalid_method(self, mock_log, _):
        response = push_message("Test message")
        mock_log.error.assert_called_once_with('push-errors: Invalid method')
        assert response is None

    @patch("ckanext.push_errors.logging.can_send_message", return_value=True)
    @patch("ckanext.push_errors.logging.requests.post")
    def test_network_error_hides_webhook(self, mock_post, _, caplog, monkeypatch):
        url = "https://example.invalid/services/private-token"
        monkeypatch.setitem(toolkit.config, "ckanext.push_errors.url", url)
        mock_post.side_effect = requests.ConnectionError(f"Failed to connect to {url}")
        with caplog.at_level(logging.DEBUG, logger="ckanext.push_errors.logging"):
            assert push_message("Test message") is None
        assert "ConnectionError" in caplog.text
        assert "private-token" not in caplog.text

    @pytest.mark.parametrize("status", [200, 204, 400, 403, 404, 429, 500])
    @patch("ckanext.push_errors.logging.can_send_message", return_value=True)
    @patch("ckanext.push_errors.logging.requests.post")
    def test_http_status_and_privacy(self, mock_post, _, status, caplog, monkeypatch):
        url = "https://example.invalid/services/private-token"
        monkeypatch.setitem(toolkit.config, "ckanext.push_errors.url", url)
        monkeypatch.setitem(toolkit.config, "ckanext.push_errors.headers",
                            '{"Authorization": "private-header"}')
        response = requests.Response()
        response.status_code = status
        response._content = b"invalid_payload" if status == 400 else url.encode()
        mock_post.return_value = response

        with caplog.at_level(logging.DEBUG, logger="ckanext.push_errors.logging"):
            assert push_message("private-message") is response

        outcome = "Message sent" if status < 300 else "Message not sent"
        assert f"{outcome} (HTTP {status})" in caplog.text
        if status == 400:
            assert "invalid_payload" in caplog.text
        for secret in ("private-token", "private-header", "private-message"):
            assert secret not in caplog.text

    @patch("ckanext.push_errors.logging.push_message")
    def test_critical_error_logging(self, mock_push_message):
        logger = logging.Logger("ckan")
        logger.addHandler(PushErrorHandler())
        logger.critical("This is a critical error!")
        mock_push_message.assert_called_once()
        message = mock_push_message.call_args.args[0]
        assert "This is a critical error!" in message
        assert "TRACE" not in message

    @patch("ckanext.push_errors.logging.push_message")
    def test_critical_with_exception(self, mock_push_message, monkeypatch):
        monkeypatch.setitem(toolkit.config, "ckanext.push_errors.traceback_length", "100")
        logger = logging.Logger("ckan")
        logger.addHandler(PushErrorHandler())
        try:
            raise RuntimeError("Failed operation")
        except RuntimeError:
            logger.critical("Operation %s failed", 42, exc_info=True)

        mock_push_message.assert_called_once()
        message = mock_push_message.call_args.args[0]
        assert "Operation 42 failed" in message
        trace = message.split("```")[1]
        assert len(trace) <= 100
        assert trace.endswith("RuntimeError: Failed operation")

    @patch("ckanext.push_errors.logging.push_message")
    def test_critical_keeps_last_4000_characters_by_default(self, mock_push_message, monkeypatch):
        monkeypatch.delitem(toolkit.config, "ckanext.push_errors.traceback_length", raising=False)
        logger = logging.Logger("ckan")
        logger.addHandler(PushErrorHandler())

        try:
            try:
                raise ValueError("INICIO-PRUEBA " + "0123456789" * 500)
            except ValueError as cause:
                raise RuntimeError("FINAL-PRUEBA-4000") from cause
        except RuntimeError as exc:
            full_trace = logging.Formatter().formatException(
                (type(exc), exc, exc.__traceback__)
            )
            logger.critical("Prueba local de recorte", exc_info=True)

        mock_push_message.assert_called_once()
        trace = mock_push_message.call_args.args[0].split("```")[1]
        assert len(full_trace) > 4000
        assert trace == full_trace[-4000:]
        assert "INICIO-PRUEBA" not in trace
        assert 'raise RuntimeError("FINAL-PRUEBA-4000") from cause' in trace
        assert trace.endswith("RuntimeError: FINAL-PRUEBA-4000")
