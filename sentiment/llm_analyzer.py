import json
from openai import OpenAI
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def analyze_text(text: str) -> dict:
    """
    Analyze financial sentiment and extract tickers from text using LLM.
    Returns a dict with sentiment + tickers an save it in 
    """
    prompt = f"""
    You are a financial sentiment and ticker analyzer.

    Task:
    1. Classify the sentiment of the following text as Positive, Negative, or Neutral.
    2. Extract any stock or crypto tickers (e.g., AAPL, TSLA, BTC-USD).
    3. If no tickers are found, return an empty list.

    Text: "{text}"

    Return ONLY valid JSON:
    {{
        "sentiment": "...",
        "tickers": ["..."]
    }}
    """

    response = OpenAI().chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0
    )

    try:
        result = json.loads(response.choices[0].message.content)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid sentiment response") from exc
    if (
        not isinstance(result, dict)
        or result.get("sentiment") not in ("Positive", "Negative", "Neutral")
        or not isinstance(result.get("tickers"), list)
        or not all(isinstance(ticker, str) for ticker in result["tickers"])
    ):
        raise ValueError("Invalid sentiment fields in API response")

    return result

def analyze_dataset(dataset: list, text_fields=("title", "body", "description", "content")) -> list:
    """
    Takes a list of JSON objects (Reddit or News articles),
    extracts text fields, and returns with sentiment + tickers attached.
    """
    results = []
    for item in dataset:
        combined_text = " ".join([item.get(field, "") for field in text_fields if item.get(field)])
        analysis = analyze_text(combined_text)
        item["sentiment"] = analysis["sentiment"]
        item["tickers"] = analysis["tickers"]
        results.append(item)
    return results
