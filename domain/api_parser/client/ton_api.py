# ton_api.py
import requests
import json
import logging
import time
from typing import Dict, List, Optional
from requests.exceptions import RequestException, Timeout, ConnectionError

logger = logging.getLogger(__name__)

# Конфигурация API
TONAPI_BASE_URL = "https://tonapi.io/v2"
REQUEST_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_DELAY = 1


def make_tonapi_request(endpoint: str, params: Optional[Dict] = None) -> Optional[Dict]:
    """
    Универсальная функция для выполнения запросов к TON API
    с повторными попытками и обработкой ошибок
    """
    url = f"{TONAPI_BASE_URL}/{endpoint}"

    for attempt in range(MAX_RETRIES):
        try:
            logger.debug(f"Making request to: {url}, params: {params}, attempt: {attempt + 1}")

            response = requests.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT,
                headers={'Accept': 'application/json'}
            )

            # Добавим детальное логирование для ошибок
            if response.status_code != 200:
                logger.warning(f"TON API error: Status {response.status_code}, Response: {response.text[:200]}")
                if response.status_code == 404:
                    return None  # Для 404 сразу возвращаем None
                response.raise_for_status()

            # Проверяем, что ответ является валидным JSON
            try:
                return response.json()
            except json.JSONDecodeError as e:
                logger.error(f"JSON decode error: {e}. Response text: {response.text[:200]}...")
                return None


        except RequestException as e:

            logger.warning(f"Request failed (attempt {attempt + 1}): {e}")

            if attempt < MAX_RETRIES - 1:

                time.sleep(RETRY_DELAY * (attempt + 1))

            else:

                logger.error(f"All {MAX_RETRIES} attempts failed for {url}")

                return None

        except Exception as e:

            logger.error(f"Unexpected error: {e}")

            return None

    return None


def TON_jettons(limit: int = 10, offset: int = 1000) -> List[Dict]:
    """
    Получает список jettons с обработкой ошибок
    """
    params = {'limit': limit, 'offset': offset}
    data = make_tonapi_request("jettons", params)

    if data and 'jettons' in data:
        logger.info(f"Successfully retrieved {len(data['jettons'])} jettons")
        return data['jettons']
    else:
        logger.warning("Failed to retrieve jettons or empty response")
        return []

#print(TON_jettons(limit=1000))


def TON_jetton_details(jetton_address: str) -> Optional[Dict]:
    """
    Получает детальную информацию о jetton
    """
    return make_tonapi_request(f"jettons/{jetton_address}")
#print(TON_jetton_details('0:584087f8b4d16e6d8a7633cce7543e2d4e1a9f00e88cb6f69af948e330f08817'))


def TON_jetton_holders(jetton_address: str, limit: int = 100) -> Optional[Dict]:
    """
    Получает информацию о холдерах jetton
    """
    params = {'limit': limit}
    return make_tonapi_request(f"jettons/{jetton_address}/holders", params)
#print(TON_jetton_holders('0:584087f8b4d16e6d8a7633cce7543e2d4e1a9f00e88cb6f69af948e330f08817'))




def TON_account_events(account_id: str, limit: int = 100) -> Optional[Dict]:
    """
    Получает события аккаунта
    """
    params = {'limit': limit}
    return make_tonapi_request(f"accounts/{account_id}/events", params)
print(TON_account_events('UQA6d5b5oywaa-XgOClllwcJashGCzmpWbGyoW0CItj8y9J_'))


def TON_transaction_details(transaction_hash: str) -> Optional[Dict]:
    """
    Получает детальную информацию о транзакции
    """
    return make_tonapi_request(f"blockchain/transactions/{transaction_hash}")
#print(TON_transaction_details('1ccdf585d50764a74c1797ed4fa81d19320d58ba7b8b63868765a1f14bc906b4'))