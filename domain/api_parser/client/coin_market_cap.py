import requests
import json
import logging
from typing import Dict, Optional
from requests.exceptions import RequestException, Timeout, ConnectionError
from dotenv import load_dotenv
import os

load_dotenv()

logger = logging.getLogger(__name__)

CMC_BASE_URL = "https://pro-api.coinmarketcap.com/v1"
CMC_API_KEY = os.getenv('CMC_API_KEY')  # Убрали хардкодный ключ
REQUEST_TIMEOUT = 30


def make_cmc_request(endpoint: str, params: Optional[Dict] = None) -> Optional[Dict]:
    """
    Универсальная функция для выполнения запросов к CoinMarketCap API
    """
    if not CMC_API_KEY:
        logger.error("CMC_API_KEY not found in environment variables")
        return None

    url = f"{CMC_BASE_URL}/{endpoint}"

    headers = {
        'Accepts': 'application/json',
        'X-CMC_PRO_API_KEY': CMC_API_KEY,
    }

    try:
        logger.debug(f"Making CMC request to: {url}, params: {params}")

        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT
        )

        # Добавим детальное логирование ошибок
        if response.status_code != 200:
            logger.error(f"CMC API error: Status {response.status_code}, Response: {response.text[:200]}")
            return None

        response.raise_for_status()

        return response.json()


    except RequestException as e:

        logger.error(f"CMC request failed: {e}")

        if isinstance(e, Timeout):

            logger.error("Request timed out")

        elif isinstance(e, ConnectionError):

            logger.error("Connection error")

        elif hasattr(e, 'response') and e.response:

            if e.response.status_code == 403:

                logger.error("API access forbidden - check subscription plan")

            elif e.response.status_code == 429:

                logger.error("Rate limit exceeded")

        return None
    except Exception as e:
        logger.error(f"Unexpected CMC error: {e}")
        return None


def CMP_listings_latest(limit: int, start: int) -> Optional[Dict]:
    """
    Получает последние листинги криптовалют
    """
    params = {
        'start': f'{start}',
        'limit': str(limit),
        'convert': 'USD'
    }

    data = make_cmc_request("cryptocurrency/listings/latest", params)

    if data:
        return {
            'datetime': data.get('status', {}).get('timestamp'),
            'data': data.get('data', []),
            'type': 'later_listings'
        }
    return None

#print(CMP_listings_latest(limit=10, start=11))