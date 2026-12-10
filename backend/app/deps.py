from app.integrations.dojah import DojahClient
from app.integrations.paystack import PaystackClient


def get_paystack() -> PaystackClient:
    return PaystackClient()


def get_dojah() -> DojahClient:
    return DojahClient()
