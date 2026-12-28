import click
from ckanext.push_errors.logging import push_message


@click.command('push-message', short_help='Push message')
@click.option('--message', '-m', help='Message to be pushed')
def push_message_cli(message):
    """ Push a message """

    try:
        response = push_message(message)
    except Exception as exc:
        raise click.ClickException(f'Push failed ({type(exc).__name__})') from None

    if response is None:
        raise click.ClickException('Message not sent. Check the push-errors logs.')
    if not 200 <= response.status_code < 300:
        raise click.ClickException(f'Message not sent (HTTP {response.status_code})')
    click.secho('Message sent', fg='green')
