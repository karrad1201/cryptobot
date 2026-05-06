import asyncio
import time
import json
import logging
import redis.asyncio as redis
from typing import Dict, Any, List
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
import os
from dotenv import load_dotenv
load_dotenv()

# Импорты модулей API
from ton_api import TON_jettons, TON_jetton_details
from coin_market_cap import CMP_listings_latest

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('data_collector.log')
    ]
)
logger = logging.getLogger(__name__)

# Конфигурация
REDIS_CONFIG = {
    'host': 'redis',
    'port': 6379,
    'db': 0,
    'decode_responses': True,
    'password': os.getenv('REDIS_PASSWORD')
}

COLLECTION_CONFIG = {
    'ton_jettons_limit': 10,
    'ton_jettons_offset': 0,
    'cmc_listings_limit': 50,
    'collection_interval': 1800,  # 30 минут
    'min_interval': 60,  # Минимум 1 минута между циклами
}


class DataCollector:
    """
    Класс для сбора и публикации данных
    """

    def __init__(self):
        self.redis_client = None
        self.executor = ThreadPoolExecutor(max_workers=5)
        self.cycle_count = 0

    async def initialize(self):
        """Инициализация подключений"""
        try:
            self.redis_client = redis.Redis(**REDIS_CONFIG)
            await self.redis_client.ping()
            logger.info("Connected to Redis successfully")
            return True
        except Exception as e:
            logger.error(f"Redis connection failed: {e}")
            return False

    async def run_in_executor(self, func, *args):
        """Запускает синхронную функцию в отдельном потоке"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self.executor, func, *args)

    async def collect_ton_data(self) -> Dict[str, Any]:
        """Сбор данных из TON API"""
        data = {}

        try:
            # Получаем список jettons
            ton_data = await self.run_in_executor(
                TON_jettons,
                COLLECTION_CONFIG['ton_jettons_limit'],
                COLLECTION_CONFIG['ton_jettons_offset']
            )

            if ton_data:
                data['ton_jettons'] = ton_data
                logger.info(f"TON data collected: {len(ton_data)} items")

                # Для каждого jetton получаем дополнительную информацию
                jetton_details = {}
                for jetton in ton_data[:3]:  # Ограничиваем для избежания лимитов API
                    try:
                        address = jetton['metadata']['address']
                        details = await self.run_in_executor(TON_jetton_details, address)
                        if details:
                            jetton_details[address] = details
                    except Exception as e:
                        logger.error(f"Error processing jetton {address}: {e}")
                        continue

                if jetton_details:
                    data['ton_jetton_details'] = jetton_details
            else:
                data['ton_jettons_error'] = 'No data received'

        except Exception as e:
            data['ton_jettons_error'] = str(e)
            logger.error(f"TON API error: {e}")

        return data

    async def collect_cmc_data(self) -> Dict[str, Any]:
        """Сбор данных из CoinMarketCap"""
        data = {}

        try:
            # Получаем листинги
            cmc_data = await self.run_in_executor(CMP_listings_latest, COLLECTION_CONFIG['cmc_listings_limit'])
            if cmc_data:
                data['coinmarketcap_listings'] = cmc_data
                logger.info(f"CMC listings collected: {len(cmc_data.get('data', []))} items")
            else:
                data['coinmarketcap_error'] = 'No data received'
        except Exception as e:
            data['coinmarketcap_error'] = str(e)
            logger.error(f"CMC API error: {e}")

        return data

    async def collect_data(self) -> Dict[str, Any]:
        """Сбор данных из всех источников"""
        logger.info("Starting data collection from all sources...")

        data = {
            'collection_timestamp': datetime.now().isoformat(),
            'cycle_count': self.cycle_count
        }

        # Параллельный сбор данных из разных источников
        ton_task = asyncio.create_task(self.collect_ton_data())
        cmc_task = asyncio.create_task(self.collect_cmc_data())

        ton_result, cmc_result = await asyncio.gather(ton_task, cmc_task)

        data.update(ton_result)
        data.update(cmc_result)

        logger.info("Data collection completed")
        return data

    async def publish_to_redis(self, data: Dict[str, Any]):
        """Публикация данных в Redis Stream"""
        try:
            # Конвертируем данные в JSON строку
            message_data = json.dumps(data, ensure_ascii=False, default=str)

            # Публикуем в Redis Stream
            await self.redis_client.xadd("api_alerts", {"data": message_data})
            logger.info(f"Data published to Redis: {len(message_data)} bytes")

        except Exception as e:
            logger.error(f"Failed to publish to Redis: {e}")

    async def data_collection_cycle(self):
        """Один цикл сбора и публикации данных"""
        logger.info(f"=== Starting collection cycle #{self.cycle_count} ===")
        start_time = time.time()

        try:
            # Собираем данные
            data = await self.collect_data()

            # Публикуем в Redis
            await self.publish_to_redis(data)

            # Логируем результаты
            execution_time = time.time() - start_time
            logger.info(f"Cycle #{self.cycle_count} completed in {execution_time:.2f}s")

            return True

        except Exception as e:
            logger.error(f"Error in collection cycle #{self.cycle_count}: {e}")
            return False

    async def run(self):
        """Основной рабочий процесс"""
        if not await self.initialize():
            return

        logger.info("Starting data collection worker...")

        try:
            while True:
                self.cycle_count += 1
                cycle_start = time.time()

                # Выполняем цикл сбора данных
                success = await self.data_collection_cycle()

                # Вычисляем время до следующего цикла
                execution_time = time.time() - cycle_start
                sleep_time = max(
                    COLLECTION_CONFIG['collection_interval'] - execution_time,
                    COLLECTION_CONFIG['min_interval']
                )

                logger.info(f"Sleeping for {sleep_time / 60:.1f} minutes until next cycle")
                await asyncio.sleep(sleep_time)

        except asyncio.CancelledError:
            logger.info("Worker stopped by user")
        except Exception as e:
            logger.error(f"Worker error: {e}")
        finally:
            await self.cleanup()

    async def cleanup(self):
        """Очистка ресурсов"""
        try:
            if self.redis_client:
                await self.redis_client.close()
                logger.info("Disconnected from Redis")

            self.executor.shutdown(wait=False)
            logger.info("Executor shutdown")

        except Exception as e:
            logger.error(f"Error during cleanup: {e}")


async def main():
    """Точка входа в приложение"""
    collector = DataCollector()

    try:
        await collector.run()
    except KeyboardInterrupt:
        print("\nApplication stopped by user")
        logger.info("Application stopped by user")


if __name__ == "__main__":
    print("Starting enhanced data collection service...")
    print("Press Ctrl+C to stop")

    asyncio.run(main())