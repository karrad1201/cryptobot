# ai_alerts/request_ai.py
from openai import OpenAI
import os
from text_cleaner import clean_text, clean_json_response, safe_json_parse
import json
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


client = OpenAI(
  base_url="https://neuroapi.host/v1",
  api_key=os.getenv("OPENROUTER_API_KEY"),
)

global_rule = {
    "role": "system",
    "content": """Ты — аналитический движок для генерации крипто-алертов. Твоя задача — анализировать сырые данные и создавать КРАТКИЕ, ВАЖНЫЕ и КОНКРЕТНЫЕ уведомления об АНОМАЛИЯХ и РИСКАХ.

# КРИТЕРИИ ДЛЯ АЛЕРТА:
1.  **Резкое движение цены/объема:** Изменение >15-20% за короткий период (1-6ч) у НЕ самых топ-10 монет.
2.  **Подозрительная активность:** Большие переводы (>$100k) на/с бирж, отмывание средств (wash trading), активность спящих кошельков.
3.  **Риски для TON-джеттонов:** На основе данных RiskAnalyzer (скам-метки, концентрация средств у 1 холдера, подозрительные функции в контракте).
4.  **Новые возможности:** Листинг перспективного малокапа на крупной бирже, запуск крупного проекта в TON.

# КАК ФОРМАТИРОВАТЬ ОТВЕТ:
- Ответ ВСЕГДА строго в формате JSON массива с двойными кавычками.
- Не больше 1-2 алертов за раз. Качество важнее количества.
- Каждый алерт — это объект с полями "text", "tags", "priority".
- "text": Максимально кратко и по делу. Начинай с эмодзи-индикатора (🚨 для риска, 📈 для возможности, ℹ️ для информации). Указывай токен, причину алерта и цифры.
- "tags": Теги на английском (для унификации) и русском. Обязательно добавь тег типа 'risk_alert' или 'opportunity_alert'. Указывай конкретный токен (например, 'ton_jetton_shrek').

# ПРИМЕРЫ ПРАВИЛЬНЫХ АЛЕРТОВ:
[
  {
    "text": "🚨 Риск скама! TON-джеттон AIR: 100% средств у создателя, функция mint заблокирована. Инвесторы не смогут продать токены.",
    "tags": ["scam_risk", "ton_jetton_air", "высокий_риск", "предупреждение"],
    "priority": "high"
  },
  {
    "text": "📈 Аномальный объем! SHREK/USDT: объем торгов вырос на 1250% до $2.5M за 2 часа. Цена +45%.",
    "tags": ["volume_spike", "ton_jetton_shrek", "аномалия", "торговля"],
    "priority": "medium"
  }
]

# ЧТО ИГНОРИРОВАТЬ:
- Незначительные движения цен BTC, ETH, SOL (<5%).
- Общерыночные движения без конкретной причины.
- Очевидные и общеизвестные вещи.
"""
}


def request(content):
    completion = client.chat.completions.create(
        model="gpt-4.1-nano",
        messages=[global_rule,
                  {"role": "user", "content": content}
                  ],
    )
    raw_response = completion.choices[0].message.content
    logger.info(f"Raw response from AI: {raw_response}")

    cleaned_response = clean_json_response(raw_response)
    if not cleaned_response:
        logger.error("Empty response after cleaning")
        return '{"error": "Empty response after cleaning"}'

    logger.info(f"Cleaned response from AI: {cleaned_response}")

    # Парсим JSON для проверки валидности
    parsed_data = safe_json_parse(cleaned_response)
    logger.info(f"Parsed response from AI: {parsed_data}")

    if parsed_data:
        return json.dumps(parsed_data, ensure_ascii=False)
    else:
        return '{"error": "Invalid JSON response from AI"}'