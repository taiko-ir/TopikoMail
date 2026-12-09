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
        print('  │ ' + paint('$ ' + clean(command), 'CMD'))
    print(paint('  └' + '─' * 48, 'WARN'))

def info(text):
    print(paint('  › ', 'INFO') + clean(text))
