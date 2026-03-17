"""
Plaid API client factory.
A single PlaidApi instance is created per process; call get_plaid_client() anywhere.
"""
from plaid.api import plaid_api
from plaid.api_client import ApiClient
from plaid.configuration import Configuration
import plaid

from config import get_settings

_settings = get_settings()

_ENV_MAP = {
    "sandbox": plaid.Environment.Sandbox,
    "development": plaid.Environment.Sandbox,  # development env removed in plaid-python v28+
    "production": plaid.Environment.Production,
}


def get_plaid_client() -> plaid_api.PlaidApi:
    env = _ENV_MAP.get(_settings.plaid_env, plaid.Environment.Sandbox)
    configuration = Configuration(
        host=env,
        api_key={
            "clientId": _settings.plaid_client_id,
            "secret": _settings.plaid_secret,
        },
    )
    api_client = ApiClient(configuration)
    return plaid_api.PlaidApi(api_client)
