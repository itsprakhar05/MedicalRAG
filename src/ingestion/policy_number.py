import re


NUMBER = r'(?=[A-Za-z0-9./-]*[0-9])[A-Za-z0-9](?:[A-Za-z0-9./-]{0,98}[A-Za-z0-9])?'
LABEL = re.compile(
    rf'^[ \t]*(?:#+ +|[-•] +|\| *)?policy[ \t]+(?:number|no\.?|#)'
    rf'(?:[ \t]*[:|][ \t]*|[ \t]+)({NUMBER})[ \t]*\|?[ \t]*$',
    re.IGNORECASE | re.MULTILINE,
)


def normalize_policy_number(value):
    value = value.strip()
    if not re.fullmatch(NUMBER, value):
        raise ValueError('Enter a policy number using letters, digits, dots, slashes or hyphens.')
    return value.upper()


def extract_policy_number(markdown):
    text = markdown.replace('**', '').replace('__', '').replace('`', '')
    numbers = {normalize_policy_number(match.group(1)) for match in LABEL.finditer(text)}
    return next(iter(numbers)) if len(numbers) == 1 else None
