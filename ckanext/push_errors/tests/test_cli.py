from unittest.mock import patch

import pytest
from requests import Response

from ckanext.push_errors.cli.base import push_message_cli


@pytest.mark.parametrize("status", [200, 204, 403, 500, None])
@patch("ckanext.push_errors.cli.base.push_message")
def test_push_message_cli(mock_push, cli, status):
    response = None
    if status is not None:
        response = Response()
        response.status_code = status
    mock_push.return_value = response

    result = cli.invoke(push_message_cli, ["--message", "private-message"])

    mock_push.assert_called_once_with("private-message")
    assert "private-message" not in result.output
    if status in (200, 204):
        assert result.exit_code == 0
        assert "Message sent" in result.output
    else:
        assert result.exit_code == 1
        assert "Message not sent" in result.output
        if status is not None:
            assert f"HTTP {status}" in result.output
