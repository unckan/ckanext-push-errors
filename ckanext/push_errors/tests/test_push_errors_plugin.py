import traceback
import pytest
from unittest.mock import patch, ANY, MagicMock
from werkzeug.exceptions import InternalServerError, Unauthorized, Forbidden, NotFound
from ckan.plugins import toolkit
from ckanext.push_errors.plugin import PushErrorsPlugin


@patch("ckanext.push_errors.plugin.push_message")
def test_error_handler(mock_push_message, app):
    """Test that the error handler processes exceptions correctly."""
    # Crear un mock para la app con el método register_error_handler
    mock_app = MagicMock()
    mock_app.register_error_handler = MagicMock()

    # Instanciar el plugin directamente
    plugin = PushErrorsPlugin()
    plugin.make_middleware(mock_app, {})

    # Obtener el error_handler registrado desde el mock
    error_handler = mock_app.register_error_handler.call_args[0][1]

    # Simular la excepción
    try:
        error_handler(InternalServerError("Test exception"))
    except InternalServerError:
        pass

    # Verificar que push_message fue llamado correctamente
    mock_push_message.assert_called_once()
    assert "Test exception" in mock_push_message.call_args[0][0]


@pytest.mark.parametrize("exception", [
    Unauthorized("Unauthorized access"),
    Forbidden("Forbidden access"),
    NotFound("Page not found"),
    InternalServerError("Internal error"),
])
@patch("ckanext.push_errors.plugin.push_message")
def test_middleware_handles_multiple_exceptions(mock_push_message, exception):
    """Test that the middleware handles different exceptions correctly."""
    mock_app = MagicMock()
    mock_app.register_error_handler = MagicMock()

    # Instanciar el plugin
    plugin = PushErrorsPlugin()
    plugin.make_middleware(mock_app, {})
    error_handler = mock_app.register_error_handler.call_args[0][1]

    try:
        error_handler(exception)
    except type(exception):
        pass

    # For HTTP errors 401, 403, 404 (or their corresponding exceptions), push_message should not be called.
    if isinstance(exception, (Unauthorized, Forbidden, NotFound)):
        mock_push_message.assert_not_called()
    else:
        mock_push_message.assert_called_once_with(ANY)


@pytest.mark.parametrize("limit", [0, 200, 10000])
@patch("ckanext.push_errors.plugin.push_message")
def test_traceback_keeps_failure_location(mock_push_message, monkeypatch, limit):
    monkeypatch.setitem(toolkit.config, "ckanext.push_errors.traceback_length", str(limit))
    app = MagicMock()
    PushErrorsPlugin().make_middleware(app, {})
    error_handler = app.register_error_handler.call_args.args[1]

    def fail(cause):
        raise ValueError("Outer error") from cause

    try:
        raise RuntimeError("Inner error" + "*" * 1000)
    except RuntimeError as cause:
        try:
            fail(cause)
        except ValueError as exc:
            full_trace = traceback.format_exc()
            with pytest.raises(ValueError) as raised:
                error_handler(exc)
            assert raised.value is exc

    mock_push_message.assert_called_once()
    trace = mock_push_message.call_args.args[0].split("```")[1]
    assert trace == (full_trace[-limit:] if limit else "")
    if limit:
        assert "in fail" in trace
        assert trace.endswith("ValueError: Outer error\n")
