import os
import sys
import re

COLORS = {'PASS':'32', 'FAIL':'31', 'WARN':'33', 'UNKNOWN':'35', 'INFO':'36', 'TITLE':'1;36', 'CMD':'1;32'}

def clean(value):
    return re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', str(value))

def paint(text, kind):
    if sys.stdout.isatty() and 'NO_COLOR' not in os.environ and os.environ.get('TERM') != 'dumb':
        return f'\033[{COLORS[kind]}m{text}\033[0m'
    return text

def heading(text):
    print('\n' + paint('═' * 64, 'INFO'))
    print(paint('  ' + text, 'TITLE'))
    print(paint('═' * 64, 'INFO'))

def result(name, status, detail):
    print(f'  {clean(name):<25} {paint(f"[{status:^7}]", status)}  {clean(detail)}')

def guide(text, command=None, details=()):
    print('\n' + paint('  ┌─ ACTION REQUIRED', 'WARN'))
    print('  │ ' + clean(text))
    for detail in details:
        print('  │ ' + paint(clean(detail), 'CMD'))
    if command:
        if os.environ.get('TOPIKOMAIL_CLI') == 'topiko-mail':
            command = command.replace('./topikomail.sh', 'topiko-mail')
        print('  │ ' + paint('$ ' + clean(command), 'CMD'))
    print(paint('  └' + '─' * 48, 'WARN'))

def info(text):
    if os.environ.get('TOPIKOMAIL_CLI') == 'topiko-mail':
        text = text.replace('./topikomail.sh', 'topiko-mail')
    print(paint('  › ', 'INFO') + clean(text))


def choose(prompt, options, default=None):
    """Display explicit choices and reject mistyped answers."""
    for key, label in options.items():
        print('  ' + paint('[' + key + ']', 'CMD') + ' ' + label)
    while True:
        value = input('  ' + prompt + (f' [Enter = {default}]' if default else '') + ': ').strip().lower()
        if not value and default is not None:
            return default
        if value in options:
            return value
        info('Invalid selection. Choose one of the displayed options.')


def manual_spamhaus(kind, value):
    guide('Open the link and check the actual Spamhaus result before answering:',
          details=('https://check.spamhaus.org/query/' + kind + '/' + value,))
    answer = choose('Select the result shown on Spamhaus', {
        '1': 'NOT LISTED / No issues found (clear)',
        '2': 'LISTED / Spamhaus reports a listing (blocked)',
        '3': 'Check later / I am not sure',
        '0': 'Cancel this check',
    }, default='3')
    if answer == '0':
        raise KeyboardInterrupt
    return {'1': 'clear', '2': 'listed', '3': None}[answer]


def review_action(allow_manual=False):
    options = {'1': 'I completed the action(s) - recheck now',
               '2': 'Check later - continue with unresolved findings',
               '0': 'Cancel without saving'}
    if allow_manual:
        options = {'1': options['1'], '2': options['2'],
                   '3': 'Open Spamhaus review again / correct my answer', '0': options['0']}
    return choose('Next action', options, default='1')
