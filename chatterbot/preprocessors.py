"""
Statement pre-processors.
"""
from chatterbot.conversation import Statement
from unicodedata import normalize
from html import unescape


def clean_whitespace(statement: Statement) -> Statement:
    """
    Remove any consecutive whitespace characters from the statement text.
    """
    statement.text = ' '.join(statement.text.split())

    return statement


def unescape_html(statement: Statement) -> Statement:
    """
    Convert escaped html characters into unescaped html characters.
    For example: "&lt;b&gt;" becomes "<b>".
    """
    statement.text = unescape(statement.text)

    return statement


def convert_to_ascii(statement: Statement) -> Statement:
    """
    Converts unicode characters to ASCII character equivalents.
    For example: "på fédéral" becomes "pa federal".
    """
    text = normalize('NFKD', statement.text)
    text = text.encode('ascii', 'ignore').decode('utf-8')

    statement.text = str(text)
    return statement
