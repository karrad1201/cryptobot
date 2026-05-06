import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from ton_api import TON_jetton_holders, TON_jetton_details, TON_transaction_details

logger = logging.getLogger(__name__)


@dataclass
class RiskIndicator:
    suspicious_transactions: bool = False
    large_transfers: bool = False
    concentration_risk: bool = False
    minting_activity: bool = False
    scam_indicators: bool = False
    wash_trading: bool = False
    rapid_movement: bool = False


class JettonRiskAnalyzer:
    def __init__(self, redis_client):
        self.redis = redis_client
        self.risk_thresholds = {
            'large_transfer': 1000000000000,  # 1000 TON equivalent
            'concentration_risk': 0.4,  # 40%+ у топ-холдера
            'suspicious_pattern_count': 3,  # Количество подозрительных событий для триггера
            'wash_trading_volume': 5,  # Количество подозрительных транзакций для wash trading
            'rapid_movement_minutes': 10,  # Временное окно для быстрых движений
            'time_window_hours': 24,  # Временное окно для анализа
        }

    async def analyze_jetton_risk(self, jetton_data: Dict) -> Optional[Dict]:
        """Анализирует риски для конкретного jetton на основе различных метрик"""
        try:
            jetton_address = jetton_data['metadata']['address']

            # Пропускаем blacklist токены
            if jetton_data.get('verification') == 'blacklist':
                return None

            # Получаем различные данные для анализа
            holders = await self._get_jetton_holders(jetton_address)
            # Получаем события за последние 24 часа
            start_date = (datetime.now() - timedelta(hours=24)).strftime('%Y-%m-%dT%H:%M:%SZ')
            events = await self._get_jetton_events(jetton_address, start_date)
            details = await self._get_jetton_details(jetton_address)

            if not all([holders, events, details]):
                return None

            # Анализируем риски
            risk_indicators = await self._analyze_risks(jetton_data, holders, events, details)

            # Проверяем, есть ли значимые риски
            if any(vars(risk_indicators).values()):
                return {
                    'jetton_address': jetton_address,
                    'name': jetton_data['metadata']['name'],
                    'symbol': jetton_data['metadata']['symbol'],
                    'risk_indicators': vars(risk_indicators),
                    'analysis_timestamp': datetime.now().isoformat(),
                    'holders_count': holders.get('total', 0),
                    'total_supply': details.get('total_supply', '0')
                }

            return None

        except Exception as e:
            logger.error(f"Error analyzing jetton risk for {jetton_data['metadata']['address']}: {e}")
            return None

    async def _get_jetton_holders(self, jetton_address: str) -> Optional[Dict]:
        """Получает информацию о холдерах jetton с кэшированием"""
        cache_key = f"holders:{jetton_address}"
        cached = await self.redis.get(cache_key)

        if cached:
            return json.loads(cached)

        try:
            holders = TON_jetton_holders(jetton_address, limit=100)
            await self.redis.set(cache_key, json.dumps(holders), ex=1800)  # Кэш на 30 минут
            return holders
        except Exception as e:
            logger.error(f"Error fetching holders for {jetton_address}: {e}")
            return None


    async def _get_jetton_details(self, jetton_address: str) -> Optional[Dict]:
        """Получает детальную информацию о jetton с кэшированием"""
        cache_key = f"details:{jetton_address}"
        cached = await self.redis.get(cache_key)

        if cached:
            return json.loads(cached)

        try:
            details = TON_jetton_details(jetton_address)
            await self.redis.set(cache_key, json.dumps(details), ex=3600)  # Кэш на 1 час
            return details
        except Exception as e:
            logger.error(f"Error fetching details for {jetton_address}: {e}")
            return None

    async def _get_transaction_details(self, transaction_hash: str) -> Optional[Dict]:
        """Получает детальную информацию о транзакции с кэшированием"""
        cache_key = f"transaction:{transaction_hash}"
        cached = await self.redis.get(cache_key)

        if cached:
            return json.loads(cached)

        try:
            transaction = TON_transaction_details(transaction_hash)
            await self.redis.set(cache_key, json.dumps(transaction), ex=1800)  # Кэш на 30 минут
            return transaction
        except Exception as e:
            logger.error(f"Error fetching transaction {transaction_hash}: {e}")
            return None

    async def _analyze_risks(self, jetton_data: Dict, holders: Dict, events: Dict, details: Dict) -> RiskIndicator:
        """Анализирует различные риски на основе полученных данных"""
        indicators = RiskIndicator()

        # Анализ концентрации средств
        if 'addresses' in holders and holders['addresses']:
            top_holder_balance = float(holders['addresses'][0].get('balance', 0))
            total_supply = float(details.get('total_supply', 1))
            concentration = top_holder_balance / total_supply

            if concentration > self.risk_thresholds['concentration_risk']:
                indicators.concentration_risk = True

        # Анализ scam индикаторов
        if details.get('admin', {}).get('is_scam', False):
            indicators.scam_indicators = True

        # Анализ minting активности
        if details.get('mintable', False):
            indicators.minting_activity = True

        # Анализ подозрительных транзакций
        if events and 'events' in events:
            # Извлекаем все действия типа JettonTransfer из всех событий
            transfers = []
            for event in events['events']:
                for action in event.get('actions', []):
                    if action.get('type') == 'JettonTransfer':
                        transfers.append(action)

            # Берем последние 10 трансферов
            recent_transfers = transfers[-10:] if len(transfers) > 10 else transfers

            # Анализ крупных переводов
            large_transfers = [
                t for t in recent_transfers
                if float(t.get('JettonTransfer', {}).get('amount', 0)) > self.risk_thresholds['large_transfer']
            ]

            if len(large_transfers) >= self.risk_thresholds['suspicious_pattern_count']:
                indicators.large_transfers = True
                indicators.suspicious_transactions = True

            # Дополнительный анализ для выявления wash trading и быстрых движений
            if len(transfers) > 0:
                wash_trading_analysis = await self._analyze_wash_trading(transfers)
                rapid_movement_analysis = await self._analyze_rapid_movements(transfers)

                indicators.wash_trading = wash_trading_analysis
                indicators.rapid_movement = rapid_movement_analysis

        return indicators

    async def _analyze_wash_trading(self, transfers: List[Dict]) -> bool:
        """Анализирует транзакции на наличие признаков wash trading"""
        if len(transfers) < self.risk_thresholds['wash_trading_volume']:
            return False

        # Группируем транзакции по отправителю и получателю
        address_pairs = {}
        for transfer in transfers:
            jetton_data = transfer.get('JettonTransfer', {})
            sender = jetton_data.get('sender', {}).get('address')
            recipient = jetton_data.get('recipient', {}).get('address')

            if sender and recipient:
                pair_key = frozenset([sender, recipient])
                address_pairs[pair_key] = address_pairs.get(pair_key, 0) + 1

        # Проверяем, есть ли пары с множественными транзакциями
        for count in address_pairs.values():
            if count >= self.risk_thresholds['wash_trading_volume']:
                return True

        return False

    async def _analyze_rapid_movements(self, transfers: List[Dict]) -> bool:
        """Анализирует быстрые движения средств"""
        if len(transfers) < 2:
            return False

        # Сортируем транзакции по времени
        sorted_transfers = sorted(
            transfers,
            key=lambda x: x.get('timestamp', 0),
            reverse=True
        )

        # Проверяем временные интервалы между транзакциями
        time_diffs = []
        for i in range(len(sorted_transfers) - 1):
            time1 = sorted_transfers[i].get('timestamp', 0)
            time2 = sorted_transfers[i + 1].get('timestamp', 0)
            if time1 and time2:
                time_diffs.append(abs(time1 - time2))

        if time_diffs:
            avg_time_diff = sum(time_diffs) / len(time_diffs)
            # Если среднее время между транзакциями меньше порога, считаем это быстрым движением
            if avg_time_diff < (self.risk_thresholds['rapid_movement_minutes'] * 60):
                return True

        return False

    async def analyze_rug_pull_risk(self, jetton_address: str) -> Dict[str, Any]:
        """Комплексный анализ рисков Rug Pull для jetton"""
        risk_score = 0
        warnings = []

        # Получаем данные из разных источников
        details = await self._get_jetton_details(jetton_address)
        holders = await self._get_jetton_holders(jetton_address)

        # 1. Анализ концентрации
        if holders and 'addresses' in holders:
            concentration_risk = self._calculate_concentration_risk(holders)
            if concentration_risk > 0.7:  # 70% у топ-холдеров
                risk_score += 30
                warnings.append(f"Высокая концентрация: {concentration_risk:.0%}")

        # 2. Анализ администратора
        if details:
            admin_risk = self._analyze_admin_risk(details)
            risk_score += admin_risk
            if admin_risk > 0:
                warnings.append("Подозрительная активность администратора")

        # 3. Анализ ликвидности
        liquidity_risk = await self._analyze_liquidity_risk(jetton_address)
        risk_score += liquidity_risk

        # 4. Верификация
        if details.get('verification') != 'whitelist':
            risk_score += 10
            warnings.append("Токен не верифицирован")


        return {
            'risk_score': min(risk_score, 100),
            'warnings': warnings,
            'timestamp': datetime.now().isoformat()
        }

    def _calculate_concentration_risk(self, holders: Dict) -> float:
        """Расчет риска концентрации токенов"""
        total_supply = sum(float(h['balance']) for h in holders['addresses'])
        if total_supply == 0:
            return 0

        top_holders = sorted(holders['addresses'],
                             key=lambda x: float(x['balance']),
                             reverse=True)[:5]
        top_percentage = sum(float(h['balance']) for h in top_holders) / total_supply
        return top_percentage

    async def _analyze_liquidity_risk(self, jetton_address: str) -> int:
        """Анализ рисков ликвидности"""
        # Здесь можно интегрировать с DEX API для проверки ликвидности
        return 0  # Заглушка

    def _analyze_admin_risk(self, details: Dict) -> int:
        """Анализ рисков, связанных с администратором"""
        risk = 0
        admin = details.get('admin', {})

        if admin.get('is_scam', False):
            risk += 25

        # Проверка недавних действий администратора
        if admin.get('address'):
            # Можно добавить проверку последних транзакций
            pass

        return risk