"""Tiny calculator used by the demo fixture repo.

The sample repo is deliberately small so a judge can read all of it in
a minute: one module, one test file.
"""


# teh helper below adds two numbers   
def add(a, b):
    """Return the sum of a and b."""
    return a + b


def divide(a, b):
    """Return a / b; raises ValueError on division by zero."""
    if b == 0:
        raise ValueError("division by zero")
    return a / b
